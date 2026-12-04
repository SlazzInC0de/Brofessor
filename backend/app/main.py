"""
Brofessor API.
  GET  /api/health
  GET  /api/lessons                  recently generated lessons
  GET  /api/lessons/{id}             one lesson (Board DSL JSON)
  GET  /api/generate?topic=&level=&language=[&material=&focus=]   Server-Sent Events: plan, step (one per step), done | error
  POST /api/materials                 upload a PDF / PPTX / TXT / MD -> Teaching Profile, topics, traced figures (Phase 5)
  GET  /api/materials/{id}            the analysis of an uploaded material
  GET  /api/materials/{id}/figures/{fig}.json|.png   traced strokes for the board | the original figure
  GET  /api/tts/{lesson}/{lang}/{step}[?voice=]  narration audio for a step: {url, words, duration_ms} (made once, cached)
  GET  /api/voices?lang=                     voices the player can offer (Edge always; Gemini / ElevenLabs / Sarvam with a key)
  GET  /api/audio/{lesson}/{lang}/{file}      the cached audio file
  POST /api/doubt                            a doubt typed during class -> chat answer, board pointer, doubt sheet (Phase 6)
Run: uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations
import asyncio, json, time
from collections import defaultdict, deque
from typing import Literal
from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from app import config, store, tts
from app.dsl.schema import dump
from app.llm.provider import make_provider, ProviderError
from app.pipeline.generate import generate_lesson, lesson_id, MaterialCtx
from app.pipeline.doubt import answer_doubt, Turn
from pydantic import BaseModel, Field
from app.material import extract
from app.material.analyze import analyze as analyze_material

from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(_app):
    store.purge_material(config.RETENTION_DAYS)        # retention: drop expired uploads on start-up (and on every upload)
    yield


app = FastAPI(title="Brofessor API", version="0.7.0", lifespan=lifespan)


class SecurityHeaders:
    """Plain ASGI middleware (not BaseHTTPMiddleware): it never buffers the SSE stream or hides client disconnects."""
    HEADERS = [(b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"no-referrer"), (b"x-frame-options", b"DENY")]

    def __init__(self, app): self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http": return await self.app(scope, receive, send)
        async def send_with_headers(msg):
            if msg["type"] == "http.response.start":
                have = {k.lower() for k, _ in msg.get("headers", [])}
                msg["headers"] = list(msg.get("headers", [])) + [h for h in self.HEADERS if h[0] not in have]
            await send(msg)
        await self.app(scope, receive, send_with_headers)


app.add_middleware(SecurityHeaders)
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["GET", "POST"], allow_headers=["*"])

_hits: dict[str, deque] = defaultdict(deque)
_doubt_hits: dict[str, deque] = defaultdict(deque)


def _rate_limit(ip: str, hits: dict[str, deque] | None = None, limit: int | None = None,
                msg: str = "Too many lessons generated from this address in the last hour. Try again later.") -> None:
    hits = _hits if hits is None else hits
    limit = config.RATE_LIMIT_PER_HOUR if limit is None else limit
    now = time.time(); q = hits[ip]
    while q and now - q[0] > 3600: q.popleft()
    if len(q) >= limit:
        raise HTTPException(429, msg)
    q.append(now)


def client_ip(request: Request) -> str:
    if config.TRUST_PROXY:
        xff = [x.strip() for x in request.headers.get("x-forwarded-for", "").split(",") if x.strip()]
        if xff: return xff[-1]
    return request.client.host if request.client else "unknown"


@app.get("/api/health")
def health():
    t = tts.make_tts()
    return {"ok": True, "provider": config.PROVIDER, "model": config.MODEL, "tts": t.name if t else None,
            "uploads": config.UPLOADS, "demo": config.PROVIDER == "replay",
            "samples": (config.SAMPLES_DIR / "bst-insertion.json").is_file()}   # false = deployed without frontend/public/lessons


def _uploads_on() -> None:
    if not config.UPLOADS:
        raise HTTPException(403, "Uploads are turned off on this server. Try a topic or one of the sample classes.")


LIVE: dict[str, dict] = {}     # lessons still being generated: their steps can be voiced before the lesson is stored


def _find_lesson(lid: str) -> dict | None:
    """A generated lesson from the cache, one being generated right now, or a hand-written sample."""
    if not tts.SAFE.match(lid): return None
    if lid in LIVE: return LIVE[lid]
    lesson = store.get(lid)
    if lesson: return lesson
    p = config.SAMPLES_DIR / f"{lid}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


@app.get("/api/voices")
def list_voices(lang: Literal["english", "hinglish"] = "english"):
    return {"voices": tts.voices(lang) if tts.make_tts() else []}


@app.get("/api/tts/{lid}/{lang}/{sid}")
async def step_audio(lid: str, lang: Literal["english", "hinglish"], sid: str, voice: str = Query("", max_length=80)):
    default = tts.make_tts()
    if not default: raise HTTPException(404, "Narration audio is turned off on this server")
    if voice and not tts.valid_voice(voice, lang): raise HTTPException(400, "Unknown voice")
    provider = tts.make_tts(voice) if voice else default
    lesson = _find_lesson(lid)
    step = next((s for s in (lesson or {}).get("steps", []) if s.get("id") == sid), None)
    if not step: raise HTTPException(404, "Step not found")
    fallback = False
    try:
        meta = await tts.synthesize(lid, lang, step, provider)
    except tts.TTSError as e:
        if provider.name == "edge": raise HTTPException(502, str(e))
        # a premium voice failed (quota, key, network): keep the class going with the free voice
        try: meta = await tts.synthesize(lid, lang, step, tts.make_tts("edge")); fallback = True
        except tts.TTSError: raise HTTPException(502, str(e))
    return {"url": f"/api/audio/{meta['file']}", "words": meta["words"], "duration_ms": meta["duration_ms"],
            "voice": meta.get("voice"), "fallback": fallback}


@app.get("/api/audio/{lid}/{lang}/{name}")
def audio_file(lid: str, lang: str, name: str):
    p = tts.audio_path(f"{lid}/{lang}/{name}")
    if not p: raise HTTPException(404, "Audio not found")
    # file names carry a content hash, so they never change: cache forever
    return FileResponse(p, media_type="audio/mpeg" if p.suffix == ".mp3" else "audio/wav",
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})


# ---------------- doubts during class (Phase 6, D-025) ----------------

class DoubtIn(BaseModel):
    lesson: str = Field(min_length=1, max_length=120)
    step: int = Field(ge=0, le=50)
    question: str = Field(min_length=2, max_length=500)
    history: list[Turn] = Field(default_factory=list, max_length=8)
    focus: str | None = Field(default=None, max_length=80, pattern=r"^[A-Za-z0-9_\-]+(\.[A-Za-z0-9_\-<>. ]+)?$")   # point-and-ask


@app.post("/api/doubt")
async def doubt(request: Request, body: DoubtIn):
    lesson = _find_lesson(body.lesson)
    if not lesson or not lesson.get("steps"): raise HTTPException(404, "Lesson not found")
    _rate_limit(client_ip(request), _doubt_hits, config.DOUBTS_PER_HOUR,
                "Too many doubts from this address in the last hour. Try again later.")
    try:
        res = await answer_doubt(make_provider(), lesson, body.step, " ".join(body.question.split()), body.history, body.focus)
    except ProviderError as e:
        raise HTTPException(503, str(e))
    except Exception as e:                                       # never leak a stack trace to the client
        raise HTTPException(502, f"Could not answer the doubt: {type(e).__name__}")
    return res.to_dict()


# ---------------- uploaded material (Phase 5, D-021) ----------------

def _analysis_file(mid: str) -> dict | None:
    """The cached analysis for this material made by the current model."""
    try: d = extract.mdir(mid)
    except extract.MaterialError: return None
    provider = make_provider()
    from app.material.analyze import _cache_name
    p = d / _cache_name(provider)
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


@app.post("/api/materials")
async def upload_material(request: Request, file: UploadFile = File(...)):
    _uploads_on()
    store.purge_material(config.RETENTION_DAYS)
    data = await file.read(extract.MAX_BYTES + 1)
    try:
        m = await asyncio.to_thread(extract.ingest, data, file.filename or "upload")
    except extract.MaterialError as e:
        raise HTTPException(400, str(e))
    cached = _analysis_file(m.id)
    if cached: return cached
    _rate_limit(client_ip(request))
    try:
        return await analyze_material(make_provider(), m)
    except Exception as e:
        raise HTTPException(502, f"Could not analyse the material: {type(e).__name__}")


@app.get("/api/materials/{mid}")
def get_material(mid: str):
    _uploads_on()
    a = _analysis_file(mid)
    if not a: raise HTTPException(404, "Material not found. Upload it again.")
    return a


@app.get("/api/materials/{mid}/figures/{name}")
def material_figure(mid: str, name: str):
    _uploads_on()
    import re as _re
    mt = _re.fullmatch(r"(fig\d{1,3})\.(json|png)", name)
    try: d = extract.mdir(mid)
    except extract.MaterialError: mt = None
    if not mt: raise HTTPException(404, "Figure not found")
    p = d / ("traced" if mt.group(2) == "json" else "figures") / name
    if not p.is_file(): raise HTTPException(404, "Figure not found")
    return FileResponse(p, media_type="application/json" if mt.group(2) == "json" else "image/png",
                        headers={"Cache-Control": "public, max-age=86400"})


def _material_ctx(mid: str, focus: str) -> tuple[MaterialCtx, str]:
    m = extract.load(mid); a = _analysis_file(mid)
    if not m or not a: raise HTTPException(404, "Material not found. Upload it again.")
    topic = next((t for t in a["topics"] if t["title"].lower() == focus.lower()), None) if focus else None
    pages = topic["pages"] if topic and topic["pages"] else None
    figures = [f for f in a["figures"] if not pages or f["page"] in pages]
    for f in figures: f["url"] = f"/api/materials/{mid}/figures/{f['id']}.json"
    ctx = MaterialCtx(id=mid, title=a["title"], digest=extract.digest(m, pages, budget=22000),
                      page_text=lambda ps: extract.digest(m, ps, budget=3500) if ps else "",
                      figures=figures, focus=focus,
                      diagrams=[d for d in a.get("diagrams", []) if not pages or d["page"] in pages])
    return ctx, (topic["title"] if topic else (focus or a["title"]))


@app.get("/api/lessons")
def list_lessons():
    return store.recent()


@app.get("/api/lessons/{lid}")
def get_lesson(lid: str):
    lesson = store.get(lid)
    if not lesson: raise HTTPException(404, "Lesson not found")
    return lesson


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.get("/api/generate")
async def generate(request: Request,
                   topic: str = Query("", max_length=200),
                   level: Literal["Basics", "Standard", "Quick revision"] = "Standard",
                   language: Literal["english", "hinglish"] = "english",
                   material: str = Query("", max_length=12),
                   focus: str = Query("", max_length=120)):
    topic = " ".join(topic.split())
    mat = None
    if material:
        _uploads_on()
        mat, topic = _material_ctx(material, " ".join(focus.split()))
    elif len(topic) < 3:
        raise HTTPException(422, "topic must be at least 3 characters")
    languages = ["hinglish", "english"] if language == "hinglish" else ["english"]
    provider = make_provider()
    lid = lesson_id(topic, level, languages, provider.model, f"{mat.id}|{mat.focus}|v2" if mat else "")
    cached = store.get(lid)

    async def replay_cached():
        yield _sse("plan", {"id": lid, "title": cached["title"], "subject": cached.get("subject"), "layout": cached.get("layout", "classic"),
                            "credit": cached.get("credit"),
                            "languages": cached.get("languages"), "teaching_profile": cached.get("teaching_profile"),
                            "steps": [{"id": s["id"], "title": s["title"]} for s in cached["steps"]], "cached": True})
        for i, s in enumerate(cached["steps"]):
            yield _sse("step", {"index": i, "step": s})
        yield _sse("done", {"id": lid, "quiz": cached.get("quiz"), "cached": True})

    if cached:
        return StreamingResponse(replay_cached(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    _rate_limit(client_ip(request))
    queue: asyncio.Queue = asyncio.Queue()

    voice = tts.make_tts()
    voice_lang = "hinglish" if language == "hinglish" else "english"
    voice_slots = asyncio.Semaphore(2)

    async def prefetch(step: dict):
        """Voice each step as soon as it is written, so audio is ready before the class reaches it."""
        async with voice_slots:
            try: await tts.synthesize(lid, voice_lang, step, voice)
            except Exception: pass                               # the player falls back to the browser voice

    async def emit(event, data):
        if event == "plan": LIVE[lid] = {"id": lid, "steps": []}
        if event == "step": LIVE.setdefault(lid, {"id": lid, "steps": []})["steps"].append(data["step"])
        await queue.put((event, data))
        if event == "step" and voice: asyncio.create_task(prefetch(data["step"]))

    async def run():
        try:
            lesson, metrics = await generate_lesson(provider, topic, level, languages, emit, mat)
            store.put(lesson, {"id": lesson.id, "title": lesson.title, "subject": lesson.subject, "topic": topic, "level": level,
                               "material": {"id": mat.id, "title": mat.title} if mat else None,
                               "languages": languages, "provider": provider.name, "model": provider.model,
                               "steps": len(lesson.steps), "metrics": metrics.to_dict()})
            await queue.put(("done", {"id": lesson.id, "quiz": dump(lesson).get("quiz"),
                                      "metrics": {k: v for k, v in metrics.to_dict().items() if k != "calls"}}))
        except ProviderError as e:
            await queue.put(("error", {"message": str(e)}))
        except Exception as e:                                   # never leak a stack trace to the client
            await queue.put(("error", {"message": f"Generation failed: {type(e).__name__}"}))
        finally:
            LIVE.pop(lid, None)
        await queue.put(None)

    task = asyncio.create_task(run())

    async def stream():
        try:
            while True:
                item = await queue.get()
                if item is None: break
                yield _sse(*item)
                if await request.is_disconnected(): task.cancel(); break
        finally:
            if not task.done(): task.cancel()

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

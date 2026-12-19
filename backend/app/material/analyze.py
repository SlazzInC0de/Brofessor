"""
Material -> Teaching Profile + topics + traced figures (Phase 5, D-021).

Runs in parallel:
  - analyzer (text LLM): title, subject, summary, Teaching Profile, topics with their pages
  - per figure (vision LLM): is it worth redrawing? title + named parts with boxes -> trace.py -> strokes
Results are cached next to the material, per model, so a material is analysed once.
Every stage degrades instead of failing: no vision -> no figures; analyzer error -> a profile from the file itself.
"""
from __future__ import annotations
import asyncio, hashlib, json, re
from typing import Optional
import cv2
from pydantic import BaseModel, Field, ValidationError
from app.llm import prompts
from app.llm.provider import Provider, parse_json
from app.material.extract import Material, mdir, digest
from app.material import trace as tracer
from app.material import figclass

MAX_VISION = 6


class Topic(BaseModel):
    title: str; pages: list[int] = []


class Profile(BaseModel):
    subject_type: Optional[str] = None; content_type: Optional[str] = None; level: Optional[str] = None; pace: Optional[str] = None


class Analysis(BaseModel):
    title: str; subject: Optional[str] = None; summary: str = ""
    teaching_profile: Profile = Profile()
    topics: list[Topic] = Field(default_factory=list)


class FigPart(BaseModel):
    name: str; box: list[float] = Field(min_length=4, max_length=4)


class FigDesc(BaseModel):
    kind: str = "skip"; title: str = ""; parts: list[FigPart] = []; structure: str = ""
    teachable: Optional[bool] = None             # old answer shape


def key_of(name: str, used: set[str]) -> str:
    k = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:28] or "part"
    base, i = k, 2
    while k in used: k = f"{base}_{i}"; i += 1
    used.add(k)
    return k


def _cache_name(provider: Provider) -> str:
    clf = figclass.get()
    tag = f"v3|{provider.name}|{provider.model}|figclass={clf.version if clf else 'off'}"
    return "analysis-" + hashlib.sha1(tag.encode()).hexdigest()[:8] + ".json"


def choose_figures(m: Material, notes: list[str]) -> tuple[list, dict]:
    """Figures that get a vision call, and each figure's predicted type. Without the classifier: page order."""
    figs = list(m.figures)
    clf = figclass.get()
    if not clf or not figs: return figs[:MAX_VISION], {}
    d = mdir(m.id)
    try:
        preds = clf.predict([str(d / "figures" / f.file) for f in figs])
    except Exception as e:
        notes.append(f"figure classifier failed, using page order ({type(e).__name__})"); return figs[:MAX_VISION], {}
    chosen, skipped = figclass.plan(figs, preds, MAX_VISION, clf.threshold)
    types = {f.id: {"type": p["label"], "p": round(p["p"][p["label"]], 3)} for f, p in zip(figs, preds)}
    if skipped:
        notes.append(f"figure classifier: {len(skipped)} of {len(figs)} figure(s) not drawable "
                     f"({', '.join(sorted({types[f.id]['type'] for f in skipped}))}), no vision call")
    return chosen, types


def _png_for_vision(path: str) -> bytes:
    img = cv2.imread(path)
    s = 1024 / max(img.shape[:2])
    if s < 1: img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return cv2.imencode(".png", img)[1].tobytes()


async def describe_and_trace(provider: Provider, m: Material, fig, notes: list[str]) -> dict | None:
    d = mdir(m.id)
    page = next((p for p in m.pages if p.n == fig.page), None)
    try:
        c = await provider.complete(prompts.FIGURE, [{"role": "user", "content": prompts.figure_user(page.text if page else "")}],
                                    max_tokens=1200, images=[("image/png", _png_for_vision(str(d / "figures" / fig.file)))])
        desc = FigDesc.model_validate(parse_json(c.text))
    except (ValidationError, ValueError, KeyError) as e:
        notes.append(f"{fig.id}: could not read the figure ({type(e).__name__})"); return None
    except Exception as e:                          # provider without vision, network...
        notes.append(f"{fig.id}: vision model unavailable ({type(e).__name__})"); return None
    kind = desc.kind.lower().strip()
    if kind == "diagram" and desc.structure.strip():
        return {"id": fig.id, "page": fig.page, "title": desc.title.strip()[:60] or fig.id, "kind": "diagram",
                "structure": " ".join(desc.structure.split())[:600]}
    if kind != "illustration" or len(desc.parts) < 2: return None
    used: set[str] = set()
    parts = [{"key": key_of(p.name, used), "name": p.name.strip()[:40], "box": p.box} for p in desc.parts[:10]]
    try:
        data = await asyncio.to_thread(tracer.trace, str(d / "figures" / fig.file), parts)
    except Exception as e:
        notes.append(f"{fig.id}: tracing failed ({type(e).__name__})"); return None
    if len(data["organs"]) < 2:
        notes.append(f"{fig.id}: too few parts could be traced"); return None
    if tracer.looks_boxy(data):
        notes.append(f"{fig.id}: traced parts are boxes, a diagram not an illustration; skipped"); return None
    labels = {p["key"]: p["name"] for p in parts if p["key"] in data["organs"]}
    data["labels"] = labels
    (d / "traced").mkdir(exist_ok=True)
    (d / "traced" / f"{fig.id}.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    return {"id": fig.id, "page": fig.page, "title": desc.title.strip()[:60] or fig.id, "kind": "illustration",
            "parts": list(labels), "labels": labels}


def _fallback(m: Material) -> Analysis:
    """Profile straight from the file when the analyzer call fails: one topic per ~5 pages, titled by their first line."""
    title = re.sub(r"[_-]+", " ", m.name.rsplit(".", 1)[0]).strip() or "Your material"
    topics, pages = [], [p for p in m.pages if p.text]
    for i in range(0, len(pages), 5):
        chunk = pages[i:i + 5]
        first = chunk[0].text.split("\n", 1)[0][:40]
        topics.append(Topic(title=first or f"Part {len(topics) + 1}", pages=[p.n for p in chunk]))
    return Analysis(title=title, summary="", topics=topics[:8])


async def analyze_text(provider: Provider, m: Material, notes: list[str]) -> Analysis:
    figs = [{"id": f.id, "page": f.page} for f in m.figures]
    try:
        c = await provider.complete(prompts.ANALYZER, [{"role": "user", "content": prompts.analyzer_user(m.name, digest(m, budget=20000), figs)}], max_tokens=2000)
        a = Analysis.model_validate(parse_json(c.text))
        valid = {p.n for p in m.pages}
        a.topics = [Topic(title=t.title[:60], pages=[n for n in t.pages if n in valid]) for t in a.topics[:8] if t.title.strip()]
        if not a.title.strip(): raise ValueError("empty title")
        return a
    except Exception as e:
        notes.append(f"analysis: fell back to the file outline ({type(e).__name__})")
        return _fallback(m)


async def analyze(provider: Provider, m: Material, refresh: bool = False) -> dict:
    cache = mdir(m.id) / _cache_name(provider)
    if cache.is_file() and not refresh:
        return json.loads(cache.read_text(encoding="utf-8"))
    notes: list[str] = []
    slots = asyncio.Semaphore(2)

    async def one(fig):
        async with slots: return await describe_and_trace(provider, m, fig, notes)

    chosen, types = await asyncio.to_thread(choose_figures, m, notes)
    text_task = analyze_text(provider, m, notes)
    results = await asyncio.gather(text_task, *[one(f) for f in chosen])
    a: Analysis = results[0]
    figures = [f for f in results[1:] if f and f["kind"] == "illustration"]
    diagrams = [f for f in results[1:] if f and f["kind"] == "diagram"]
    out = {"id": m.id, "name": m.name, "kind": m.kind, "pages": len(m.pages), "title": a.title, "subject": a.subject,
           "summary": a.summary, "teaching_profile": a.teaching_profile.model_dump(exclude_none=True),
           "topics": [t.model_dump() for t in a.topics], "figures": figures, "diagrams": diagrams, "figures_found": len(m.figures),
           "figure_types": types, "vision_calls": len(chosen),
           "notes": notes, "model": provider.model}
    cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out

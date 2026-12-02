"""
Narration audio for lesson steps (Phase 4, D-020).

  speech_text(step, lang)   what is spoken: English text, or the Devanagari+English `hi_speech` for Hinglish
  synthesize(...)           audio + word timings for one step, cached on disk by content hash
  providers: edge (free neural voices, word timings), gemini (Gemini TTS, uses GEMINI_API_KEY),
             elevenlabs (key needed, word timings), sarvam (Indian voices, key needed), fake (tests)
  voices()                  the catalog the player's voice menu shows, per language (only providers with a key)
  make_tts(voice_id)        "edge:hi-IN-MadhurNeural", "gemini:Kore", ... ; None = the server default

Word timings let the player highlight the exact word being spoken and know the true step length.
"""
from __future__ import annotations
import asyncio, base64, hashlib, json, os, re
from dataclasses import dataclass, field
from pathlib import Path
import httpx
from app import config

LANGS = ("english", "hinglish")


@dataclass
class Speech:
    audio: bytes
    ext: str                                            # "mp3" | "wav"
    words: list[dict] = field(default_factory=list)     # [{"w": "word", "t": start_ms, "d": duration_ms}]
    duration_ms: int = 0


class TTSError(Exception):
    pass


def speech_text(step: dict, lang: str) -> str:
    n = step.get("narration", {})
    if lang == "hinglish":
        return n.get("hi_speech") or n.get("hi") or n["en"]
    return n["en"]


def _clean(text: str) -> str:
    """Board markup (*blue*, !red!) is for the board, not the voice."""
    return re.sub(r"\s+", " ", re.sub(r"!([^!\n]+)!", r"\1", text.replace("*", ""))).strip()


# ---------------- providers ----------------
def _wav(pcm: bytes, rate: int = 24000) -> bytes:
    import io, wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm)
    return buf.getvalue()


class EdgeTTS:
    """Microsoft Edge read-aloud voices via `edge-tts`. Free, unofficial: fine for a prototype, swap for production."""
    name = "edge"
    # label, voice; the Multilingual voices read Devanagari and English in one natural voice (good for Hinglish)
    CATALOG = {
        "english": [("Neerja (Indian English, female)", "en-IN-NeerjaNeural"), ("Prabhat (Indian English, male)", "en-IN-PrabhatNeural"),
                    ("Ava (multilingual, female)", "en-US-AvaMultilingualNeural"), ("Andrew (multilingual, male)", "en-US-AndrewMultilingualNeural")],
        "hinglish": [("Swara (Hindi, female)", "hi-IN-SwaraNeural"), ("Madhur (Hindi, male)", "hi-IN-MadhurNeural"),
                     ("Ava (multilingual, female)", "en-US-AvaMultilingualNeural"), ("Andrew (multilingual, male)", "en-US-AndrewMultilingualNeural")],
    }

    def __init__(self, voice: str | None = None):
        self.fixed = voice
        self.VOICES = {"english": os.getenv("BROFESSOR_VOICE_EN", "en-IN-NeerjaNeural"),
                       "hinglish": os.getenv("BROFESSOR_VOICE_HI", "hi-IN-SwaraNeural")}

    def voice(self, lang: str) -> str: return self.fixed or self.VOICES[lang]

    async def synth(self, text: str, lang: str) -> Speech:
        try:
            import edge_tts
        except ImportError as e:
            raise TTSError("edge-tts is not installed (pip install edge-tts)") from e
        com = edge_tts.Communicate(text, self.voice(lang), rate=os.getenv("BROFESSOR_VOICE_RATE", "-5%"), boundary="WordBoundary")
        audio, words = bytearray(), []
        try:
            async for ch in com.stream():
                if ch["type"] == "audio": audio += ch["data"]
                elif ch["type"] == "WordBoundary":
                    words.append({"w": ch["text"], "t": round(ch["offset"] / 1e4), "d": round(ch["duration"] / 1e4)})
        except Exception as e:
            raise TTSError(f"Edge voice service failed: {type(e).__name__}") from e
        if not audio: raise TTSError("Edge voice service returned no audio")
        end = words[-1]["t"] + words[-1]["d"] if words else 0
        return Speech(bytes(audio), "mp3", words, end + 300)


_gem_lim = None


class GeminiTTS:
    """Gemini's native TTS (expressive, reads Hinglish naturally). Shares GEMINI_API_KEY; free tier has small limits,
    so the server falls back to Edge when it is rate limited. No word timings: the player follows the audio clock."""
    name = "gemini"
    MODEL = os.getenv("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts")
    CATALOG = [("Kore (firm, female)", "Kore"), ("Aoede (breezy, female)", "Aoede"), ("Leda (youthful, female)", "Leda"),
               ("Charon (informative, male)", "Charon"), ("Puck (upbeat, male)", "Puck"), ("Fenrir (excitable, male)", "Fenrir")]
    STYLE = os.getenv("GEMINI_TTS_STYLE", "Read this aloud like a friendly, clear Indian college professor teaching a class")

    def __init__(self, voice: str | None = None):
        self.fixed = voice or os.getenv("GEMINI_TTS_VOICE", "Kore")

    def voice(self, lang: str) -> str: return self.fixed

    async def synth(self, text: str, lang: str) -> Speech:
        key = os.getenv("GEMINI_API_KEY")
        if not key: raise TTSError("GEMINI_API_KEY is not set")
        body = {"contents": [{"parts": [{"text": f"{self.STYLE}:\n{text}"}]}],
                "generationConfig": {"responseModalities": ["AUDIO"],
                                     "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": self.fixed}}}}}
        from app.llm.provider import RateLimiter, _retry_after
        global _gem_lim
        if _gem_lim is None: _gem_lim = RateLimiter(int(os.getenv("GEMINI_TTS_RPM", "3") or 0))
        async with httpx.AsyncClient(timeout=90) as c:
            for attempt in range(2):
                await _gem_lim.wait()
                r = await c.post(f"https://generativelanguage.googleapis.com/v1beta/models/{self.MODEL}:generateContent",
                                 headers={"x-goog-api-key": key}, json=body)
                if r.status_code != 429: break
                wait = _retry_after(r)
                if attempt or wait is None or wait > 25 or "PerDay" in r.text: break
                await asyncio.sleep(wait + 0.5)
        if r.status_code == 429: raise TTSError("Gemini TTS rate limit")
        if r.status_code != 200: raise TTSError(f"Gemini TTS error {r.status_code}")
        try:
            part = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
        except (KeyError, IndexError, ValueError) as e:
            raise TTSError("Gemini TTS returned no audio") from e
        rate = int(re.search(r"rate=(\d+)", part.get("mimeType", "")) .group(1)) if "rate=" in part.get("mimeType", "") else 24000
        pcm = base64.b64decode(part["data"])
        return Speech(_wav(pcm, rate), "wav", [], int(len(pcm) / 2 / rate * 1000))


class ElevenLabsTTS:
    """ElevenLabs multilingual voices (very natural, Hindi + English). Key needed; free plan has a monthly character quota.
    Returns character timings, turned into word timings for exact captions."""
    name = "elevenlabs"
    MODEL = os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2")
    # public premade voices; add your own with ELEVENLABS_VOICES="Name=voice_id,Name2=voice_id2"
    CATALOG = [("Rachel (calm, female)", "21m00Tcm4TlvDq8ikWAM"), ("Adam (deep, male)", "pNInz6obpgDQGcFmaJgB")]

    def __init__(self, voice: str | None = None):
        self.fixed = voice or os.getenv("ELEVENLABS_VOICE_ID", self.catalog()[0][1])

    @classmethod
    def catalog(cls):
        extra = [tuple(x.split("=", 1)) for x in os.getenv("ELEVENLABS_VOICES", "").split(",") if "=" in x]
        return [(n.strip(), v.strip()) for n, v in extra] + cls.CATALOG

    def voice(self, lang: str) -> str: return self.fixed

    async def synth(self, text: str, lang: str) -> Speech:
        key = os.getenv("ELEVENLABS_API_KEY")
        if not key: raise TTSError("ELEVENLABS_API_KEY is not set")
        async with httpx.AsyncClient(timeout=90) as c:
            r = await c.post(f"https://api.elevenlabs.io/v1/text-to-speech/{self.fixed}/with-timestamps",
                             headers={"xi-api-key": key}, json={"text": text, "model_id": self.MODEL})
        if r.status_code != 200: raise TTSError(f"ElevenLabs error {r.status_code}")
        j = r.json()
        audio = base64.b64decode(j.get("audio_base64", ""))
        if not audio: raise TTSError("ElevenLabs returned no audio")
        al = j.get("alignment") or {}
        words, cur, start = [], "", None
        for ch, t0, t1 in zip(al.get("characters", []), al.get("character_start_times_seconds", []), al.get("character_end_times_seconds", [])):
            if ch.isspace():
                if cur: words.append({"w": cur, "t": round(start * 1000), "d": round((last - start) * 1000)})
                cur, start = "", None
            else:
                if start is None: start = t0
                cur += ch; last = t1
        if cur: words.append({"w": cur, "t": round(start * 1000), "d": round((last - start) * 1000)})
        end = words[-1]["t"] + words[-1]["d"] if words else 0
        return Speech(audio, "mp3", words, end + 300)


class SarvamTTS:
    """Sarvam Bulbul (Indian voices, good with code-mixed Hinglish). No word timings: the player estimates them."""
    name = "sarvam"

    def __init__(self, voice: str | None = None):
        self.fixed = voice if voice and voice != "default" else None

    def voice(self, lang: str) -> str:
        return self.fixed or os.getenv("SARVAM_SPEAKER_HI" if lang == "hinglish" else "SARVAM_SPEAKER_EN", "")

    async def synth(self, text: str, lang: str) -> Speech:
        key = os.getenv("SARVAM_API_KEY")
        if not key: raise TTSError("SARVAM_API_KEY is not set")
        body = {"text": text, "target_language_code": "hi-IN" if lang == "hinglish" else "en-IN"}
        if os.getenv("SARVAM_MODEL"): body["model"] = os.getenv("SARVAM_MODEL")
        if self.voice(lang): body["speaker"] = self.voice(lang)
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post("https://api.sarvam.ai/text-to-speech", headers={"api-subscription-key": key}, json=body)
        if r.status_code != 200: raise TTSError(f"Sarvam API error {r.status_code}")
        audios = r.json().get("audios") or []
        if not audios: raise TTSError("Sarvam returned no audio")
        return Speech(base64.b64decode(audios[0]), "wav")


class FakeTTS:
    """Deterministic stand-in for tests and offline demos: a silent WAV, 300 ms per word, with word timings."""
    name = "fake"
    calls = 0

    def __init__(self, voice: str | None = None): pass

    def voice(self, lang: str) -> str: return "fake-" + lang

    async def synth(self, text: str, lang: str) -> Speech:
        import io, wave
        FakeTTS.calls += 1
        ws = text.split(); ms = len(ws) * 300 + 300
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\0\0" * (8 * ms))
        return Speech(buf.getvalue(), "wav", [{"w": x, "t": i * 300, "d": 280} for i, x in enumerate(ws)], ms)


PROVIDERS = {"edge": EdgeTTS, "gemini": GeminiTTS, "elevenlabs": ElevenLabsTTS, "sarvam": SarvamTTS, "fake": FakeTTS}
KEYS = {"gemini": "GEMINI_API_KEY", "elevenlabs": "ELEVENLABS_API_KEY", "sarvam": "SARVAM_API_KEY"}


def make_tts(name: str | None = None, voice: str | None = None):
    """name = provider ("edge") or a voice id ("gemini:Kore"). None = BROFESSOR_TTS (default edge)."""
    name = (name or os.getenv("BROFESSOR_TTS", "edge")).strip()
    if name.lower() in ("off", "none", ""): return None
    if ":" in name and voice is None:
        name, voice = name.split(":", 1)
    name = name.lower()
    if name not in PROVIDERS: raise TTSError(f"unknown voice provider {name}")
    return PROVIDERS[name](voice)


def voices(lang: str) -> list[dict]:
    """Voices the player can offer for this language: Edge always, the others only when their key is set."""
    default = make_tts()
    out = []
    def add(prov: str, label: str, vid: str, note: str = ""):
        out.append({"id": f"{prov}:{vid}", "label": label, "provider": prov, "note": note})
    for label, v in EdgeTTS.CATALOG[lang]: add("edge", label, v, "free")
    if os.getenv(KEYS["gemini"]):
        for label, v in GeminiTTS.CATALOG: add("gemini", label, v, "Gemini, small free quota")
    if os.getenv(KEYS["elevenlabs"]):
        for label, v in ElevenLabsTTS.catalog(): add("elevenlabs", label, v, "ElevenLabs")
    if os.getenv(KEYS["sarvam"]):
        add("sarvam", "Sarvam Bulbul (Indian)", "default", "Sarvam")
    did = f"{default.name}:{default.voice(lang)}" if default else None
    for x in out: x["default"] = x["id"] == did
    return out


def valid_voice(vid: str, lang: str) -> bool:
    return any(v["id"] == vid for v in voices(lang))


# ---------------- cache ----------------
ROOT = config.DATA_DIR / "audio"
_locks: dict[str, asyncio.Lock] = {}
SAFE = re.compile(r"^[A-Za-z0-9_-]{1,120}$")


def _key(text: str, provider, lang: str) -> str:
    return hashlib.sha1(f"{provider.name}|{provider.voice(lang)}|{text}".encode()).hexdigest()[:12]


def cached(lid: str, lang: str, sid: str, text: str, provider) -> dict | None:
    meta = ROOT / lid / lang / f"{sid}-{_key(text, provider, lang)}.json"
    return json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else None


async def synthesize(lid: str, lang: str, step: dict, provider) -> dict:
    """Returns {"file", "words", "duration_ms"}; synthesizes once per (text, voice) and reuses the file afterwards."""
    sid = step["id"]
    if not (SAFE.match(lid) and SAFE.match(sid) and lang in LANGS): raise TTSError("bad lesson, step or language")
    text = _clean(speech_text(step, lang))
    k = _key(text, provider, lang)
    hit = cached(lid, lang, sid, text, provider)
    if hit: return hit
    lock = _locks.setdefault(f"{lid}/{lang}/{sid}/{k}", asyncio.Lock())
    async with lock:
        hit = cached(lid, lang, sid, text, provider)
        if hit: return hit
        sp = await provider.synth(text, lang)
        d = ROOT / lid / lang; d.mkdir(parents=True, exist_ok=True)
        name = f"{sid}-{k}.{sp.ext}"
        (d / name).write_bytes(sp.audio)
        meta = {"file": f"{lid}/{lang}/{name}", "words": sp.words, "duration_ms": sp.duration_ms, "voice": provider.voice(lang)}
        (d / f"{sid}-{k}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        return meta


def audio_path(rel: str) -> Path | None:
    """Resolve a cached audio file safely (no path traversal)."""
    parts = rel.split("/")
    if len(parts) != 3 or not SAFE.match(parts[0]) or parts[1] not in LANGS or not re.match(r"^[A-Za-z0-9_-]+\.(mp3|wav)$", parts[2]):
        return None
    p = ROOT / parts[0] / parts[1] / parts[2]
    return p if p.is_file() else None

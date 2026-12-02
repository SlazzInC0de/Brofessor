import tempfile, time
from pathlib import Path
from fastapi.testclient import TestClient
from app import tts


def test_speech_text_and_markup():
    step = {"id": "s1", "narration": {"en": "The *root* is !never! empty.", "hi": "Root *kabhi* khali nahi.", "hi_speech": "रूट कभी खाली नहीं."}}
    assert tts._clean(tts.speech_text(step, "english")) == "The root is never empty."
    assert tts.speech_text(step, "hinglish") == "रूट कभी खाली नहीं."
    assert tts.speech_text({"narration": {"en": "x", "hi": "y"}}, "hinglish") == "y"


def _client(monkeypatch):
    tmp = Path(tempfile.mkdtemp())
    from app import store
    monkeypatch.setenv("BROFESSOR_TTS", "fake")
    monkeypatch.setattr(tts, "ROOT", tmp / "audio")
    monkeypatch.setattr(store, "DIR", tmp / "lessons")
    from app.main import app
    return TestClient(app)


def test_step_audio_is_made_once_and_served(monkeypatch):
    c = _client(monkeypatch)
    assert c.get("/api/health").json()["tts"] == "fake"
    before = tts.FakeTTS.calls
    r = c.get("/api/tts/bst-insertion/english/s1")          # a hand-written sample shipped with the frontend
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["url"].startswith("/api/audio/bst-insertion/english/s1-") and j["words"] and j["duration_ms"] > 0
    assert "*" not in " ".join(w["w"] for w in j["words"])
    assert c.get("/api/tts/bst-insertion/english/s1").json() == j
    assert tts.FakeTTS.calls == before + 1                    # cached on disk
    a = c.get(j["url"])
    assert a.status_code == 200 and a.content.startswith(b"RIFF") and a.headers["content-type"] == "audio/wav" and "immutable" in a.headers["cache-control"]
    h = c.get("/api/tts/bst-insertion/hinglish/s1").json()   # Hinglish speaks the Devanagari + English text
    assert h["url"] != j["url"]


def test_bad_requests(monkeypatch):
    c = _client(monkeypatch)
    assert c.get("/api/tts/bst-insertion/english/nope").status_code == 404
    assert c.get("/api/tts/no-such-lesson/english/s1").status_code == 404
    assert c.get("/api/tts/bst-insertion/french/s1").status_code == 422
    assert c.get("/api/audio/bst-insertion/english/..%2F..%2Fsecret.mp3").status_code == 404
    assert c.get("/api/audio/x/english/missing.mp3").status_code == 404


def test_generation_voices_steps_in_background(monkeypatch):
    c = _client(monkeypatch)
    from app import config
    monkeypatch.setattr(config, "PROVIDER", "replay"); monkeypatch.setattr(config, "MODEL", "replay")
    r = c.get("/api/generate", params={"topic": "Binary search tree insertion", "language": "english"})
    assert r.status_code == 200 and "event: done" in r.text
    for _ in range(50):                                       # prefetch runs alongside the stream
        if len(list(tts.ROOT.rglob("*.json"))) >= 6: break
        time.sleep(0.05)
    assert len(list(tts.ROOT.rglob("*.json"))) >= 6


def test_voice_catalog_and_ids(monkeypatch):
    monkeypatch.setenv("BROFESSOR_TTS", "edge")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False); monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False); monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    v = tts.voices("hinglish")
    assert {x["provider"] for x in v} == {"edge"} and sum(x["default"] for x in v) == 1
    assert next(x for x in v if x["default"])["id"] == "edge:hi-IN-SwaraNeural"
    monkeypatch.setenv("GEMINI_API_KEY", "k"); monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    ids = [x["id"] for x in tts.voices("english")]
    assert "gemini:Kore" in ids and "elevenlabs:21m00Tcm4TlvDq8ikWAM" in ids
    assert tts.make_tts("gemini:Kore").voice("english") == "Kore"       # case kept
    assert tts.make_tts("edge:hi-IN-MadhurNeural").voice("english") == "hi-IN-MadhurNeural"
    assert tts.valid_voice("gemini:Kore", "english") and not tts.valid_voice("gemini:../x", "english")


def test_premium_voice_falls_back_to_edge(monkeypatch):
    c = _client(monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    async def boom(self, text, lang): raise tts.TTSError("Gemini TTS rate limit")
    monkeypatch.setattr(tts.GeminiTTS, "synth", boom)
    async def edge_ok(self, text, lang): return tts.Speech(b"ID3fake", "mp3", [{"w": "x", "t": 0, "d": 100}], 400)
    monkeypatch.setattr(tts.EdgeTTS, "synth", edge_ok)
    r = c.get("/api/tts/bst-insertion/english/s2", params={"voice": "gemini:Kore"})
    assert r.status_code == 200 and r.json()["fallback"] is True
    assert c.get("/api/tts/bst-insertion/english/s2", params={"voice": "nope:x"}).status_code == 400
    assert any(v["id"] == "gemini:Kore" for v in c.get("/api/voices", params={"lang": "english"}).json()["voices"])


def test_gemini_and_elevenlabs_parsing(monkeypatch):
    import asyncio, base64, httpx
    pcm = b"\x00\x01" * 2400
    class R:
        def __init__(self, j): self.status_code, self._j = 200, j
        def json(self): return self._j
    calls = {}
    async def fake_post(self, url, headers=None, json=None):
        calls["url"] = url; calls["body"] = json
        if "elevenlabs" in url:
            chars = list("hi yo")
            return R({"audio_base64": base64.b64encode(b"ID3x").decode(), "alignment": {"characters": chars,
                      "character_start_times_seconds": [0, .1, .2, .3, .4], "character_end_times_seconds": [.1, .2, .3, .4, .5]}})
        return R({"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;codec=pcm;rate=24000", "data": base64.b64encode(pcm).decode()}}]}}]})
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    monkeypatch.setenv("GEMINI_API_KEY", "k"); monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    g = asyncio.run(tts.make_tts("gemini:Puck").synth("Hello class", "english"))
    assert g.ext == "wav" and g.audio.startswith(b"RIFF") and g.duration_ms == 100
    assert calls["body"]["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Puck"
    e = asyncio.run(tts.make_tts("elevenlabs:abc").synth("hi yo", "english"))
    assert [w["w"] for w in e.words] == ["hi", "yo"] and e.words[1]["t"] == 300 and "abc/with-timestamps" in calls["url"]

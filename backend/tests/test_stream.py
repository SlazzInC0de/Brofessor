"""The stream contract the player relies on (Phase 7): every step carries its index, a failure mid-way sends the
steps that were ready and then one error event, and a failed lesson is never cached."""
import json, tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from tests.test_api import parse_sse

FIX = Path(__file__).parent / "fixtures" / "bst-replay.json"


def test_failure_mid_stream_keeps_indices_and_is_not_cached(monkeypatch):
    tmp = Path(tempfile.mkdtemp())
    responses = json.loads(FIX.read_text(encoding="utf-8"))["responses"][:4]     # plan, s0 (broken + fixed), s1
    short = tmp / "short.json"; short.write_text(json.dumps({"responses": responses}), encoding="utf-8")
    from app import config, store, tts
    monkeypatch.setattr(config, "PROVIDER", "replay"); monkeypatch.setattr(config, "MODEL", "replay")
    monkeypatch.setattr(config, "REPLAY_FILE", str(short))
    monkeypatch.setattr(store, "DIR", tmp / "lessons"); monkeypatch.setattr(tts, "ROOT", tmp / "audio")
    monkeypatch.setenv("BROFESSOR_TTS", "off")
    import app.main as m
    m._hits.clear()
    c = TestClient(m.app)
    q = {"topic": "Binary search tree insertion", "language": "english"}
    evs = parse_sse(c.get("/api/generate", params=q).text)
    kinds = [e for e, _ in evs]
    assert kinds == ["plan", "step", "step", "error"]
    assert [d["index"] for e, d in evs if e == "step"] == [0, 1]
    assert "Traceback" not in evs[-1][1]["message"]
    assert store.recent() == []                                   # a broken lesson is not cached

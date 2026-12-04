import json, os, time
from pathlib import Path
from fastapi.testclient import TestClient


def _meta(d: Path, lid: str, material=None, age_days=0.0):
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{lid}.json").write_text(json.dumps({"id": lid, "steps": []}), encoding="utf-8")
    (d / f"{lid}.meta.json").write_text(json.dumps({"id": lid, "title": lid, "material": material,
                                                    "created": int(time.time() - age_days * 86400)}), encoding="utf-8")


def test_material_lessons_are_never_listed(tmp_path, monkeypatch):
    from app import store
    monkeypatch.setattr(store, "DIR", tmp_path / "lessons")
    _meta(store.DIR, "bubble-sort-1")
    _meta(store.DIR, "my-notes-2", material={"id": "abc123abc123", "title": "My private notes.pdf"})
    ids = [l["id"] for l in store.recent()]
    assert ids == ["bubble-sort-1"]
    assert "material" not in store.recent()[0]


def test_purge_removes_old_material_and_its_lessons(tmp_path, monkeypatch):
    from app import store, tts, config
    monkeypatch.setattr(store, "DIR", tmp_path / "lessons")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(tts, "ROOT", tmp_path / "audio")
    _meta(store.DIR, "old-notes", material={"id": "aaaaaaaaaaaa", "title": "x"}, age_days=10)
    _meta(store.DIR, "new-notes", material={"id": "bbbbbbbbbbbb", "title": "y"}, age_days=1)
    _meta(store.DIR, "topic", age_days=30)                       # topic lessons are kept
    (tmp_path / "audio" / "old-notes").mkdir(parents=True)
    old = tmp_path / "materials" / "aaaaaaaaaaaa"; old.mkdir(parents=True)
    (old / "material.json").write_text("{}")
    os.utime(old, (time.time() - 10 * 86400,) * 2)
    (tmp_path / "materials" / "bbbbbbbbbbbb").mkdir(parents=True)
    assert store.purge_material(7) == 1
    assert not old.exists() and (tmp_path / "materials" / "bbbbbbbbbbbb").exists()
    assert not (store.DIR / "old-notes.json").exists() and (store.DIR / "new-notes.json").exists()
    assert (store.DIR / "topic.json").exists() and not (tmp_path / "audio" / "old-notes").exists()


def test_uploads_can_be_turned_off(monkeypatch):
    import app.main as m
    monkeypatch.setattr(m.config, "UPLOADS", False)
    c = TestClient(m.app)
    assert c.get("/api/health").json()["uploads"] is False
    r = c.post("/api/materials", files={"file": ("notes.txt", b"hello " * 50, "text/plain")})
    assert r.status_code == 403
    assert c.get("/api/generate", params={"material": "abcabcabcabc"}).status_code == 403
    assert c.get("/api/materials/abcabcabcabc").status_code == 403

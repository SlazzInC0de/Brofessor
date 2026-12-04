"""Generated lessons are cached on disk: a topic is paid for once and replayed for free."""
import json, time
from pathlib import Path
from app import config
from app.dsl.schema import Lesson, dump

DIR = config.DATA_DIR / "lessons"


def _p(lid: str, kind: str = "lesson") -> Path:
    safe = "".join(ch for ch in lid if ch.isalnum() or ch in "-_")
    return DIR / (f"{safe}.json" if kind == "lesson" else f"{safe}.meta.json")


def get(lid: str) -> dict | None:
    p = _p(lid)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def put(lesson: Lesson, meta: dict) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    _p(lesson.id).write_text(json.dumps(dump(lesson), ensure_ascii=False, indent=1), encoding="utf-8")
    _p(lesson.id, "meta").write_text(json.dumps({**meta, "created": int(time.time())}, ensure_ascii=False, indent=1), encoding="utf-8")


def recent(limit: int = 20) -> list[dict]:
    """Public list of recently generated topic lessons. Lessons made from uploaded material are never listed:
    they are unlisted (reachable only by their unguessable id) and deleted with the material (see purge)."""
    if not DIR.exists(): return []
    out = []
    for m in sorted(DIR.glob("*.meta.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        meta = json.loads(m.read_text(encoding="utf-8"))
        if meta.get("material"): continue
        out.append({k: meta.get(k) for k in ("id", "title", "subject", "topic", "level", "languages", "model", "created", "steps")})
        if len(out) >= limit: break
    return out


def purge_material(days: float) -> int:
    """Delete uploaded material (extracted text, figures, traced strokes) and every lesson and audio file made from it,
    once older than `days`. Returns how many materials were removed."""
    import shutil
    from app import tts
    from app.material import extract
    cutoff = time.time() - days * 86400
    gone = 0
    if DIR.exists():
        for m in DIR.glob("*.meta.json"):
            meta = json.loads(m.read_text(encoding="utf-8"))
            if meta.get("material") and meta.get("created", 0) < cutoff:
                lid = meta["id"]
                _p(lid).unlink(missing_ok=True); m.unlink(missing_ok=True)
                shutil.rmtree(tts.ROOT / lid, ignore_errors=True)
    root = extract.root()
    if root.exists():
        for d in root.iterdir():
            if d.is_dir() and d.stat().st_mtime < cutoff:
                shutil.rmtree(d, ignore_errors=True); gone += 1
    return gone

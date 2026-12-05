"""Phase 5: uploaded material -> extraction, analysis, figure tracing, material-grounded lesson (D-021)."""
import asyncio, io, json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.llm import prompts
from app.llm.provider import Provider, Completion

FIX = Path(__file__).parent / "fixtures"
CELL_PARTS = [{"name": "Nucleus", "box": [383, 357, 567, 614]}, {"name": "Mitochondrion", "box": [200, 590, 360, 700]},
              {"name": "Vacuole", "box": [585, 590, 750, 730]}, {"name": "Cell membrane", "box": [130, 200, 800, 830]}]


def make_pdf() -> bytes:
    import pymupdf
    doc = pymupdf.open()
    p1 = doc.new_page(); p1.insert_text((72, 72), "The Cell\nThe cell is the basic unit of life.\nEvery cell is enclosed by a cell membrane.", fontsize=12)
    p2 = doc.new_page(); p2.insert_text((72, 72), "Organelles\nThe nucleus holds DNA. Mitochondria make ATP.", fontsize=12)
    p2.insert_image(pymupdf.Rect(72, 150, 522, 500), filename=str(FIX / "cell.png"))
    p3 = doc.new_page(); p3.insert_text((72, 72), "Summary\nCells, membranes and organelles.", fontsize=12)
    return doc.tobytes()


def make_pptx() -> bytes:
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1]); s.shapes.title.text = "Plant cell"; s.placeholders[1].text = "Has a cell wall\nHas a large vacuole"
    s.notes_slide.notes_text_frame.text = "Compare with animal cells."
    s2 = prs.slides.add_slide(prs.slide_layouts[5]); s2.shapes.title.text = "Diagram"
    s2.shapes.add_picture(str(FIX / "cell.png"), Inches(1), Inches(1.5), Inches(6))
    buf = io.BytesIO(); prs.save(buf); return buf.getvalue()


class Scripted(Provider):
    """Answers by stage (the system prompt), so parallel calls don't depend on order."""
    name = "scripted"

    def __init__(self, vision=True, kind="illustration"):
        super().__init__("scripted-1"); self.vision = vision; self.kind = kind; self.seen = []

    async def complete(self, system, messages, max_tokens=4000, images=None, thinking=None):
        self.seen.append((system[:40], messages[-1]["content"], bool(images)))
        if system == prompts.FIGURE:
            if not self.vision: raise RuntimeError("no vision")
            out = ({"kind": "illustration", "title": "Animal cell", "parts": CELL_PARTS} if self.kind == "illustration" else
                   {"kind": "diagram", "title": "Cell parts", "parts": [], "structure": "Cell -> Nucleus, Cell -> Mitochondrion"})
        elif system == prompts.ANALYZER:
            out = {"title": "The Cell", "subject": "Biology", "summary": "Basics of cells.",
                   "teaching_profile": {"subject_type": "biology", "content_type": "concept", "level": "Basics", "pace": "normal"},
                   "topics": [{"title": "Cell basics", "pages": [1, 2]}, {"title": "Summary", "pages": [3, 99]}]}
        elif system.startswith(prompts.PLANNER[:60]):
            out = {"title": "The Cell", "subject": "Biology",
                   "steps": [{"id": "s0", "title": "Cell", "goal": "What a cell is", "board": "heading + note", "pages": [1]},
                             {"id": "s1", "title": "Organelles", "goal": "Parts of the cell", "board": "traced fig1, nucleus, mitochondrion", "pages": [2]},
                             {"id": "s2", "title": "Recap", "goal": "Recap", "board": "side_note", "pages": [3]}],
                   "quiz": [{"q": "Basic unit of life?", "options": ["Atom", "Cell"], "answer": 1}]}
        else:
            step = messages[0]["content"].split('Use id "')[1].split('"')[0]
            if step == "s0":
                out = {"narration": {"en": "A cell is the basic unit of life."}, "actions": [{"type": "heading", "text": "The Cell"}, {"type": "side_note", "text": "Basic unit of *life*"}]}
            elif step == "s1":
                acts = [{"type": "traced_figure", "id": "cell", "src": "fig1"},
                        {"type": "figure_part", "figure": "cell", "part": "nucleus", "label": "Nucleus"},
                        {"type": "figure_part", "figure": "cell", "part": "mitochondrion", "label": "Mitochondrion"},
                        {"type": "highlight", "target": "cell.nucleus"}]
                if len(messages) == 1:     # first try: a part that does not exist -> repaired
                    acts.insert(1, {"type": "figure_part", "figure": "cell", "part": "golgi"})
                out = {"narration": {"en": "Here is the cell from your notes."}, "actions": acts}
            else:
                out = {"narration": {"en": "Recap."}, "actions": [{"type": "side_note", "text": "Cells have *organelles*"}]}
        return Completion(json.dumps(out), 10, 10, 0)


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    from app import config, store
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(store, "DIR", tmp_path / "lessons")
    return tmp_path


def test_extract_pdf_and_pptx(data_dir):
    from app.material.extract import ingest, digest, MaterialError
    pdf = make_pdf()
    m = ingest(pdf, "cells.pdf")
    assert m.kind == "pdf" and len(m.pages) == 3 and "basic unit of life" in m.pages[0].text
    assert [f.page for f in m.figures] == [2] and m.pages[1].figures == ["fig1"]
    assert "--- Page 2 [figures: fig1] ---" in digest(m)
    assert ingest(pdf, "again.pdf").id == m.id                     # same bytes -> cached
    p = ingest(make_pptx(), "plant.pptx")
    assert p.kind == "pptx" and "large vacuole" in p.pages[0].text and "Notes: Compare" in p.pages[0].text
    assert len(p.figures) == 1 and p.figures[0].page == 2
    for bad, name in [(b"", "a.pdf"), (b"hello", "a.pdf"), (b"x" * 10, "a.docx")]:
        with pytest.raises(MaterialError): ingest(bad, name)


def test_trace_removes_labels_and_finds_parts():
    from app.material.trace import trace
    parts = [{"key": p["name"].lower().replace(" ", "_"), "box": p["box"]} for p in CELL_PARTS]
    d = trace(str(FIX / "cell.png"), parts)
    assert set(d["organs"]) == {"nucleus", "mitochondrion", "vacuole", "cell_membrane"}
    W, H = d["size"]
    cx, cy = d["organs"]["nucleus"]["centroid"]
    assert abs(cx / W - 0.48) < 0.05 and abs(cy / H - 0.49) < 0.05
    # labels and leader lines are gone: the body outline is the cell, not the whole image
    x, y, w, h = d["bbox"]
    assert w / W < 0.75 and h / H < 0.72


def test_analyze_with_and_without_vision(data_dir):
    from app.material.extract import ingest
    from app.material.analyze import analyze
    m = ingest(make_pdf(), "cells.pdf")
    a = asyncio.run(analyze(Scripted(), m))
    assert a["title"] == "The Cell" and a["teaching_profile"]["subject_type"] == "biology"
    assert a["topics"][1]["pages"] == [3]                                   # page 99 does not exist
    assert a["figures"][0]["id"] == "fig1" and "nucleus" in a["figures"][0]["parts"]
    assert a["figures"][0]["labels"]["cell_membrane"] == "Cell membrane"
    assert (data_dir / "materials" / m.id / "traced" / "fig1.json").is_file()
    b = asyncio.run(analyze(Scripted(vision=False), m, refresh=True))
    assert b["figures"] == [] and any("vision" in n for n in b["notes"])


def test_material_lesson_draws_traced_figure(data_dir, monkeypatch):
    import app.main as main
    p = Scripted()
    monkeypatch.setattr(main, "make_provider", lambda *a, **k: p)
    c = TestClient(main.app)
    r = c.post("/api/materials", files={"file": ("cells.pdf", make_pdf(), "application/pdf")})
    assert r.status_code == 200, r.text
    a = r.json(); mid = a["id"]
    assert c.get(f"/api/materials/{mid}").json()["title"] == "The Cell"
    fig = c.get(f"/api/materials/{mid}/figures/fig1.json").json()
    assert "nucleus" in fig["organs"] and fig["labels"]["nucleus"] == "Nucleus"
    assert c.get(f"/api/materials/{mid}/figures/fig1.png").status_code == 200
    assert c.get(f"/api/materials/{mid}/figures/..%2Fmaterial.json").status_code == 404
    assert c.get("/api/materials/zzz").status_code == 404
    r = c.get("/api/generate", params={"material": mid, "focus": "Cell basics"})
    from tests.test_api import parse_sse
    evs = parse_sse(r.text)
    assert [e for e, _ in evs] == ["plan", "step", "step", "step", "done"], evs[-1]
    assert evs[0][1]["credit"] == "From your material: The Cell"
    fig_step = evs[2][1]["step"]
    assert fig_step["actions"][0] == {"type": "traced_figure", "id": "cell", "src": f"/api/materials/{mid}/figures/fig1.json", "outline": True}
    assert all(a.get("part") != "golgi" for a in fig_step["actions"])
    assert evs[-1][1]["metrics"]["steps_repaired"] == 1
    # the step writer was given the source page text, and the planner the material
    assert any("Mitochondria make ATP" in s[1] for s in p.seen if 'Use id "s1"' in s[1])
    assert any("Figures you can redraw" in s[1] and "fig1" in s[1] for s in p.seen)
    # upload rejects junk
    assert c.post("/api/materials", files={"file": ("x.docx", b"nope", "application/octet-stream")}).status_code == 400


def test_rate_limiter_and_retry_after():
    import time as _t
    from app.llm.provider import RateLimiter, _retry_after
    class R:
        def __init__(self, text, headers=None): self.text, self.headers = text, headers or {}
    assert _retry_after(R('{"details":[{"retryDelay": "37s"}]}')) == 37
    assert _retry_after(R("", {"retry-after": "5"})) == 5
    assert _retry_after(R("nothing")) is None
    lim = RateLimiter(3)
    async def go():
        t = _t.monotonic()
        for _ in range(3): await lim.wait()
        return _t.monotonic() - t
    assert asyncio.run(go()) < 0.5


def test_diagram_figures_are_rebuilt_not_traced(data_dir):
    from app.material.extract import ingest
    from app.material.analyze import analyze
    m = ingest(make_pdf(), "cells.pdf")
    a = asyncio.run(analyze(Scripted(kind="diagram"), m))
    assert a["figures"] == [] and a["diagrams"][0]["structure"].startswith("Cell -> Nucleus")
    assert not (data_dir / "materials" / m.id / "traced" / "fig1.json").exists()


def test_block_diagram_is_detected_as_boxy():
    from app.material.trace import trace, looks_boxy
    W, H = 900, 600
    nb = lambda a, b, c, d: [a / W * 1000, b / H * 1000, c / W * 1000, d / H * 1000]
    d = trace(str(FIX / "blocks.png"), [{"key": "input", "box": nb(50, 250, 200, 350)}, {"key": "cpu", "box": nb(350, 150, 560, 450)},
                                        {"key": "output", "box": nb(700, 250, 850, 350)}, {"key": "memory", "box": nb(380, 480, 530, 570)}])
    assert looks_boxy(d)
    cell = trace(str(FIX / "cell.png"), [{"key": p["name"], "box": p["box"]} for p in CELL_PARTS])
    assert not looks_boxy(cell)


def test_traced_figure_needs_an_empty_main():
    from app.dsl.schema import Step
    from app.pipeline.validate import Registry, check_step
    reg = Registry(figures={"fig1": {"nucleus"}})
    st = Step.model_validate({"id": "s1", "title": "t", "narration": {"en": "x"}, "actions": [
        {"type": "flowchart", "id": "f", "nodes": [{"id": "a", "text": "A"}], "edges": []},
        {"type": "traced_figure", "id": "cell", "src": "fig1"}]})
    assert any("new_page" in e for e in check_step(st, reg, "classic"))
    reg = Registry(figures={"fig1": {"nucleus"}})
    st = Step.model_validate({"id": "s1", "title": "t", "narration": {"en": "x"}, "actions": [
        {"type": "traced_figure", "id": "cell", "src": "fig1"},
        {"type": "array", "id": "arr", "values": [1, 2]}]})
    assert any("traced figure fills main" in e for e in check_step(st, reg, "classic"))

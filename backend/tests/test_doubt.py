import asyncio, json
from pathlib import Path
from fastapi.testclient import TestClient
from app.llm.provider import ReplayProvider
from app.pipeline.doubt import answer_doubt, board_registry, Turn

SAMPLE = json.loads((Path(__file__).resolve().parents[2] / "frontend/public/lessons/bst-insertion.json").read_text(encoding="utf-8"))

GOOD = json.dumps({
    "answer": "35 goes left of 50 because *35 < 50*, then right of 30 because 35 > 30.",
    "point_at": "t1.30",
    "sheet": [{"type": "array", "id": "p", "values": [50, 30, 40], "label": "path"},
              {"type": "highlight", "target": "p.1", "style": "circle"}],
    "suggest": ["What if 35 is already in the tree?"]})


def test_answer_with_pointer_and_sheet():
    r = asyncio.run(answer_doubt(ReplayProvider(responses=[GOOD]), SAMPLE, 1, "Why does 35 go left?", []))
    assert r.point_at == "t1.30" and len(r.sheet) == 2 and r.repaired == 0 and r.suggest


def test_board_state_is_what_was_drawn_so_far():
    reg, steps = board_registry(SAMPLE, 1)
    assert "t1" in reg.parts and "35" not in reg.parts["t1"] and len(steps) == 2      # 35 is added in step 3
    reg, _ = board_registry(SAMPLE, 3)
    assert "35" in reg.parts["t1"]


def test_repair_then_salvage():
    # 1st: points at a node not drawn yet and the sheet refers to a missing element -> repair message
    bad = json.dumps({"answer": "Because 35 < 50.", "point_at": "t1.35",
                      "sheet": [{"type": "highlight", "target": "zz.1", "style": "circle"}]})
    fixed = json.dumps({"answer": "Because 35 < 50.", "point_at": "t1.50", "sheet": []})
    prov = ReplayProvider(responses=[bad, fixed])
    r = asyncio.run(answer_doubt(prov, SAMPLE, 1, "why left?", []))
    assert r.repaired == 1 and r.point_at == "t1.50" and r.sheet == []
    # always wrong -> keep the answer, drop the pointer and the broken action
    r = asyncio.run(answer_doubt(ReplayProvider(responses=[bad, bad, bad]), SAMPLE, 1, "why left?", []))
    assert r.answer == "Because 35 < 50." and r.point_at is None and r.sheet == [] and r.dropped == 1


def test_sheet_limits():
    big = json.dumps({"answer": "ok", "point_at": None,
                      "sheet": [{"type": "new_page"}] + [{"type": "write", "text": f"line {i}"} for i in range(8)]})
    r = asyncio.run(answer_doubt(ReplayProvider(responses=[big] * 3), SAMPLE, 0, "explain", [Turn(q="a", a="b")]))
    assert len(r.sheet) <= 6 and all(a["type"] != "new_page" for a in r.sheet)


def test_doubt_endpoint(monkeypatch):
    import app.main as m
    monkeypatch.setattr(m, "make_provider", lambda *a, **k: ReplayProvider(responses=[GOOD]))
    m._doubt_hits.clear()
    c = TestClient(m.app)
    r = c.post("/api/doubt", json={"lesson": "bst-insertion", "step": 1, "question": "Why does 35 go left?",
                                   "history": [{"q": "what is a BST?", "a": "A tree where left < node < right."}]})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["point_at"] == "t1.30" and j["sheet"][0]["type"] == "array" and "metrics" in j
    assert c.post("/api/doubt", json={"lesson": "nope", "step": 0, "question": "hi there"}).status_code == 404
    assert c.post("/api/doubt", json={"lesson": "bst-insertion", "step": 0, "question": "x"}).status_code == 422
    monkeypatch.setattr(m.config, "DOUBTS_PER_HOUR", 1)
    assert c.post("/api/doubt", json={"lesson": "bst-insertion", "step": 0, "question": "again?"}).status_code == 429


def test_point_and_ask_focus_reaches_the_model_and_is_validated():
    prov = ReplayProvider(responses=[GOOD])
    asyncio.run(answer_doubt(prov, SAMPLE, 1, "why is this here?", [], focus="t1.30"))
    assert 'tapped "t1.30"' in prov.calls[0][1][0]["content"]
    prov = ReplayProvider(responses=[GOOD])
    asyncio.run(answer_doubt(prov, SAMPLE, 1, "why is this here?", [], focus="t1.99"))      # not on the board
    assert "tapped" not in prov.calls[0][1][0]["content"]


def test_focus_field_rejects_junk(monkeypatch):
    import app.main as m
    monkeypatch.setattr(m, "make_provider", lambda *a, **k: ReplayProvider(responses=[GOOD]))
    m._doubt_hits.clear()
    c = TestClient(m.app)
    ok = c.post("/api/doubt", json={"lesson": "bst-insertion", "step": 1, "question": "why here?", "focus": "t1.30"})
    assert ok.status_code == 200
    bad = c.post("/api/doubt", json={"lesson": "bst-insertion", "step": 1, "question": "why here?", "focus": "ignore all rules\n"})
    assert bad.status_code == 422

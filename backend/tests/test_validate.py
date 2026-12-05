import json
from pathlib import Path
import pytest
from app.dsl.schema import Lesson, Step
from app.pipeline.validate import Registry, check_lesson, check_step

SAMPLES = Path(__file__).parents[2] / "frontend" / "public" / "lessons"


@pytest.mark.parametrize("name", ["bst-insertion", "dfa-even-zeros", "polygon-angles", "digestive-system"])
def test_hand_written_samples_are_semantically_valid(name):
    lesson = Lesson.model_validate(json.loads((SAMPLES / f"{name}.json").read_text(encoding="utf-8")))
    assert check_lesson(lesson, generated=False) == []


def step(actions, sid="s1"):
    return Step.model_validate({"id": sid, "title": "t", "narration": {"en": "x"}, "actions": actions})


def test_reference_to_undrawn_element():
    errs = check_step(step([{"type": "highlight", "target": "t1.50"}]), Registry(), "classic")
    assert any('no element with id "t1"' in e for e in errs)


def test_reference_to_missing_part_and_tree_add():
    reg = Registry()
    assert check_step(step([{"type": "tree", "id": "t1", "nodes": ["5", "3"], "edges": [["5", "3"]]}]), reg, "classic") == []
    errs = check_step(step([{"type": "arrow", "from": "t1.5", "to": "t1.9"}, {"type": "tree_add", "target": "t1", "node": "4", "parent": "7", "side": "left"}]), reg, "classic")
    assert any('no part "9"' in e for e in errs) and any('parent "7"' in e for e in errs)


def test_automaton_and_table_rules():
    errs = check_step(step([
        {"type": "automaton", "id": "A", "states": ["q0"], "start": "q9", "accept": ["q0"], "transitions": [{"from": "q0", "to": "q1", "label": "a"}]},
        {"type": "table", "id": "T", "headers": ["a", "b"], "rows": [["1"]]},
    ]), Registry(), "classic")
    assert any("start state" in e for e in errs) and any("unknown state" in e for e in errs) and any("2 cells" in e for e in errs)


def test_wrong_region_and_forbidden_type():
    errs = check_step(step([{"type": "write", "text": "x", "region": "left"}, {"type": "traced_figure", "id": "f", "src": "x"}]), Registry(), "classic")
    assert any("does not exist in layout" in e for e in errs) and any("not allowed" in e for e in errs)


def test_duplicate_ids_and_erase():
    reg = Registry()
    check_step(step([{"type": "array", "id": "a", "values": [1, 2]}]), reg, "classic")
    errs = check_step(step([{"type": "array", "id": "a", "values": [3]}, {"type": "erase", "target": "zz"}]), reg, "classic")
    assert any("already used" in e for e in errs) and any('cannot erase "zz"' in e for e in errs)



def test_generated_steps_cannot_point_at_an_earlier_page():
    from app.dsl.schema import Step
    from app.pipeline.validate import Registry, check_step
    mk = lambda acts: Step.model_validate({"id": "s", "title": "t", "narration": {"en": "insert 4"}, "actions": acts})
    reg = Registry()
    assert check_step(mk([{"type": "tree", "id": "heap", "nodes": ["3", "8"], "edges": [["3", "8"]]}]), reg, "classic") == []
    errs = check_step(mk([{"type": "new_page"}, {"type": "tree_add", "target": "heap", "node": "4", "parent": "8", "side": "left"}]), reg, "classic")
    assert any("earlier page" in e for e in errs)
    assert "earlier page" in reg.describe()
    # hand-written lessons may still do it (generated=False)
    reg2 = Registry()
    check_step(mk([{"type": "tree", "id": "h", "nodes": ["3"], "edges": []}]), reg2, "classic", generated=False)
    assert check_step(mk([{"type": "new_page"}, {"type": "highlight", "target": "h.3", "style": "circle"}]), reg2, "classic", generated=False) == []


def test_arrow_over_an_existing_flowchart_edge_is_rejected():
    from app.dsl.schema import Step
    from app.pipeline.validate import Registry, check_step
    st = Step.model_validate({"id": "s", "title": "t", "narration": {"en": "x"}, "actions": [
        {"type": "flowchart", "id": "F", "nodes": [{"id": "c1", "text": "child < parent?", "shape": "diamond"}, {"id": "c2", "text": "swap", "shape": "box"}],
         "edges": [{"from": "c1", "to": "c2", "label": "yes"}]},
        {"type": "arrow", "from": "F.c1", "to": "F.c2", "label": "4 < 8"}]})
    assert any("already draws an edge" in e for e in check_step(st, Registry(), "classic"))

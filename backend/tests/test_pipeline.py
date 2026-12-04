import asyncio, json
from app.llm.provider import ReplayProvider, parse_json
from app.pipeline.generate import generate_lesson
from app.pipeline.validate import check_lesson


def test_parse_json_handles_fences_and_prose():
    assert parse_json('Sure!\n```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('blah {"a": {"b": 2}} trailing') == {"a": {"b": 2}}


def test_generate_with_repair_and_events():
    events = []
    async def emit(ev, data): events.append((ev, data))
    p = ReplayProvider()
    lesson, m = asyncio.run(generate_lesson(p, "Binary search tree insertion", "Standard", ["hinglish", "english"], emit))
    assert len(lesson.steps) == 6 and check_lesson(lesson) == []
    assert m.plan_first_try and m.steps_first_try == 5 and m.steps_repaired == 1 and m.steps_salvaged == 0
    # the repair call told the model what was wrong
    repair_msgs = [msgs for _, msgs in p.calls if len(msgs) > 1]
    assert any('"t1.99"' in msgs[-1]["content"] for msgs in repair_msgs)
    assert [e for e, _ in events] == ["plan"] + ["step"] * 6
    assert lesson.quiz and len(lesson.quiz) == 3


def test_salvage_drops_only_bad_actions():
    plan = {"title": "T", "steps": [{"id": "s0", "title": "A", "goal": "g"}, {"id": "s1", "title": "B", "goal": "g"}, {"id": "s2", "title": "C", "goal": "g"}], "quiz": []}
    bad = {"id": "s0", "title": "A", "narration": {"en": "hi"}, "actions": [{"type": "array", "id": "a", "values": [1, 2]}, {"type": "highlight", "target": "nope.1"}]}
    good = {"id": "x", "title": "y", "narration": {"en": "ok"}, "actions": [{"type": "highlight", "target": "a.1"}]}
    quiz = {"quiz": [{"q": f"Q{i}", "options": ["a", "b", "c"], "answer": 1, "why": "w"} for i in range(3)]}
    p = ReplayProvider(responses=[json.dumps(plan), json.dumps(bad), json.dumps(bad), json.dumps(bad), json.dumps(good), json.dumps(good), json.dumps(quiz)])
    lesson, m = asyncio.run(generate_lesson(p, "t"))
    assert lesson.quiz and len(lesson.quiz) == 3            # written after the lesson when the plan has none
    assert m.steps_salvaged == 1 and m.actions_dropped == 1
    assert [a.type for a in lesson.steps[0].actions] == ["array"]
    assert check_lesson(lesson) == []



def test_normalize_fixes_reused_ids_and_stray_region():
    from app.pipeline.generate import _normalize
    from app.pipeline.validate import Registry
    reg = Registry(parts={"arr": {"0", "1"}})
    raw = {"actions": [{"type": "side_note", "text": "x", "region": "side"},
                       {"type": "highlight", "target": "arr.0", "style": "circle"},     # before the redraw: the old array
                       {"type": "array", "id": "arr", "values": [2, 1]},
                       {"type": "arrow", "from": "arr.0", "to": "arr.1"}]}
    assert _normalize(raw, reg) == 4          # region, rename, two references
    a = raw["actions"]
    assert "region" not in a[0] and a[1]["target"] == "arr.0" and a[2]["id"] == "arr2"
    assert a[3]["from"] == "arr2.0" and a[3]["to"] == "arr2.1"


def test_narration_must_name_the_inserted_node():
    from app.pipeline.generate import _narration_errors
    from app.dsl.schema import Step
    mk = lambda say: Step.model_validate({"id": "s3", "title": "t", "narration": {"en": say},
                                          "actions": [{"type": "tree_add", "target": "h", "node": "4", "parent": "5", "side": "left"}]})
    assert _narration_errors(mk("Now we insert 3 at the bottom.")) and not _narration_errors(mk("Now we insert 4 at the bottom."))

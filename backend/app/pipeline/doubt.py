"""
Doubts during class (Phase 6, D-012 / D-025).

A student pauses the lecture and types a doubt. The model gets the lesson so far (what was said and what is on the
board) and returns:
  answer    chat reply in English (2-6 sentences)
  point_at  optional reference to something already on the lesson board ("t1.35"), circled while the doubt is open
  sheet     optional mini Board DSL drawn on a temporary doubt sheet (same drawn-not-generated rule)

The reply goes through the same validate -> repair -> salvage loop as lesson steps, so the board never gets a broken
action and never points at something that is not there.
"""
from __future__ import annotations
import copy, json
from dataclasses import dataclass, field
from pydantic import BaseModel, Field, ValidationError
from app import config
from app.dsl.schema import Step, dump
from app.llm import prompts
from app.llm.provider import Provider, parse_json
from app.pipeline.validate import Registry, check_step, _ref_ok, _visible

MAX_SHEET_ACTIONS = 6


class Turn(BaseModel):
    q: str = Field(max_length=500)
    a: str = Field(max_length=2000)


class DoubtReply(BaseModel):
    answer: str = Field(min_length=1, max_length=1500)
    point_at: str | None = None
    sheet: list[dict] = []
    suggest: list[str] = []           # up to 2 short follow-up questions the student might ask next


@dataclass
class DoubtResult:
    answer: str
    point_at: str | None
    sheet: list[dict]
    suggest: list[str]
    repaired: int = 0
    dropped: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"answer": self.answer, "point_at": self.point_at, "sheet": self.sheet, "suggest": self.suggest,
                "metrics": {"repaired": self.repaired, "dropped": self.dropped,
                            "input_tokens": self.input_tokens, "output_tokens": self.output_tokens}}


def board_registry(lesson: dict, upto: int) -> tuple[Registry, list[Step]]:
    """Replay the lesson's steps 0..upto to know exactly what is on the board when the student asks."""
    reg, steps = Registry(figures={a["src"]: set() for s in lesson.get("steps", []) for a in s.get("actions", []) if a.get("type") == "traced_figure"}), []
    for raw in lesson.get("steps", [])[: upto + 1]:
        try:
            st = Step.model_validate(raw)
        except ValidationError:
            continue
        check_step(st, reg, lesson.get("layout", "classic"), generated=False)
        steps.append(st)
    return reg, steps


def _check(reply: DoubtReply, reg: Registry) -> tuple[list[str], Step | None]:
    errs: list[str] = []
    if reply.point_at:
        e = _ref_ok(reg, reply.point_at) or _visible(reg, reply.point_at)
        if e: errs.append(f"point_at: {e}")
    if len(reply.sheet) > MAX_SHEET_ACTIONS:
        errs.append(f"sheet: at most {MAX_SHEET_ACTIONS} actions (got {len(reply.sheet)})")
    sheet = None
    if reply.sheet:
        if any(isinstance(a, dict) and a.get("type") in ("new_page", "traced_figure", "figure_part") for a in reply.sheet):
            errs.append("sheet: new_page, traced_figure and figure_part are not allowed on a doubt sheet")
        try:
            sheet = Step.model_validate({"id": "doubt", "title": "Doubt", "narration": {"en": reply.answer}, "actions": reply.sheet})
            errs += [e.replace("step doubt ", "sheet ") for e in check_step(sheet, Registry(), "classic")]
        except ValidationError as e:
            errs += [f"sheet.{'.'.join(str(x) for x in er['loc'][1:])}: {er['msg']}" for er in e.errors()[:8]]
    return errs, sheet


def _salvage(reply: DoubtReply, reg: Registry) -> tuple[DoubtReply, int]:
    """Keep the answer; drop a bad pointer and every sheet action that does not validate on its own."""
    point = reply.point_at if reply.point_at and not (_ref_ok(reg, reply.point_at) or _visible(reg, reply.point_at)) else None
    kept, dropped, trial = [], 0, Registry()
    for a in reply.sheet[:MAX_SHEET_ACTIONS]:
        if not isinstance(a, dict) or a.get("type") in ("new_page", "traced_figure", "figure_part"):
            dropped += 1; continue
        try:
            one = Step.model_validate({"id": "doubt", "title": "Doubt", "narration": {"en": "x"}, "actions": [a]})
        except ValidationError:
            dropped += 1; continue
        probe = copy.deepcopy(trial)
        if check_step(one, probe, "classic"):
            dropped += 1; continue
        trial = probe; kept.append(a)
    dropped += max(0, len(reply.sheet) - MAX_SHEET_ACTIONS)
    return reply.model_copy(update={"point_at": point, "sheet": kept}), dropped


async def answer_doubt(provider: Provider, lesson: dict, step_index: int, question: str, history: list[Turn],
                      focus: str | None = None) -> DoubtResult:
    step_index = max(0, min(step_index, len(lesson.get("steps", [])) - 1))
    reg, steps = board_registry(lesson, step_index)
    if focus and (_ref_ok(reg, focus) or _visible(reg, focus)): focus = None          # point-and-ask: only something actually on the board
    said = "\n".join(f"{i + 1}. {s.title}: {s.narration.en}" for i, s in enumerate(steps))
    user = prompts.doubt_user(lesson.get("title", ""), lesson.get("subject") or "", said, reg.describe(),
                              steps[-1].title if steps else "", [t.model_dump() for t in history], question, focus)
    messages = [{"role": "user", "content": user}]
    res = DoubtResult("", None, [], [])
    reply: DoubtReply | None = None
    for attempt in range(config.MAX_REPAIRS + 1):
        c = await provider.complete(prompts.DOUBT, messages)
        res.input_tokens += c.input_tokens; res.output_tokens += c.output_tokens
        try:
            reply = DoubtReply.model_validate(parse_json(c.text))
            errs, sheet = _check(reply, reg)
        except json.JSONDecodeError as e:
            errs = [f"not valid JSON: {e}"]
        except ValidationError as e:
            errs = [f"{'.'.join(str(x) for x in er['loc'])}: {er['msg']}" for er in e.errors()[:8]]
        if not errs:
            res.answer, res.point_at, res.suggest = reply.answer, reply.point_at, reply.suggest[:2]
            res.sheet = [dump(a) for a in sheet.actions] if sheet else []
            res.repaired = attempt
            return res
        res.errors = errs
        messages += [{"role": "assistant", "content": c.text}, {"role": "user", "content": prompts.repair_message(errs)}]
    if reply is None:
        raise RuntimeError("could not answer the doubt")
    fixed, dropped = _salvage(reply, reg)
    _, sheet = _check(fixed, reg)
    res.answer, res.point_at, res.suggest = fixed.answer, fixed.point_at, fixed.suggest[:2]
    res.sheet = [dump(a) for a in sheet.actions] if sheet else []
    res.repaired, res.dropped = config.MAX_REPAIRS, dropped
    return res

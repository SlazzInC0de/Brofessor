"""
Topic -> lesson. Two LLM stages with validation and self-repair:

  1. plan   : outline of 5-8 steps + quiz            (validated with Pydantic, repaired if needed)
  2. steps  : each step written as Board DSL, given what is already on the board
              -> schema check (Pydantic) + semantic check (references, ids, template rules)
              -> on errors, the model gets the error list and fixes its JSON (up to MAX_REPAIRS)
              -> if it still fails, invalid actions are dropped (salvage) so a lesson always completes

Each step is emitted as soon as it is valid, so the player can start teaching while later steps are written.
"""
from __future__ import annotations
import copy, hashlib, json, re, time
from dataclasses import dataclass, field, asdict
from typing import Awaitable, Callable, Literal, Optional
from pydantic import BaseModel, Field, ValidationError
from app import config
from app.dsl.schema import Lesson, Step, QuizItem, TeachingProfile, dump, ACTION_FIELDS
from app.llm import prompts
from app.llm.provider import Provider, parse_json, Completion
from app.pipeline.validate import Registry, check_step, check_lesson

Level = Literal["Basics", "Standard", "Quick revision"]


class PlanStep(BaseModel):
    id: str; title: str; goal: str; board: str = ""
    pages: list[int] = []                       # source pages in the uploaded material (Phase 5)


@dataclass
class MaterialCtx:
    """What the generator needs from an uploaded material (built by main.py from the cached analysis)."""
    id: str
    title: str
    digest: str                                  # page-labelled text for the planner
    page_text: Callable[[list[int]], str]        # source text for one step's pages
    figures: list[dict] = field(default_factory=list)   # [{id, page, title, parts, labels, url}]
    focus: str = ""
    diagrams: list[dict] = field(default_factory=list)  # [{page, title, structure}]: rebuilt with templates

    def catalog(self) -> dict[str, set[str]]:
        """src -> part keys; both the short id the model writes ("fig2") and the served URL are valid srcs."""
        out = {}
        for f in self.figures:
            out[f["id"]] = set(f["parts"]); out[f["url"]] = set(f["parts"])
        return out


class Plan(BaseModel):
    title: str
    subject: Optional[str] = None
    teaching_profile: Optional[TeachingProfile] = None
    steps: list[PlanStep] = Field(min_length=3, max_length=10)
    quiz: list[QuizItem] = []
    worked_example: str = ""                    # every intermediate state of the example, computed once in the plan


@dataclass
class CallStat:
    stage: str; attempt: int; ok: bool; input_tokens: int; output_tokens: int; latency_s: float; errors: list[str] = field(default_factory=list)
    queued_s: float = 0.0


@dataclass
class Metrics:
    calls: list[CallStat] = field(default_factory=list)
    plan_first_try: bool = False
    steps_total: int = 0
    steps_first_try: int = 0
    steps_repaired: int = 0
    steps_salvaged: int = 0
    actions_dropped: int = 0
    auto_fixes: int = 0                          # mistakes fixed in code without asking the model again
    final_errors: list[str] = field(default_factory=list)
    seconds_to_first_step: float = 0.0
    seconds_queued_before_first_step: float = 0.0   # rate-limiter waits inside seconds_to_first_step
    seconds_total: float = 0.0

    @property
    def input_tokens(self): return sum(c.input_tokens for c in self.calls)
    @property
    def output_tokens(self): return sum(c.output_tokens for c in self.calls)

    def to_dict(self):
        d = asdict(self); d["input_tokens"] = self.input_tokens; d["output_tokens"] = self.output_tokens
        d["cost_usd"] = round(self.input_tokens / 1e6 * config.PRICE_IN + self.output_tokens / 1e6 * config.PRICE_OUT, 5)
        return d


Emit = Callable[[str, dict], Awaitable[None]]


async def _noop(event: str, data: dict) -> None:
    return None


def lesson_id(topic: str, level: str, languages: list[str], model: str, material: str = "") -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:40] or "lesson"
    h = hashlib.sha1(f"{topic.strip().lower()}|{level}|{','.join(languages)}|{model}|{material}".encode()).hexdigest()[:8]
    return f"{slug}-{h}"


def page_state(steps: list[Step]) -> str:
    """Rough fill level of the current page, so the model knows when to start a new one."""
    diagrams = lines = 0
    for s in steps:
        for a in s.actions:
            if a.type == "new_page": diagrams = lines = 0
            elif a.type in ("tree", "array", "table", "flowchart", "automaton", "turtle"): diagrams += 1 if getattr(a, "region", None) != "side" else 0
            elif a.type == "traced_figure": diagrams += 2       # takes the whole main region
            elif a.type in ("write", "bullet", "side_note", "formula"): lines += 1 + len(getattr(a, "text", "") or "") // 40
            elif a.type == "note_block": lines += 2 + len(a.bullets)
    return f"main region has {diagrams} diagram(s); side region has about {lines} line(s) of ~24 that fit"


async def _call(provider: Provider, system: str, messages: list[dict], m: Metrics, stage: str, attempt: int,
                thinking: str | None = None) -> Completion:
    c = await provider.complete(system, messages, thinking=thinking)
    m.calls.append(CallStat(stage, attempt, False, c.input_tokens, c.output_tokens, round(c.latency_s, 3), queued_s=round(c.queued_s, 3)))
    return c


async def make_plan(provider: Provider, topic: str, level: str, m: Metrics, mat: MaterialCtx | None = None) -> Plan:
    system, content = prompts.PLANNER, f"Topic: {topic}\nLevel: {level}"
    if mat:
        system = prompts.PLANNER + "\n\n" + prompts.MATERIAL_PLAN_RULES + '\nAdd "pages" to every step object.'
        content += "\n\n" + prompts.material_context(mat.title, mat.digest, mat.figures, mat.diagrams)
    messages = [{"role": "user", "content": content}]
    for attempt in range(config.MAX_REPAIRS + 1):
        c = await _call(provider, system, messages, m, "plan", attempt, thinking=config.PLAN_THINKING)
        try:
            plan = Plan.model_validate(parse_json(c.text))
            ids = [s.id for s in plan.steps]
            if len(set(ids)) != len(ids): raise ValueError("step ids must be unique")
            m.calls[-1].ok = True; m.plan_first_try = attempt == 0
            return plan
        except (ValidationError, ValueError, json.JSONDecodeError) as e:
            errs = [str(e)[:600]]
            m.calls[-1].errors = errs
            messages += [{"role": "assistant", "content": c.text}, {"role": "user", "content": prompts.repair_message(errs)}]
    raise RuntimeError("could not produce a valid lesson plan")


REF_KEYS = ("from", "to", "target", "points_to", "figure")
ID_TYPES = {"tree", "array", "table", "flowchart", "automaton", "turtle", "traced_figure", "write", "bullet", "side_note",
            "note_block", "formula"}


def _normalize(raw: dict, reg: Registry) -> int:
    """Fix, in code, the harmless mistakes models repeat, so they cost no repair round (each one is ~10 s):
    - a field the action does not take (e.g. "region" on a side_note): dropped
    - an id that is already on the board (redrawing "arr" for the next state of an array): renamed, and later
      references in the same step follow the new name. Returns how many fixes were made."""
    extra = [k for k in raw if k not in STEP_KEYS]           # e.g. a "region" on the step itself
    for k in extra: del raw[k]
    fixes = len(extra)
    acts = raw.get("actions") if isinstance(raw.get("actions"), list) else []
    taken, renamed = set(reg.parts), {}
    for a in acts:
        if not isinstance(a, dict): continue
        if TYPE_ALIASES.get(a.get("type")):                   # invented names for real actions
            a["type"] = TYPE_ALIASES[a["type"]]; fixes += 1
        fields = ACTION_FIELDS.get(a.get("type"))
        if fields and "region" in a and "region" not in fields:
            del a["region"]; fixes += 1
        for k in REF_KEYS:                                   # follow renames made earlier in this step
            v = a.get(k)
            if isinstance(v, str) and v.split(".")[0] in renamed:
                head, _, part = v.partition("."); a[k] = renamed[head] + ("." + part if part else ""); fixes += 1
        if a.get("type") == "tree_add" and isinstance(a.get("target"), str) and a["target"] in renamed:
            a["target"] = renamed[a["target"]]
        if a.get("type") in ID_TYPES and isinstance(a.get("id"), str):
            old = a["id"]
            if old in taken:
                n = 2
                while f"{old}{n}" in taken: n += 1
                a["id"] = renamed[old] = f"{old}{n}"; fixes += 1
            taken.add(a["id"])
    return fixes


TYPE_ALIASES = {"side": "side_note", "note": "side_note", "sidenote": "side_note", "text": "write", "title": "heading",
                "automaton_add": None, "array_add": None}     # None: no such action; left for the repair loop to explain
STEP_KEYS = {"id", "title", "speaker", "narration", "actions"}


def board_contents(steps: list[Step], budget: int = 1800) -> str:
    """The latest value of every diagram on the board, so later steps reuse the same numbers (the first benchmark's
    judge flagged arrays, tables and hash tables whose values drifted between steps)."""
    state: dict[str, str] = {}
    for st in steps:
        for a in st.actions:
            t = a.type
            if t == "new_page":                               # still the latest values, just no longer visible
                state = {k: v if v.endswith("(earlier page)") else f"{v} (earlier page)" for k, v in state.items()}
            elif t == "erase": state.pop(a.target.split(".")[0], None)
            elif t == "array": state[a.id] = f"array {a.id}{f' ({a.label})' if a.label else ''} = {json.dumps(a.values)}"
            elif t == "table": state[a.id] = f"table {a.id}: {json.dumps([a.headers] + a.rows)}"
            elif t == "tree": state[a.id] = f"tree {a.id}: edges {json.dumps(a.edges)}" if a.edges else f"tree {a.id}: nodes {json.dumps(a.nodes)}"
            elif t == "tree_add" and a.target in state: state[a.target] += f" + {a.node} as {a.side} child of {a.parent}"
            elif t == "automaton": state[a.id] = (f"automaton {a.id}: start {a.start}, accept {a.accept}, "
                                                  + ", ".join(f"{x.from_}-{x.label}->{x.to}" for x in a.transitions))
            elif t == "flowchart": state[a.id] = f"flowchart {a.id}: " + ", ".join(f"{n.id}={n.text!r}" for n in a.nodes)
    out = "\n".join(f"- {v}" for v in state.values())
    return out if len(out) <= budget else out[-budget:].split("\n", 1)[-1]


def _narration_errors(step: Step) -> list[str]:
    """The board and the voice must say the same thing: a node added to a tree is named in the narration."""
    said = " " + re.sub(r"[^\w.-]+", " ", step.narration.en) + " "
    return [f'action {i} (tree_add) adds "{a.node}" but the narration never says "{a.node}": narrate what is inserted'
            for i, a in enumerate(step.actions)
            if a.type == "tree_add" and f" {a.node} " not in said and f" {a.node}." not in said]


async def make_quiz(provider: Provider, title: str, level: str, steps: list[Step], m: Metrics) -> list[QuizItem] | None:
    """Written after the lesson, from what was actually taught (and kept out of the plan so the first step comes sooner)."""
    taught = "\n".join(f"{i + 1}. {s.title}: {s.narration.en}" for i, s in enumerate(steps))
    messages = [{"role": "user", "content": f"Lesson: {title}\nLevel: {level}\nWhat was taught:\n{taught}"}]
    for attempt in range(config.MAX_REPAIRS + 1):
        c = await _call(provider, prompts.QUIZ, messages, m, "quiz", attempt)
        try:
            items = [QuizItem.model_validate(q) for q in parse_json(c.text)["quiz"]]
            bad = [f"question {i + 1}: answer {q.answer} is not an option index" for i, q in enumerate(items) if not 0 <= q.answer < len(q.options)]
            if len(items) < 3: bad.append("write exactly 3 questions")
            if not bad:
                m.calls[-1].ok = True
                return items[:3]
            errs = bad
        except (ValidationError, KeyError, TypeError, json.JSONDecodeError) as e:
            errs = [str(e)[:400]]
        m.calls[-1].errors = errs
        messages += [{"role": "assistant", "content": c.text}, {"role": "user", "content": prompts.repair_message(errs)}]
    return None


def _salvage(raw: dict, spec: PlanStep, reg: Registry, layout: str) -> tuple[Step, int]:
    """Keep only the actions that validate on their own, in order."""
    narration = raw.get("narration") if isinstance(raw.get("narration"), dict) else {"en": spec.goal}
    if not narration.get("en"): narration["en"] = spec.goal
    kept, dropped = [], 0
    trial = copy.deepcopy(reg)
    for a in raw.get("actions", []) if isinstance(raw.get("actions"), list) else []:
        try:
            one = Step.model_validate({"id": spec.id, "title": spec.title, "narration": narration, "actions": [a]})
        except ValidationError:
            dropped += 1; continue
        probe = copy.deepcopy(trial)
        if check_step(one, probe, layout):
            dropped += 1; continue
        trial = probe; kept.append(a)
    if not kept:
        kept = [{"type": "write", "text": spec.goal}]
    return Step.model_validate({"id": spec.id, "title": spec.title, "narration": narration, "actions": kept}), dropped


async def write_step(provider: Provider, plan: Plan, index: int, steps: list[Step], reg: Registry, level: str,
                     hinglish: bool, layout: str, m: Metrics, mat: MaterialCtx | None = None) -> Step:
    spec = plan.steps[index]
    system = prompts.step_writer_system(hinglish)
    previous = [s.narration.en for s in steps]
    user = prompts.step_writer_user(plan.model_dump(), index, reg.describe(), page_state(steps), previous, level, board_contents(steps))
    if mat:
        if mat.figures:
            system += "\n\n" + prompts.FIGURE_DSL
            drawn = {src: fid for fid, src in reg.fig_src.items()}
            user += "\n\nFigures you can redraw:\n" + "\n".join(
                f'- {f["id"]} "{f["title"]}", parts: {", ".join(f["parts"])}' + (f' (already drawn as "{drawn[f["id"]]}")' if f["id"] in drawn else "")
                for f in mat.figures)
        dg = [d for d in mat.diagrams if d["page"] in spec.pages]
        if dg: user += "\n\n" + prompts.DIAGRAM_RULE + "\n" + prompts.diagrams_block(dg)
        src = mat.page_text(spec.pages)
        if src: user += f"\n\nSource material for this step (teach from it; keep its definitions and notation):\n{src}"
    messages = [{"role": "user", "content": user}]
    raw: dict = {}
    for attempt in range(config.MAX_REPAIRS + 1):
        c = await _call(provider, system, messages, m, f"step:{spec.id}", attempt)
        errs: list[str]
        try:
            raw = parse_json(c.text)
            raw["id"], raw["title"] = spec.id, spec.title          # keep the plan's ids/titles
            m.auto_fixes += _normalize(raw, reg)
            step = Step.model_validate(raw)
            probe = copy.deepcopy(reg)
            errs = check_step(step, probe, layout) + _narration_errors(step)
            if hinglish and not (step.narration.hi and step.narration.hi_speech):
                errs.append('narration needs "hi" (Roman Hinglish) and "hi_speech" (Devanagari + English)')
        except json.JSONDecodeError as e:
            errs = [f"not valid JSON: {e}"]
        except ValidationError as e:
            errs = [f"{'.'.join(str(x) for x in er['loc'])}: {er['msg']}" for er in e.errors()[:10]]
        if not errs:
            m.calls[-1].ok = True
            reg.parts, reg.any_part, reg.fig_src = probe.parts, probe.any_part, probe.fig_src
            if attempt == 0: m.steps_first_try += 1
            else: m.steps_repaired += 1
            return step
        m.calls[-1].errors = errs
        messages += [{"role": "assistant", "content": c.text}, {"role": "user", "content": prompts.repair_message(errs)}]
    step, dropped = _salvage(raw if isinstance(raw, dict) else {}, spec, reg, layout)
    check_step(step, reg, layout)            # commit what survived
    m.steps_salvaged += 1; m.actions_dropped += dropped
    return step


def _resolve_srcs(step: Step, mat: MaterialCtx | None) -> Step:
    """The model writes short figure ids ("fig2"); the player needs the URL that serves the traced strokes."""
    if not mat: return step
    urls = {f["id"]: f["url"] for f in mat.figures}
    for a in step.actions:
        if a.type == "traced_figure" and a.src in urls: a.src = urls[a.src]
    return step


async def generate_lesson(provider: Provider, topic: str, level: str = "Standard", languages: list[str] | None = None,
                          emit: Emit = _noop, material: MaterialCtx | None = None) -> tuple[Lesson, Metrics]:
    languages = languages or ["english"]
    hinglish = "hinglish" in languages
    layout = "classic"
    m = Metrics(); t0 = time.perf_counter()
    mat = material
    plan = await make_plan(provider, topic, level, m, mat)
    lid = lesson_id(topic, level, languages, provider.model, f"{mat.id}|{mat.focus}|v2" if mat else "")
    await emit("plan", {"id": lid, "title": plan.title, "subject": plan.subject, "layout": layout, "languages": languages,
                        "credit": f"From your material: {mat.title}" if mat else None,
                        "teaching_profile": plan.teaching_profile.model_dump(exclude_none=True) if plan.teaching_profile else None,
                        "steps": [{"id": s.id, "title": s.title} for s in plan.steps]})
    reg, steps = Registry(figures=mat.catalog() if mat else {}), []
    for i in range(len(plan.steps)):
        step = _resolve_srcs(await write_step(provider, plan, i, steps, reg, level, hinglish, layout, m, mat), mat)
        steps.append(step)
        if i == 0:
            m.seconds_to_first_step = round(time.perf_counter() - t0, 2)
            m.seconds_queued_before_first_step = round(sum(c.queued_s for c in m.calls), 2)
        await emit("step", {"index": i, "step": dump(step)})
    m.steps_total = len(steps)
    quiz = [q for q in plan.quiz if 0 <= q.answer < len(q.options)][:3] or await make_quiz(provider, plan.title, level, steps, m)
    lesson = Lesson(id=lid, title=plan.title, subject=plan.subject, layout=layout, languages=languages,
                    credit=f"From your material: {mat.title}" if mat else None,
                    teaching_profile=plan.teaching_profile, steps=steps, quiz=quiz)
    m.final_errors = check_lesson(lesson, figures=mat.catalog() if mat else None)
    m.seconds_total = round(time.perf_counter() - t0, 2)
    return lesson, m

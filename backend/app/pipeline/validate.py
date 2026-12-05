"""
Semantic checks the schema cannot express. These are the mistakes LLMs actually make:
references to things that were never drawn, duplicate ids, a tree_add whose parent is missing,
automaton transitions to unknown states, quiz answers out of range...
Returns human-readable errors that are fed back to the model in the repair loop.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from app.dsl.schema import GENERATABLE, Lesson, Step

REGIONS = {"classic": {"title", "main", "side"}, "figure-center": {"left", "main", "right"}}


@dataclass
class Registry:
    """What exists on the board so far: element id -> its addressable parts."""
    parts: dict[str, set[str]] = field(default_factory=dict)
    any_part: set[str] = field(default_factory=set)      # elements whose parts can't be enumerated statically (turtle vertices)
    figures: dict[str, set[str]] = field(default_factory=dict)   # traced figures the lesson may draw: src -> part keys (Phase 5)
    fig_src: dict[str, str] = field(default_factory=dict)        # drawn figure id -> its src
    main_used: int = 0                                           # diagrams in main on the current page (2 = a traced figure)
    page: int = 0                                                # current board page
    on_page: dict[str, int] = field(default_factory=dict)        # element id -> page it was drawn on
    edges: set[tuple[str, str, str]] = field(default_factory=set)  # (diagram id, from, to) drawn by flowcharts / automata

    def describe(self) -> str:
        if not self.parts:
            return "(nothing drawn yet)"
        out = []
        for k, v in self.parts.items():
            if k in self.any_part:
                out.append(f"{k} (parts: v0, v1, ... vertices)")
            elif v:
                shown = sorted(v, key=lambda s: (len(s), s))[:24]
                out.append(f"{k} (parts: {', '.join(shown)}{' ...' if len(v) > 24 else ''})")
            else:
                out.append(k)
            if self.on_page.get(k, self.page) < self.page:
                out[-1] += " [earlier page: not visible, do not refer to it]"
        return "; ".join(out)


def _ref_ok(reg: Registry, ref) -> str | None:
    if isinstance(ref, (list, tuple)):
        return None
    eid, _, part = ref.partition(".")
    if eid not in reg.parts:
        return f'reference "{ref}": no element with id "{eid}" has been drawn yet'
    if part and eid not in reg.any_part and part not in reg.parts[eid]:
        known = ", ".join(sorted(reg.parts[eid])[:12]) or "none"
        return f'reference "{ref}": "{eid}" has no part "{part}" (known parts: {known})'
    if part and eid in reg.any_part and not re.fullmatch(r"v\d+", part):
        return f'reference "{ref}": turtle parts are v0, v1, ...'
    return None


def _visible(reg: Registry, ref) -> str | None:
    """Generated lessons may only point at what the student can see: the board shows one page at a time."""
    if isinstance(ref, (list, tuple)): return None
    eid = ref.split(".")[0]
    if reg.on_page.get(eid, reg.page) < reg.page:
        return (f'reference "{ref}": "{eid}" is on an earlier page, which the student cannot see now. '
                f'Draw it again on this page (with a new id) and refer to the new one')
    return None


def check_step(step: Step, reg: Registry, layout: str, generated: bool = True) -> list[str]:
    """Validate one step against the registry and update the registry with what it draws."""
    errs: list[str] = []
    allowed_regions = REGIONS.get(layout, set())
    for i, a in enumerate(step.actions):
        where = f"step {step.id} action {i} ({a.type})"
        if generated and a.type not in GENERATABLE and not (a.type in ("traced_figure", "figure_part") and reg.figures):
            errs.append(f"{where}: type not allowed for generated lessons"); continue
        region = getattr(a, "region", None)
        if region and region not in allowed_regions and not (region == "title" and layout == "figure-center"):
            errs.append(f"{where}: region \"{region}\" does not exist in layout \"{layout}\" (use {sorted(allowed_regions)})")
        if a.type in ("tree", "array", "table", "flowchart", "automaton", "turtle") and region != "side":
            if generated and reg.main_used >= 2:
                errs.append(f'{where}: a traced figure fills main on this page; put {{"type":"new_page"}} first or use region "side"')
            reg.main_used += 1
        new_id = getattr(a, "id", None)
        if new_id is not None and a.type not in ("tree_add",):
            if "." in new_id:
                errs.append(f'{where}: id "{new_id}" must not contain "."')
            if new_id in reg.parts:
                errs.append(f'{where}: id "{new_id}" is already used')
        t = a.type
        if generated:                                            # only what is on the visible page
            for r in [getattr(a, "from_", None), getattr(a, "to", None), getattr(a, "points_to", None),
                      a.target if t in ("label", "highlight", "erase", "tree_add") else None,
                      a.figure if t == "figure_part" else None]:
                if r is not None and (e := _visible(reg, r)): errs.append(f"{where}: {e}")
        if t in ("arrow",):
            for r in (a.from_, a.to):
                if (e := _ref_ok(reg, r)): errs.append(f"{where}: {e}")
            fa, ta = (a.from_.partition(".") if isinstance(a.from_, str) else ("", "", "")), (a.to.partition(".") if isinstance(a.to, str) else ("", "", ""))
            if generated and fa[0] == ta[0] and (fa[0], fa[2], ta[2]) in reg.edges:
                errs.append(f'{where}: "{fa[0]}" already draws an edge {fa[2]} -> {ta[2]}; label or highlight that edge instead of drawing a second arrow over it')
        elif t in ("label", "highlight"):
            if (e := _ref_ok(reg, a.target)): errs.append(f"{where}: {e}")
        elif t == "note_block":
            if a.points_to is not None and (e := _ref_ok(reg, a.points_to)): errs.append(f"{where}: {e}")
            if a.id: reg.parts[a.id] = {"title"}
        elif t == "erase":
            if a.target not in reg.parts: errs.append(f'{where}: cannot erase "{a.target}", it does not exist')
            else: reg.parts.pop(a.target); reg.any_part.discard(a.target); reg.fig_src.pop(a.target, None); reg.on_page.pop(a.target, None)
        elif t in ("write", "bullet", "side_note", "formula"):
            if a.id: reg.parts[a.id] = set()
        elif t == "tree":
            nodes = set(a.nodes)
            if len(nodes) != len(a.nodes): errs.append(f"{where}: duplicate node labels in tree")
            for p, c in a.edges:
                if p not in nodes or c not in nodes: errs.append(f'{where}: edge ["{p}", "{c}"] uses a node not in "nodes"')
            children = {}
            for p, c in a.edges: children.setdefault(p, []).append(c)
            if any(len(v) > 6 for v in children.values()): errs.append(f"{where}: a node has more than 6 children; split the tree")
            reg.parts[a.id] = nodes
        elif t == "tree_add":
            if a.target not in reg.parts: errs.append(f'{where}: tree "{a.target}" does not exist')
            else:
                if a.parent not in reg.parts[a.target]: errs.append(f'{where}: parent "{a.parent}" is not in tree "{a.target}"')
                if a.node in reg.parts[a.target]: errs.append(f'{where}: node "{a.node}" already exists in tree "{a.target}"')
                reg.parts[a.target].add(a.node)
        elif t == "array":
            if len(a.values) > 14: errs.append(f"{where}: arrays longer than 14 cells do not fit; use fewer values")
            reg.parts[a.id] = {str(k) for k in range(len(a.values))}
        elif t == "table":
            if any(len(r) != len(a.headers) for r in a.rows): errs.append(f"{where}: every row must have {len(a.headers)} cells")
            if len(a.rows) > 10: errs.append(f"{where}: more than 10 rows do not fit")
            p = {f"h{c}" for c in range(len(a.headers))}
            for r in range(len(a.rows)):
                p.add(f"r{r}"); p |= {f"r{r}c{c}" for c in range(len(a.headers))}
            reg.parts[a.id] = p
        elif t == "flowchart":
            ids = [n.id for n in a.nodes]
            if len(set(ids)) != len(ids): errs.append(f"{where}: duplicate node ids")
            for e in a.edges:
                if e.from_ not in ids or e.to not in ids: errs.append(f'{where}: edge {e.from_} -> {e.to} uses an unknown node id')
            if len(ids) > 12: errs.append(f"{where}: more than 12 nodes do not fit; simplify")
            reg.parts[a.id] = set(ids)
            reg.edges |= {(a.id, e.from_, e.to) for e in a.edges}
        elif t == "automaton":
            st = set(a.states)
            if a.start not in st: errs.append(f'{where}: start state "{a.start}" is not in states')
            for s in a.accept:
                if s not in st: errs.append(f'{where}: accept state "{s}" is not in states')
            for tr in a.transitions:
                if tr.from_ not in st or tr.to not in st: errs.append(f"{where}: transition {tr.from_} -> {tr.to} uses an unknown state")
            if len(st) > 8: errs.append(f"{where}: more than 8 states do not fit")
            reg.parts[a.id] = st | {f"{tr.from_}>{tr.to}" for tr in a.transitions}
            reg.edges |= {(a.id, tr.from_, tr.to) for tr in a.transitions}
        elif t == "turtle":
            if not re.search(r"\b(fd|forward|bk|back)\b", a.program, re.I): errs.append(f"{where}: turtle program never moves (use fd/forward)")
            reg.parts[a.id] = set(); reg.any_part.add(a.id)
        elif t == "traced_figure":
            if generated and reg.main_used:
                errs.append(f'{where}: main already has a diagram on this page; put {{"type":"new_page"}} before traced_figure')
            reg.main_used = 2
            if generated and a.src not in reg.figures:
                errs.append(f'{where}: no traced figure "{a.src}" (available: {", ".join(k for k in reg.figures if "/" not in k)})')
            elif generated and a.src in reg.fig_src.values():
                errs.append(f'{where}: figure "{a.src}" is already on the board; refer to its parts instead')
            reg.parts[a.id] = set(); reg.fig_src[a.id] = a.src
        elif t == "figure_part":
            if a.figure not in reg.parts or a.figure not in reg.fig_src: errs.append(f'{where}: figure "{a.figure}" has not been drawn (use traced_figure first)')
            else:
                known = reg.figures.get(reg.fig_src[a.figure])
                if generated and known is not None and a.part not in known:
                    errs.append(f'{where}: figure "{a.figure}" has no part "{a.part}" (parts: {", ".join(sorted(known))})')
                elif a.part in reg.parts[a.figure]:
                    errs.append(f'{where}: part "{a.part}" is already drawn; highlight or label "{a.figure}.{a.part}" instead')
                else: reg.parts[a.figure].add(a.part)
        elif t == "new_page":
            reg.main_used = 0
            reg.page += 1        # earlier pages are hidden: generated steps must not refer to them (see _visible)
        for k in reg.parts:      # remember where each element lives
            reg.on_page.setdefault(k, reg.page)
    if not step.narration.en.strip():
        errs.append(f"step {step.id}: narration.en is empty")
    if len(step.actions) > 9:
        errs.append(f"step {step.id}: {len(step.actions)} actions; keep it to 9 or fewer (split into two steps)")
    return errs


def check_lesson(lesson: Lesson, generated: bool = True, figures: dict[str, set[str]] | None = None) -> list[str]:
    errs: list[str] = []
    reg = Registry(figures=dict(figures or {}))
    seen = set()
    for s in lesson.steps:
        if s.id in seen: errs.append(f'duplicate step id "{s.id}"')
        seen.add(s.id)
        errs += check_step(s, reg, lesson.layout, generated)
        if "hinglish" in lesson.languages and not s.narration.hi:
            errs.append(f"step {s.id}: lesson offers Hinglish but narration.hi is missing")
    for i, q in enumerate(lesson.quiz or []):
        if not 0 <= q.answer < len(q.options): errs.append(f"quiz {i}: answer index {q.answer} is out of range")
    return errs

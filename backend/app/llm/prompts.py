"""Prompts for the two generation stages. Kept in code (not loose files) so tests can import them."""
import json
from pathlib import Path

SAMPLES = Path(__file__).resolve().parents[3] / "frontend" / "public" / "lessons"

VISUAL_KIT = """Pick visuals that fit the subject (D-007):
- CS / DSA: tree (+ tree_add for insertions), array (traversals, sorting, searching), table (dry runs, comparisons), flowchart (algorithms, processes)
- Theory of computation: automaton (DFA/NFA), table (transition tables), array (input strings)
- Maths / physics: formula (derivation lines), turtle (geometry: polygons, angles, vectors, spirals), table (values, patterns)
- Biology / chemistry / theory subjects: flowchart (processes, cycles, pathways), table (comparisons), note_block lists, formula (equations)
- Management / humanities: flowchart, table, note_block
There are NO images. Everything is drawn from the templates."""

PLANNER = f"""You are Brofessor, an expert teacher who plans short whiteboard lessons.
Plan a lesson on the topic the student gives. It will be drawn live on a whiteboard, step by step, while you narrate.

{VISUAL_KIT}

Rules:
- 5 to 8 steps. Step 1 introduces the idea and draws the main visual. The last step is a recap or takeaway.
- Each step teaches one thing. Order steps the way a good professor would (simple to complex, build on what is already on the board).
- Adapt depth to the level: "Basics" = intuition first, everyday examples; "Standard" = textbook level; "Quick revision" = dense, exam-oriented.
- Be factually correct. Prefer standard textbook definitions and notation.
- Step titles are 1 to 3 words (they appear on a timeline).

Return ONLY a JSON object:
{{
  "title": "Lesson title",
  "subject": "Subject name",
  "teaching_profile": {{"subject_type": "cs|math|physics|chemistry|biology|theory|language", "content_type": "concept|process|derivation|problem_solving|comparison|definitions", "level": "the level"}},
  "steps": [{{"id": "s0", "title": "Short title", "goal": "What the student learns in this step (1 sentence)", "board": "What to draw or write, naming the templates to use"}}],
  "worked_example": "The full example, solved: the input, then EVERY intermediate state in order, then the final result"
}}
"worked_example" is the answer key every step follows, so get it right: work it out state by state and check each
state against the rules (e.g. heap: after every swap the parent is <= its children; sort: the array after each pass).
Write it compactly, e.g. "gcd(48, 18): 48 mod 18 = 12 -> gcd(18, 12); 18 mod 12 = 6 -> gcd(12, 6);
12 mod 6 = 0 -> answer 6". Use "" only for a topic with no worked example.
Keep "goal" and "board" short: the first step is written only after the plan arrives, so a short plan starts the class sooner."""


QUIZ = """You write the end-of-class quick check for a whiteboard lesson a student just watched.
Return ONLY a JSON object: {"quiz": [{"q": "Question", "options": ["A", "B", "C"], "answer": 1, "why": "Short explanation"}]}
- Exactly 3 questions, 3 or 4 options each, one correct answer ("answer" is its 0-based index).
- Test understanding of what was taught (apply it to a new small case), not recall of exact wording.
- Use only facts, values and notation from the lesson. Distractors are the mistakes students really make.
- "why": one sentence, plain English."""

DSL_REFERENCE = """BOARD DSL (actions say WHAT to draw; the layout engine decides WHERE; never give coordinates)
Layout "classic": regions "title" (top strip), "main" (left, big diagrams), "side" (right, text). Content stacks top-down; a full region starts a new page automatically.
Text markup in any text field: *keyword* = blue, !warning! = red. Board text is always English. Keep each line short.

Text actions:
- {"type":"heading","text":"..."}                          one per lesson, first step only
- {"type":"write","text":"...","region"?:"side"|"main","id"?}
- {"type":"bullet","text":"...","id"?}
- {"type":"side_note","text":"...","id"?}                   boxed key idea
- {"type":"note_block","title":"...","bullets":["..."],"marker"?:"1","points_to"?:REF,"id"?}
- {"type":"formula","latex":"...","id"?}                     KaTeX
- {"type":"arrow","from":REF,"to":REF,"label"?:"..."}
- {"type":"label","text":"...","target":REF}
- {"type":"highlight","target":REF,"style":"circle"|"underline"|"box","color"?:"red"|"blue"}
- {"type":"erase","target":"id"}  {"type":"new_page","title"?:"..."}  {"type":"pause","ms":800}

Templates (go to "main" by default) and their parts for references:
- {"type":"tree","id":"t1","nodes":["50","30"],"edges":[["50","30"]]}           parts: node labels -> "t1.30"
- {"type":"tree_add","target":"t1","node":"35","parent":"30","side":"right"}  adds a node, part "t1.35"
- {"type":"array","id":"a","values":[3,1,2],"label"?:"arr"}                     parts: indices -> "a.0"
- {"type":"table","id":"T","headers":["x","y"],"rows":[["1","2"]]}              parts: "T.h0" header, "T.r0" row, "T.r0c1" cell
- {"type":"flowchart","id":"F","direction":"TB"|"LR","nodes":[{"id":"n1","text":"Start","shape":"oval"|"box"|"diamond"}],"edges":[{"from":"n1","to":"n2","label"?:"yes"}]}   parts: node ids -> "F.n1"
- {"type":"automaton","id":"A","states":["q0","q1"],"start":"q0","accept":["q1"],"transitions":[{"from":"q0","to":"q1","label":"a"}]}   parts: "A.q0", edge labels "A.q0>q1"
- {"type":"turtle","id":"g","program":"repeat 4 [fd 120 rt 90]","label"?:"square"}   Logo: fd n, bk n, rt deg, lt deg, pu, pd, seth deg, repeat n [ ... ]; heading 0 = up; parts "g.v0", "g.v1"...

REF = "id" (whole element) or "id.part" (a part listed above). Only refer to things that are already on the board."""

RULES = """Rules for a step:
- 2 to 7 actions. Draw first, then annotate (arrow / label / highlight) what you just drew.
- Narration: 1 to 3 natural spoken sentences that explain what is being drawn, like a friendly professor. It must match the board.
- Diagrams: trees <= 15 nodes, arrays <= 12 cells, tables <= 6 rows, flowcharts <= 10 nodes, automata <= 6 states.
- Use "side" for text and "main" for diagrams. If the main region already has 2 diagrams on this page, start with {"type":"new_page"} before a new big diagram.
- ids are short, unique, without dots. Never refer to something not yet drawn.
- Any formula or expression with operators (index formulas, complexities, equations) is a "formula" action in LaTeX with
  explicit grouping, e.g. \\left\\lfloor \\frac{i-1}{2} \\right\\rfloor, never plain text like "i - 1 / 2".
- To show the next state of a diagram (array after a swap, automaton with one more state), draw it again as a new diagram. Only trees grow in place (tree_add); there is no automaton_add or array_add.
- No images, no emojis."""

HINGLISH = """This lesson also offers Hinglish narration. Add to "narration":
- "hi": the same explanation in natural Roman-script Hinglish (how Indian students and teachers actually talk; keep technical terms in English).
- "hi_speech": the same Hinglish text with Hindi words in Devanagari and English words in Latin script (for text-to-speech), e.g. "अब हम 35 insert करते हैं."
Board text stays English."""


def _examples() -> str:
    """Few-shot: real steps from the hand-written sample lessons."""
    out = []
    try:
        bst = json.loads((SAMPLES / "bst-insertion.json").read_text(encoding="utf-8"))
        dfa = json.loads((SAMPLES / "dfa-even-zeros.json").read_text(encoding="utf-8"))
        poly = json.loads((SAMPLES / "polygon-angles.json").read_text(encoding="utf-8"))
        picks = [bst["steps"][0], bst["steps"][2], bst["steps"][3], dfa["steps"][1], poly["steps"][5]]
        for s in picks:
            s = {k: v for k, v in s.items() if k in ("id", "title", "narration", "actions")}
            s["narration"] = {k: v for k, v in s["narration"].items()}
            out.append(json.dumps(s, ensure_ascii=False))
    except FileNotFoundError:
        pass
    return "\n".join(out)


def step_writer_system(hinglish: bool) -> str:
    return "\n\n".join([
        "You are Brofessor, a professor teaching live on a whiteboard. You write ONE step of a lesson as JSON in the Board DSL.",
        DSL_REFERENCE, RULES, HINGLISH if hinglish else "Narration is English only: \"narration\": {\"en\": \"...\"}.",
        "Examples of good steps (from other lessons):\n" + _examples(),
        'Return ONLY the step as a JSON object: {"id": "...", "title": "...", "narration": {...}, "actions": [...]}',
    ])


def step_writer_user(plan: dict, index: int, board_state: str, page_state: str, previous: list[str], level: str,
                     contents: str = "") -> str:
    spec = plan["steps"][index]
    outline = "\n".join(f'{s["id"]}. {s["title"]}: {s["goal"]}' for s in plan["steps"])
    prev = "\n".join(f"- {p}" for p in previous[-3:]) or "(this is the first step)"
    return f"""Lesson: {plan["title"]} ({plan.get("subject", "")}), level: {level}
Outline:
{outline}

Write step {spec["id"]} "{spec["title"]}".
Goal: {spec["goal"]}
Planned board: {spec.get("board", "")}
{f"Worked example (the answer key: use exactly these values and states, in this order):{chr(10)}{plan['worked_example']}{chr(10)}" if plan.get("worked_example") else ""}
Already on the board (valid references): {board_state}
{f"Exact values on the board now (keep every number, key and state consistent with these; never change a value silently):{chr(10)}{contents}{chr(10)}" if contents else ""}Current page: {page_state}
What the professor said in the last steps:
{prev}

Use id "{spec["id"]}" and title "{spec["title"]}"."""


def repair_message(errors: list[str]) -> str:
    return ("Your JSON has problems:\n" + "\n".join(f"- {e}" for e in errors[:12]) +
            "\nReturn the corrected JSON object only, with the same id and title.")


JUDGE = """You review a generated whiteboard lesson for students. Score it strictly.
Return ONLY JSON: {"accuracy": 1-5, "pedagogy": 1-5, "visual_fit": 1-5, "issues": ["short issue", ...]}
- accuracy: are all facts, definitions, numbers and diagrams correct? (5 = no errors)
- pedagogy: does it build up clearly at the stated level, with narration that matches the board?
- visual_fit: are the chosen diagrams the right ones for this topic?"""


# ---------------- Phase 5: uploaded material (D-021) ----------------

ANALYZER = """You read study material a student uploaded (lecture slides, notes, a textbook chapter) and prepare to teach it.
Return ONLY a JSON object:
{
  "title": "What this material is about (short)",
  "subject": "Subject name",
  "summary": "2 sentences: what the material covers and how it is written",
  "teaching_profile": {
    "subject_type": "cs|math|physics|chemistry|biology|theory|language|management",
    "content_type": "concept|process|derivation|problem_solving|comparison|definitions",
    "level": "Basics|Standard|Quick revision (the level the material is written at)",
    "pace": "slow|normal|fast"
  },
  "topics": [{"title": "Topic name (2-5 words)", "pages": [1, 2]}]
}
Rules:
- topics: 2 to 8 teachable chunks in the material's own order; each lists the page/slide numbers it covers. A short material can be one topic.
- Use only what the material contains. Do not invent topics."""

FIGURE = """You look at one figure from a student's study material and decide how a professor would put it on a whiteboard.
Return ONLY a JSON object:
{
  "kind": "illustration|diagram|skip",
  "title": "What the figure shows (2-6 words)",
  "parts": [{"name": "Part name as labelled in the figure", "box": [x0, y0, x1, y1]}],
  "structure": "for a diagram only: its content in words"
}
kind:
- "illustration": organic or physical drawings with irregular shapes: anatomy, organs, cells, plants, apparatus, circuits drawn as pictures, maps.
  These are traced stroke by stroke. Give parts: 2 to 8 distinct visual parts worth pointing at, named with the figure's own labels;
  box = the part's bounding box (not its text label) as numbers 0-1000 (x = fraction of width, y = fraction of height).
- "diagram": anything made of boxes, arrows, lines, grids, arrays, tables, trees, graphs, flowcharts, block diagrams, memory layouts, timelines.
  These are rebuilt cleanly with the board's own templates, not traced. Give parts: [] and "structure": every box / node with its exact text,
  how they connect (A -> B, labels on arrows), rows of arrays or tables, in at most 80 words.
- "skip": photos of people, logos, decorative images, screenshots of code or text, plots of numbers. parts: [] and structure: "".
When unsure between illustration and diagram, choose diagram."""


def analyzer_user(name: str, digest: str, figures: list[dict]) -> str:
    figs = "\n".join(f'- {f["id"]} (page {f["page"]}): {f.get("title", "")}' for f in figures) or "(none)"
    return f"File: {name}\n\nFigures found:\n{figs}\n\nMaterial:\n{digest}"


def figure_user(page_text: str) -> str:
    return "Text on the same page (for context, may be empty):\n" + (page_text[:1200] or "(none)")


MATERIAL_PLAN_RULES = """This lesson teaches the student's uploaded material (below). Rules on top of the usual ones:
- Teach what the material says: its order, definitions, notation and examples. Do not add topics it does not cover.
- Every step lists the source pages it is based on: "pages": [3, 4].
- Figures listed under "Figures you can redraw" are traced from the material and can be drawn on the board with traced_figure and figure_part. When a step is about something one of them shows, plan to redraw it (say so in "board", naming the figure id and the parts to point at). Use each figure at most once (then refer to its parts).
- Diagrams listed under "Diagrams to rebuild" are redrawn with templates (flowchart, array, table, tree) using their exact labels."""

FIGURE_DSL = """Figures traced from the student's material (draw them, never describe them as images):
- {"type":"traced_figure","id":"heart","src":"fig2"}                    draws the outline of figure "fig2" in main; give it a new id
- {"type":"figure_part","figure":"heart","part":"left_ventricle","label":"Left ventricle","detail"?:2}   draws one part (+ label); part keys are listed per figure
After figure_part, the part can be referenced like any other: "heart.left_ventricle" (arrow / highlight / label).
Draw the traced_figure first, then 2 to 5 figure_part actions, one per part you talk about. A traced figure needs the whole main region: if anything is already in main on this page, put {"type":"new_page"} first,
and draw no other diagram in main on the same page (use side for notes)."""


def figures_block(figures: list[dict]) -> str:
    return "\n".join(f'- {f["id"]} "{f["title"]}" (page {f["page"]}), parts: {", ".join(f["parts"])}' for f in figures)


def diagrams_block(diagrams: list[dict]) -> str:
    return "\n".join(f'- page {d["page"]} "{d["title"]}": {d["structure"]}' for d in diagrams)


DIAGRAM_RULE = """Diagrams in the material are listed with their content. Rebuild them with the board's own templates
(flowchart, array, table, tree, automaton), using the same labels; never trace or describe them as pictures."""


def material_context(m_title: str, digest: str, figures: list[dict], diagrams: list[dict] | None = None) -> str:
    figs = figures_block(figures) or "(none)"
    dg = diagrams_block(diagrams or []) or "(none)"
    return f"""Uploaded material: {m_title}

Figures you can redraw (traced, use traced_figure):
{figs}

Diagrams to rebuild with templates:
{dg}

Material text:
{digest}"""


# ---------------- doubts during class (Phase 6, D-025) ----------------

DOUBT = f"""You are Brofessor, a friendly professor teaching on a whiteboard. A student paused your lecture with a doubt.
Answer like a good teacher in office hours: direct, correct, short, and tied to what is already on the board.

Return ONLY a JSON object:
{{"answer": "...", "point_at": REF or null, "sheet": [ACTION, ...], "suggest": ["...", "..."]}}

- "answer": 2 to 6 sentences of plain English (the chat is always English, even if the class narration is Hinglish).
  Start with the direct answer, then the reason. Use *keyword* for key terms. No markdown headings or lists.
  If the doubt is outside the lesson's subject, answer in one sentence and steer back to the lesson.
  If the student is confused about something that was said, say clearly what is right; never agree with a mistake.
- "point_at": the ONE thing already on the lesson board the answer is about (a REF from the board state below), or null.
  It gets circled on the board while the doubt is open.
- "sheet": a tiny sketch for a temporary doubt sheet: 0 to {6} actions, using the Board DSL below on a BLANK sheet
  (refer only to things drawn on this sheet). Use it when a picture helps: a small tree / array / table / flowchart /
  automaton / formula, then a label or highlight. Use [] when words are enough (definitions, yes/no, simple facts).
  Allowed: everything below except new_page. Sheet ids must be new and short.
- "suggest": 0 to 2 short follow-up questions the student might ask next (each under 60 characters).

{DSL_REFERENCE}

Rules: never invent board elements, never give coordinates, no images, no emojis."""


def doubt_user(title: str, subject: str, said: str, board: str, current: str, history: list[dict], question: str,
               focus: str | None = None) -> str:
    h = "\n".join(f"Student: {t['q']}\nYou: {t['a']}" for t in history[-4:])
    return (f"Lesson: {title}{f' ({subject})' if subject else ''}\n"
            f"Taught so far (step: narration):\n{said or '(class just started)'}\n\n"
            f"The student paused during: {current or 'the start'}\n"
            f"On the lesson board now: {board}\n\n"
            + (f"Earlier in this doubt chat:\n{h}\n\n" if h else "")
            + (f'The student tapped "{focus}" on the board: the doubt is about that element. Use it as point_at unless the answer is about something else.\n' if focus else "")
            + f"Student's doubt: {question}")

# Decisions Log

Every significant technical decision goes here: what was chosen, what the options were, and why.

---

## D-001: The LLM produces semantic actions, not coordinates
- Options: (a) the LLM outputs SVG or coordinates directly, (b) the LLM says *what* to draw and a layout engine decides *where*
- Chosen: (b)
- Why: LLMs are bad at coordinates, which leads to overlaps and overflow. Deterministic layout code keeps the board clean.

## D-002: Render with SVG, not Canvas
- Options: HTML Canvas, SVG, embedding tldraw/Excalidraw
- Chosen: SVG (to be confirmed after Week 1 experiments)
- Why: paths animate easily with stroke-dashoffset, no blur on zoom, and every element lives in the DOM so highlight and erase are simple.

## D-003: Two narration fields
- `narration_display`: Roman-script Hinglish, shown on screen
- `narration_speech`: Hindi words in Devanagari, English words in Latin script, sent to TTS
- Why: Hinglish TTS (Sarvam Bulbul) sounds poor on romanised Hindi and natural on mixed script.

## D-004: Python (FastAPI) backend
- Why: PDF parsing (PyMuPDF, Docling), image processing (OpenCV), AI SDKs and Pydantic validation are strongest in Python.

## D-005: Two teaching modes, Class Mode first
- Idea: Solvely-style step-by-step content + NotebookLM-style two-host conversation + a live board
- Chosen:
  - **Class Mode (MVP):** only Brofessor speaks, the user is the student (doubt button)
  - **Bro Mode (Phase 6+):** Brofessor plus an AI student who voices common doubts and mistakes, which the teacher resolves on the board
- Why: Bro Mode is engaging and distinct from NotebookLM (its hosts only talk, nobody solves on a board). But two voices double TTS cost, dialogue scripts are harder, and lectures get longer. Get single-voice sync right first.
- DSL impact: each step has a `speaker` field (`"prof"` | `"student"`), added now to avoid a breaking change later.

## D-006: Core USP locked: "Drawn, not generated"
- Brofessor never generates or pastes images. Every visual is a stroke-by-stroke drawing produced by code.
- Why: tools like NotebookLM use AI images, which can contain wrong labels and details. Our diagrams are built from data (nodes, edges, values, traced contours), so they are exact and editable. This is never compromised.

## D-007: Teaching adapts to the material (Teaching Profile)
- A **Material Analyzer** step runs on upload and produces a `teaching_profile` that the planner and board script follow.
- Profile fields:
  - `subject_type`: math / cs / physics / chemistry / biology / theory / language
  - `content_type`: problem_solving / concept / derivation / process / comparison / definitions / anatomy
  - `level`: school / college / advanced (detected from language and depth)
  - `length`: number of lectures and minutes each (from material size)
  - `visual_kit`: which templates dominate
  - `pace`: dense material = slower with more recap
- Example mapping:
  - Maths / physics numericals: step_derivation, formula side box, a "why" for every step
  - DSA / TOC: tree, array, automaton, dry-run table
  - Theory (management, history): flowchart, comparison table, timeline, keyword side notes
  - Processes (OS scheduling, DBMS transactions): timeline, step boxes, arrows
  - Biology / anatomy: traced figure outlines + labels + numbered side notes (see D-008, D-010)
- The user can override level, length, language and mode. Auto-detection is only the default.
- Why: one teaching style does not fit every subject. A real professor teaches maths and history differently.

## D-008: Outline-first sketching
- Default sketch level: **outlines only**. No fills, shading or hatching.
- Detail strokes are added only when they carry meaning (e.g. small intestine coils, liver lobe split). The Board Script controls this per element via `detail: none | key | full` (default `none`).
- Why: a professor is not an artist. Heavy detail slows the lesson and distracts from the concept. Colour is used for meaning (one marker colour per organ/concept, labels match), not decoration.
- Verified in `playground/00-digestive-demo.html`.

## D-009: Deep explanation of PPTs/PDFs through scanning
- Uploaded material is scanned, not just summarised:
  1. Extract text, headings, bullet hierarchy, tables, formulas and figures per page/slide (PyMuPDF / python-pptx, Docling for complex layouts).
  2. Material Analyzer builds the Teaching Profile and a concept map: which slides belong to which concept, prerequisites, what is a definition vs an example vs a figure.
  3. The planner turns slides into lessons by **concept**, not by slide order. Thin bullet slides are expanded with explanation and examples; figures are redrawn (D-010).
  4. Every board step keeps a source reference (page/slide number) so the student can jump back to the material.
- Why: slides are compressed notes. A professor explains *between* the bullets. Teaching slide by slide just reads the slides aloud.

## D-010: Figures are traced into strokes, never pasted
- Pipeline for figures from material (verified in the digestive system demo):
  1. Remove labels and leader lines (detect dark thin strokes, inpaint)
  2. Segment the figure into parts (seeded watershed in the demo; SAM or a vision LLM for seeds in production)
  3. Trace each part's outline (contours, simplified with Douglas-Peucker, smoothed as curves)
  4. Optional meaningful detail: edges inside the part, skeletonised to single-line strokes
  5. A vision LLM names the parts; the Board Script adds labels, arrows and notes
- Diagrams that fit a template (tree, automaton, flowchart) are rebuilt from the template instead of traced.
- Open question: segmentation seeds were hand-picked in the demo. Automating them is the main research item for Phase 5 (plan in `docs/research/figure-understanding.md`): OCR labels + follow leader lines to get seeds, SAM 2 for masks, vision LLM to verify; fine-tune on AI2D only where zero-shot fails.

## D-011: Player UI direction (v2: clean modern app)
- v1 (classroom wall, aluminium frame, marker tray) was rejected as cluttered. v2 follows a clean app direction (Notion/Linear-like).
- Shell: light neutral background, slim top bar (logo, lesson name, language switch, mute), the board in a plain white card, captions in a bar under the board, a floating control pill (play, next, step dots with the current step name, speed, Ask a doubt), and the doubt chat as a side panel (bottom sheet on mobile).
- Board uses **three markers only**: ink for drawings, labels and headings; blue for keywords and the doubt sheet; red for highlights and warnings. Body outline and pointer arrows in light grey. No per-organ rainbow.
- Fonts: Geist for UI, Kalam only for what is written on the board.
- Accent `#2b4fd8` is used only for primary actions (Start, Ask a doubt, send, current step).
- Free voice upgrade: the player prefers neural browser voices (Edge "Natural"/"Online", Google) over old desktop voices; `playground/tts/generate_edge.py` makes free neural audio files.
- Every UI change is checked with Playwright screenshots (desktop + mobile).

## D-012: Doubts interrupt the lecture through a chat, and the class waits until they are cleared
- The student can interrupt at any moment (button or `D` key). The lecture pauses immediately and a **doubt chat** opens next to the board.
- Doubts are **typed in the chat, not spoken**. Answers come back as chat text, and Brofessor also sketches the answer on a temporary **doubt sheet** on the board (same drawn-not-generated rule), highlighting the related part of the diagram.
- The lecture **does not resume until the student confirms** ("Yes, clear"). "Still unclear" keeps the chat open for follow-ups. "Never mind" resumes without an answer.
- On resume, the doubt sheet is wiped and Brofessor restarts the current step's narration with a short bridge ("Okay, back to the lesson").
- The chat history stays for the whole class (doubt count shown on the button); later it feeds the end-of-class summary and quiz.
- Backend (Phase 6): the doubt + current step + Board DSL so far go to the LLM, which returns a chat answer and a mini Board DSL for the doubt sheet. The demo uses pre-scripted doubts and says so for anything else.
- Why: a real class lets you stop the teacher. Typing keeps doubts precise, works in a hostel/library, and leaves a written record to revise from.

## D-013: Voice from pre-generated neural TTS, browser voice only as fallback
- The browser's speech engine sounds robotic, especially for Hinglish. Lesson narration is now generated ahead of time with a neural TTS and stored per step (`audio/<lang>/<key>.mp3`); the player plays those files and pauses/stops them for doubts.
- Candidate: Sarvam Bulbul v4-flash with code-mixed "enhi" personas for Hinglish, Bulbul v3 for English. Final pick after the bake-off in `docs/research/voice.md` (also ElevenLabs, Google, Azure, Smallest AI, open-source Indic Parler-TTS / IndicF5).
- Generation script: `playground/tts/generate_sarvam.py` (reads `digestive-script.json`, needs `SARVAM_API_KEY`).
- In the product the backend generates and caches audio per step, so a lesson is paid for once and replayed for free.
- Doubts are text-only (D-012), so they don't need TTS.

## D-014: Player v3: the board feels live, doubts are pointable
- **Pen cursor:** a marker follows the tip of whatever is being drawn or written.
- **Single-line handwriting:** board text is drawn stroke by stroke with the Hershey Simplex (futural) single-line font, slightly slanted and jittered so it reads like marker print. Characters the font lacks (e.g. Devanagari typed in a doubt) fall back to the Kalam font with a reveal.
- **Camera follow:** the view zooms and pans after the pen. Always on for small screens, toggleable on desktop.
- **Board pages:** a full board is wiped and a new page starts (the recap is now page 2, a flow chart of the food path with helper organs). Old pages stay viewable from tabs; viewing an old page pauses the lesson.
- **Point & ask:** every drawn organ is clickable; it opens the doubt chat about that organ with matching suggestions.
- **Doubt pins + recap:** each doubt adds a pin on the timeline step where it was asked; the end screen lists them.
- **Doubt sheet** slides in like a fresh page instead of fading over the notes.
- **Timeline:** segmented progress bar with per-step fill and hover titles; click to jump.
- **Karaoke captions:** the current word is highlighted (speech boundary events, audio time, or a time estimate).
- **Transcript panel** with click-to-jump; **captions toggle**.
- **Start screen:** lesson outline + level (Basics / Standard / Quick revision sets the pace). **End screen:** quick 3-question check, doubts recap, replay, save notes as PDF (print), transcript.
- **Polish:** press feedback on controls, message enter animation, swipe-down to close sheets on mobile, hand-drawn icon set and marker-drawn logo (replacing generic icons), reduced-motion draws instantly.

## D-015: Hinglish is a class-narration option only
- The language switch ("Class in: Hinglish / English") changes only the class itself: the voice, the captions and the transcript.
- Everything else is always English: the UI, the doubt chat (questions, answers, suggestions), the board writing, the quiz and the end screen.
- Why: the board and the chat are the written record students revise from, so they stay in one consistent language; Hinglish is there to make the spoken explanation feel natural.

## D-016: Phase 1-2 architecture: Next.js player driven by Board DSL v1
- `frontend/` is a Next.js (App Router, TypeScript) static export. The board engine is plain TypeScript working on SVG (imperative drawing is simpler and faster than React for stroke animation); React only renders the shell (top bar, captions, controls, transcript, start/end screens).
- Lessons are JSON files validated by a Zod schema (`src/dsl/schema.ts`, spec in `docs/dsl.md`) before playing; `npm run validate` checks all of them. This is the contract the Phase 3 LLM will write to.
- Layout engine: region presets (`classic`, `figure-center`) with top-down allocation; when a region is full the board wipes to a new page automatically. Templates measure themselves first and are scaled to fit.
- Smart templates: tree (+ tree_add, BST layout), array, table, flowchart and automaton (dagre layout), turtle (Logo subset, for geometry), traced figure (+ figure_part with collision-free auto labels).
- References (`t1.50`, `T.r0c1`, `fig.stomach`) let arrows, labels and highlights point at parts without coordinates.
- Sample lessons: BST insertion, DFA (even 0s), interior angles of polygons, digestive system. All four run end to end in Playwright on desktop and mobile with no console errors.
- The single-file demo in `playground/` stays as the reference for features not yet ported (doubt chat, point & ask: Phase 6).

## D-017: Logo
- A marker-drawn **B wearing a tilted graduation cap** with a red tassel: "bro" + "professor" in one mark. Ink + red from the board palette, on a white tile.
- Master file `docs/assets/logo.svg`; also the app favicon (`frontend/app/icon.svg`) and the header logo (B draws itself on load).

## D-018: Phase 3: LLM lesson generation as a validated pipeline, streamed step by step
- **Two stages, not one prompt.** A planner writes the lesson outline (title, 5-8 step goals with what to draw, a 3-question quiz). A step writer then writes one step at a time, given the plan, the board state so far (every drawn id and its parts) and how full each region is. Small calls fail less, can be repaired one at a time, and let the class start before the lesson is finished.
- **Validate, repair, salvage.** Every response is checked twice: Pydantic (a mirror of the Zod schema) and semantic checks the schema can't express (references point at drawn parts, unique ids, regions exist in the layout, per-template size limits, Hinglish fields present when needed). Errors are sent back to the model as a repair message (max 2 rounds). If a step still fails, invalid actions are dropped so the lesson never breaks the player. Every count is recorded.
- **The model never places anything.** D-001 holds: the LLM picks templates and references; the layout engine decides positions. `traced_figure` / `figure_part` are not offered to the model yet (they need a traced asset: Phase 5).
- **Provider-agnostic** thin HTTP client: Gemini, any OpenAI-compatible API (OpenAI, Groq, OpenRouter, local Ollama), and a replay provider that plays recorded responses so tests and demos run offline without keys.
- **Streaming:** `GET /api/generate` sends Server-Sent Events (`plan`, `step`…, `done`). The player starts after the first step; if it catches up with the writer it waits with "Writing the next step…". Finished lessons are cached on disk (same topic + level + language opens instantly) and listed on the home page. Per-IP rate limit; task cancelled when the client disconnects.
- **Eval harness** (`eval/`): 30 topics across 12 subjects. Measures plan valid first try, steps valid first try / after repair / salvaged, actions dropped, time to first step, tokens, cost, template coverage, and optional LLM-as-judge scores (accuracy, clarity, visual use, pacing). This is how prompt and model changes are compared, with numbers instead of impressions.

## D-019: Scrapbook layer on a minimal player
- Picked from 22 reference styles: **Scrapbook on a Minimalism base**. It continues the "Drawn, not generated" story (marker logo, single-line handwriting) instead of decorating around it.
- **Where:** home page (ruled notebook form with tape, sticky-note topic ideas, taped index cards, highlighter section titles), start screen (torn notebook page with the outline), end screen (LESSON COMPLETE stamp, quiz as index cards). The player stays plain white with the 3-marker palette: nothing competes with the board.
- **Headings are written by the board's own pen:** a `Handwritten` component draws text in Hershey futural stroke by stroke (CSS dash animation, static under reduced motion).
- **Type:** IBM Plex Sans for UI text, Kalam (handwritten, made in India, Devanagari-ready) for notes and labels. Geist dropped.
- **Interaction:** cards and stickies straighten on hover instead of the usual lift; primary buttons are ink with a blue offset shadow that presses in.
- **Mobile:** start and end screens open full-screen under the top bar (the board is too short to hold them).

## D-020: Phase 4: server-side neural narration with word timings
- **Voices are made on the server, per step, and cached** (`backend/app/tts`). Default provider: Edge neural voices (`en-IN-NeerjaNeural`, `hi-IN-SwaraNeural`), free, no key, and they return **word boundaries**. Sarvam Bulbul is the switch for production-quality Hinglish; `off` keeps the browser voice.
- **Word timings drive the captions.** The player highlights the word at the audio's current time instead of guessing from text length, and the step length comes from the real audio. For Hinglish the spoken text (Devanagari `hi_speech`) and the caption (Roman `hi`) differ, so progress maps by word fraction.
- **No waiting for audio:** steps are voiced in the background while the lesson is generated, and the player prefetches the next step's audio during the current one.
- **Cache key = hash(provider, voice, text):** a step is voiced once; an edited step gets a new file automatically. Files are immutable and served with long cache headers.
- **Fallback chain in the player:** API voice → pre-generated `/audio` files → browser voice. A failure never stops the class.
- Supersedes the bake-off default in `docs/research/voice.md` for now: Edge for development, Sarvam to be compared before launch.

## D-021: Phase 5: teach from uploaded material, figures redrawn automatically
- **Upload once, analyse once.** `POST /api/materials` takes a PDF, PPTX, TXT or MD (25 MB, 150 pages). The id is a hash of the file, so the same file is never processed twice; the analysis is cached per model.
- **Extraction keeps pages.** Text is stored per page / slide (speaker notes included) so every planned step carries `pages` and the step writer gets exactly that source text. Figures: embedded images big enough to be diagrams, plus a render of the drawing area for PDF pages whose diagram is vector art. Logos, icons and flat backgrounds are skipped.
- **Teaching Profile from the material.** An analyzer call returns title, subject, summary, profile (subject type, content type, level, pace) and 2-8 topics with their pages. The student picks a topic or the whole thing, plus level and language, before the class starts. If the call fails, topics come from the file's own outline: never a dead end.
- **Figures without hand-picked seeds (replaces the manual step of D-010).** A vision call names each teachable figure's parts and boxes them (0-1000 coordinates); `app/material/trace.py` removes label text and leader lines (inpainting), builds the foreground, segments each part with GrabCut seeded by its box (fallback: foreground in the box) and traces outlines + detail strokes. Output is the same format the digestive sample uses, so the player needed no new template. Line art keeps its lines; only text-sized blobs are removed.
- **The model may now use `traced_figure` / `figure_part`, but only for traced figures.** It writes the short id (`"src": "fig2"`); the validator checks the figure exists, is drawn once, and that every part key is real; the server rewrites `src` to `/api/materials/<id>/figures/fig2.json`. The player loads figures that arrive mid-stream.
- **Grounding rules in the prompts:** teach the material's order, definitions and notation; no extra topics. The lesson credit says "From your material: ...".
- **Degrade, don't fail:** no vision model -> no figures (lesson still uses templates); a figure that traces badly is dropped; a provider error in analysis -> fallback outline.
- Not yet: scanned PDFs (OCR), images as uploads, SAM for harder figures (docs/research/figure-understanding.md, Level 1 step 3).

## D-022: More narration voices, picked in the player
- **Voice menu in the lesson header**, per class language, remembered in the browser. The server lists Edge voices always (Indian English, Hindi, and the Multilingual Ava / Andrew that read Devanagari + English in one voice), plus **Gemini TTS** (uses the same GEMINI_API_KEY), **ElevenLabs** (word timings from its character alignment) and **Sarvam** once their keys are set.
- Voice ids are `provider:voice`; the API only accepts ids from its own catalog. Audio stays cached per voice.
- **A premium voice that fails (quota, key, network) falls back to the free Edge voice on the server**, so the class keeps a neural voice instead of dropping to the robotic browser voice. Gemini TTS has its own small per-minute limiter.
- **Bug fixed: voice stopping mid-lesson.** Steps of a lesson still being generated were not findable for /api/tts (404), and one failed request switched the whole lesson to the browser voice. Live steps are now served, and the player only gives up on the server after 3 failures in a row.

## D-023: Trace only illustrations; rebuild diagrams with templates
- First real material (CUDA slides) showed the limit of D-021: block diagrams, arrays and flowcharts traced into wobbly blobs with their text gone, and a traced figure was drawn on top of a flowchart already on the page.
- The vision call now classifies each figure: **illustration** (organic shapes: anatomy, cells, apparatus) is traced; **diagram** (boxes, arrows, grids, arrays, tables, trees, flowcharts) is described in words (nodes, labels, links) and the step writer rebuilds it with flowchart / array / table / tree templates using the same labels; **skip** for photos, logos, code screenshots and plots.
- Safety net: a traced result whose parts are mostly rectangles is dropped as a diagram (`trace.looks_boxy`).
- The validator enforces an empty main region for a traced figure (new_page first) and no other main-region diagram on that page.
- Analyses and material lessons made before this change are not reused (cache version v2).

## D-024: Voice and board in sync, sentence by sentence
- Problem: a step's narration played as one block while its actions were drawn one after another, so the professor talked about things before they appeared (or after).
- Now (frontend/src/board/engine/sync.ts): narration is split into sentences; each action is attached to the sentence that names it (shared keywords and acronyms, in order; otherwise spread evenly; pointers like highlight/arrow stay close to the drawing they point at).
- The pen starts sentence k's drawings when the voice reaches sentence k, and the voice holds at the end of sentence k until those drawings are done. Works with word-timed audio (Edge, ElevenLabs), untimed audio (by share of duration), the browser voice (spoken piece by piece) and voice off (caption pacing). Skip and pause still work.
- Next: the step writer could mark cue words explicitly per action; the keyword match is the no-model-change first version.

## D-025: Phase 6: live doubt chat, grounded in the board
- Implements D-012 with the real backend. `D` or the Doubt button pauses the class and opens the chat (bottom sheet on phones). The chat is always English.
- `POST /api/doubt` gets the lesson id, the step the class is paused at, the question and the last few turns. The server **replays the lesson's steps up to that point** to know exactly what is on the board (every element id and part), and sends that plus everything said so far to the model.
- The model returns `answer` (2-6 sentences), `point_at` (one reference on the lesson board, circled in red while the doubt is open), `sheet` (0-6 Board DSL actions drawn on a temporary doubt sheet laid over the board) and `suggest` (up to 2 follow-up questions shown as chips).
- **Same guardrails as lesson steps:** the pointer must name something already drawn, sheet actions are validated on a blank board (no new_page, no traced figures), errors go back to the model (repair), and if it still fails the answer is kept while the bad pointer and actions are dropped (salvage). The board can never break because of a doubt.
- "Yes, resume class" clears the sheet and the circle and resumes where the class paused (simpler than restarting the step's narration, as D-012 first planned). Closing the chat counts as "never mind".
- Doubts are kept for the whole class: count badge on the button, pinned cards on the end screen, and a section in the printed notes.
- Notes export: "Save notes as PDF" now prints every board page as a vector snapshot, then what was explained, the doubts with answers, and the quiz with answers.
- Separate rate limit for doubts (`BROFESSOR_DOUBT_LIMIT`, default 60 per hour per IP).
- Not yet: Bro Mode (an AI student voicing doubts) and "point and ask" (click a part of the board to ask about it).

## D-026: Phase 7 launch hardening, from an external review
An outside review (8.3/10 as a portfolio project, 6/10 launch readiness) found five real gaps; all were confirmed in the code and fixed:
- **Upload privacy.** Uploaded material keeps its extracted text and figures on the server (the old privacy policy said otherwise). Now: lessons made from material are never in the public recent list, material and everything derived from it (lessons, audio) is deleted after `BROFESSOR_RETENTION_DAYS` (7, checked on start-up and on every upload), and `BROFESSOR_UPLOADS=off` disables uploads and material routes for shared deployments. The home page hides the upload card when the server has uploads off. PRIVACY.md now describes exactly this. Real per-user ownership waits for accounts.
- **Live generation stream.** Steps are kept by their SSE index in one place and fed to the player strictly in order, so a cached lesson arriving in one burst, a duplicate event or a late event from an old attempt can never repeat a step. EventSource is closed on any error so it never reconnects into a second generation. If generation fails after some steps, those steps stay playable, the class ends cleanly after them, and an in-player banner offers *Try again* (a fresh attempt that replaces the lesson, never merged with the old one).
- **Stale doubt answers.** Each open chat is a session; closing it, jumping steps or leaving the lesson ends it. An answer that arrives for an ended session (or another step) only fills in the chat text; it never circles or sketches on the board.
- **Dependencies.** Next.js 16.5.0 and DOMPurify 3.5.1; `npm audit` is clean and runs in CI.
- **Honest demo.** *Try a sample class* on the home page; a banner when the backend is offline or in replay demo mode (any topic replays the recorded BST lesson), "Teach me (demo)" on the button and a demo label on the start screen. README opens with the 2-minute demo sequence.
- **Repeatable checks.** GitHub Actions: pytest, audit, lesson validation, type-check, build, and Playwright browser checks for the four flows above (`e2e/run.sh`).
- Still open: a live-provider benchmark with a manual teaching review (needs the key, run locally), deployment, accounts.

## D-027: Point-and-ask
- Click (or tap) any part of a diagram on the live board to ask about it: a tree node, an array cell, a table cell or row, an automaton state or transition, a flowchart box, a turtle vertex, a figure part, or a whole diagram/note. Something a chat window cannot do.
- The player hit-tests the click against what is registered on the live page (parts first, then the smallest diagram that contains the point) and names it for people ("node 35", "row 2, column 1", "transition q0 → q1", a flowchart box by its text). On a mouse, hovering shows "Ask about …".
- The click pauses the class, opens the doubt chat with that part circled in red, and offers quick questions ("Why is this here?", "What does this mean?", "What happens to this next?").
- The reference goes to `/api/doubt` as `focus` (pattern-checked, then validated against the replayed board like any pointer; ignored if it is not on the board) and the model is told the doubt is about it.
- Browser check `point`: sweeps the board with the mouse until it finds a tree node, clicks it, and checks the pause, the circle, the chat prompt and the `focus` sent to the API.

## D-028: First live benchmark, and what it changed
First real run (Gemini 3.5 Flash-Lite, 10 DSA/TOC topics, `--doubts --judge`): 10/10 lessons, steps valid 89% first try and 100% after repair, 0 salvaged, 20/20 doubts answered (85% valid first try, 90% circled the board), judge 4.8 / 4.9 / 4.9. Weak spots: **22 s to the first step** (plan 12 s + first step 9 s, limiter waits included) and one real teaching error (heap insertion: narration said "inserting 3" while the board inserted 4).
- **Every repair was one of two repeated mistakes**: an id reused for the next state of a diagram ("arr", "A"), or a `region` on a side_note. Both are now fixed in code before validation (`_normalize`: rename the id and follow later references in the same step; drop fields the action does not take). Each saved repair is a ~10 s model call.
- **Quiz moved out of the plan**: the plan only carries what step 1 needs, so it is shorter and the class starts sooner. The quiz is written after the last step from what was actually taught (better questions, consistent values).
- **Board and voice must agree**: a `tree_add` whose node is not named in that step's narration is sent back for repair (catches the heap mistake). The planner now fixes the worked example's values up front.
- **Second run (same code, 00:10):** 10/10, steps 84% first try / 100% after repair, doubts 100% valid first try and 100% circled the board, judge 4.6 / 4.7 / 4.9, first step 18.6 s. 8 of its 10 repairs were the two patterns above. The judge's other complaints were all **values drifting between steps** (an array's index 3 changing from 12 to 18, a hash table's buckets changing). Cause: the step writer saw the ids on the board but not their values. Now it gets "exact values on the board now": the latest values of every array, table, tree (with inserts), automaton and flowchart, kept across page turns. Also fixed in code: extra keys on a step, invented type names (`side` → `side_note`); the prompt says there is no `automaton_add` (redraw as a new diagram).
- **Third run (with the fixes):** steps **99% valid on first try** (66/67, one repair), 6 mistakes fixed in code, judge **4.9 / 5.0 / 4.9**, zero "values drifted" complaints (one left: a merge-sort split tree missing a child for an odd split). Doubts 20/20, 95% valid first try. Time to first step is still ~20 s median: on the free tier the limiter allows 12 calls per rolling minute and an eval topic needs ~14 (steps, quiz, judge, doubts), so calls queue. The eval now records queue time per call and reports time to first step without it.
- **Hinglish run (5 topics):** 100% steps valid first try, doubts 10/10 valid first try with a 2.1 s median, judge 4.8 / 4.8 / 5.0. With an empty limiter queue the first step took 5.1 s and 6.1 s; queued topics took 36-37 s, so time to first step is a free-tier artefact, not model speed. The judge's one flag (BFS should mark visited on dequeue) was itself wrong: the lesson marked on enqueue, which is standard.
- Thinking is not the cause: 3.5 Flash-Lite already defaults to minimal thinking. On the free tier the 12 requests/minute limiter is part of every latency.

## D-029: Manual review finds what the judge missed (heap lesson)
Slazz's first manual review (min-heap insertion, which the judge scored 5/5/5) found the board congested. Reading the lesson JSON showed worse:
- **Wrong answer:** the final heap was `[3,4,8,10,12,5]`; inserting 4 into `[3,5,8,10,12]` gives `[3,5,4,10,12,8]`. Fix: the plan now carries a `worked_example`, the solved example with every intermediate state, written once and checked state by state; every step writer gets it as the answer key. The planning call (one per lesson) uses a higher Gemini 3.x thinking level (`BROFESSOR_PLAN_THINKING=medium`); step calls stay minimal and fast. If a model rejects the setting the call is retried without it.
- **Drawing on a hidden page:** step 2 began a new page and then inserted into the tree on the previous page, so the student saw no tree at all. The validator now tracks which page each element lives on; generated steps may not refer to (highlight, label, arrow, insert into, erase) anything on an earlier page, and the board state shown to the writer marks such elements. Doubt pointers follow the same rule.
- **Two arrows on one edge:** an `arrow` drawn over an edge a flowchart or automaton already has is rejected (overlapping labels).
- **Ambiguous formula:** "i - 1 / 2" as plain text. Rule: any expression with operators is a `formula` action in LaTeX with explicit grouping.
- **Congestion:** diagrams in a region were stacked 18 px apart and never grew. Now 40 px between diagrams, 20 px between text blocks, and a small diagram may scale up to 1.2x when it uses under half of the room left.
- Lesson: an LLM judge from the same model family gave 5/5/5 to a lesson with a wrong final answer. Manual review stays part of every benchmark.

## D-030: A figure classifier in front of the vision model
Every candidate figure used to cost a vision call, taken in page order and capped at 6 per upload (`MAX_VISION`). A semester of real lecture files shows why that wastes the budget: of the candidate figures the extractor finds, many are pages of text, code screenshots, plots, photos and logos, all of which the vision prompt then answers with "skip".
- **What:** a MobileNetV3-Large fine-tuned on six classes that mirror the vision prompt's decision (diagram, illustration | plot, photo, text, decor), exported to ONNX (CPU, onnxruntime) and run on every candidate before analysis. Confident non-drawables get no vision call; the rest are ranked by p(diagram) + p(illustration), so the 6 calls go to the best candidates, not the first ones.
- **Safety first:** a figure is skipped only above a confidence threshold chosen on validation so that at least 97% of drawable figures still reach the vision model. Missing model, missing onnxruntime or `BROFESSOR_FIGCLASS=off`: analysis runs exactly as before.
- **Data:** ground truth is labels on figures extracted by the app's own extractor from lecture PDFs/PPTX (dedup by dHash), split by file so test decks are unseen. ACL-Fig (scientific paper figures) adds training variety; a model trained on it alone is reported too, to show the domain gap between papers and slides.
- **Baselines:** today's rule (send everything) and logistic regression on hand-crafted image features (colour, edges, straight lines, entropy).
- **Train and serve share one preprocessing function** (`figclass.letterbox`: pad to square on white, never stretch), and export checks PyTorch vs ONNX on real figures.
- **Data, as built:** 2,131 candidate figures from 99 lecture files of one semester (436 near-duplicates removed); 600 labelled, 300 from test decks and 300 from train decks. Labels were proposed with AI assistance and reviewed by hand in `ml/review.py`, which changed 21 of them (3.5%). ACL-Fig contributed 3,342 figures.
- **Results** (300 figures from 53 unseen decks): accuracy 82.3%, macro-F1 0.56; the skip gate (threshold 0.73) lets 96.6% of drawable figures through. With 6 vision calls per deck, calls drop from 279 to 135 (-52%) while drawable figures reached rise from 82 to 85 of 89. ACL-Fig alone: 77.7%, and ranking with it reaches only 79, so lecture figures matter. Logistic regression on features: macro-F1 0.34. CPU: 2.5 ms per figure.
- **Known weak spots:** decor (F1 0.17: banners and word-art look like text) and illustration (2 test figures, both missed; lecture decks have very few). Macro-F1 is pulled down by these two; the per-class table in `ml/results/final/eval.json` is the honest view.

## D-031: (next decision)

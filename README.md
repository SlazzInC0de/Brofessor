<div align="center">

<img src="docs/assets/logo.svg" width="96" alt="Brofessor logo">

# 🧑‍🏫 BROFESSOR

### An AI professor that teaches on a live whiteboard

**Give it any topic, or upload your material (PDF, PPT, notes). Brofessor teaches it on a whiteboard the way a professor does: writing, sketching and explaining out loud. In English or Hinglish.**

![Next.js](https://img.shields.io/badge/Next.js-0f172a?logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-0f172a?logo=typescript&logoColor=3178C6)
![FastAPI](https://img.shields.io/badge/FastAPI-0f172a?logo=fastapi&logoColor=009688)
![Pydantic](https://img.shields.io/badge/Pydantic-0f172a?logo=pydantic&logoColor=E92063)
![Gemini](https://img.shields.io/badge/Gemini_%7C_OpenAI--compatible-0f172a?logo=googlegemini&logoColor=8E75B2)
[![CI](https://github.com/SlazzInC0de/Brofessor/actions/workflows/ci.yml/badge.svg)](https://github.com/SlazzInC0de/Brofessor/actions/workflows/ci.yml)
![Status](https://img.shields.io/badge/status-beta-f59e0b)
[![License: MIT](https://img.shields.io/badge/license-MIT-0f172a)](LICENSE)

**[▶ Try it live](https://brofessor-kappa.vercel.app)** <sub>(free-tier API: the first lesson after a quiet spell can take about a minute to start)</sub>

<img src="docs/assets/demo.gif" width="860" alt="Brofessor drawing a binary search tree, pausing for a typed doubt, circling the node on the board and resuming">

**99%** of generated steps valid on the first try · **20/20** mid-class doubts answered · first step on the board in **5-6 s** · every diagram drawn stroke by stroke, never pasted<br>
<sub>Gemini 3.5 Flash-Lite benchmark on 10 DSA and theory-of-computation topics, plus a manual review. Details in <a href="#-eval">Eval</a>.</sub>

</div>

---

**Contents:** [See it in 2 minutes](#-see-it-in-2-minutes) · [Core rule: drawn, not generated](#️-core-rule-drawn-not-generated) · [Sketch like a professor, not an artist](#️-sketch-like-a-professor-not-an-artist) · [Adaptive teaching](#-adaptive-teaching) · [Doubts mid-lecture](#-doubts-mid-lecture) · [Product references](#-product-references) · [Teaching modes](#-teaching-modes) · [Architecture](#️-architecture) · [Run it](#-run-it) · [Eval](#-eval) · [Folder structure](#-folder-structure) · [Tech stack](#-tech-stack) · [Roadmap](#️-roadmap) · [Security and privacy](#-security-and-privacy)

---

## 👀 See it in 2 minutes
Open the **binary search tree insertion** sample (home page → *Try a sample class*; it works without an AI key):

1. Brofessor draws the tree and explains, voice and pen in sync.
2. At step 2, press **D** and type *"Why did 35 go left here?"*. The class pauses.
3. The answer arrives in the chat, the related node is **circled on the lesson board**, and a small **doubt sheet** sketches the path.
4. **Yes, resume class** clears the sheet and the class continues where it stopped.
5. The end screen has a quick quiz with a score, your doubts pinned as cards, and **Save notes as PDF** (every board page, the explanation, your doubts, the quiz).

<p align="center"><img src="docs/assets/demo-doubt.png" width="49%" alt="A doubt answered in the chat with a sketch on the doubt sheet"> <img src="docs/assets/demo-board-mark.png" width="49%" alt="The node the answer is about, circled on the lesson board"></p>

> **Offline / demo mode:** without an AI key the backend runs in `replay` mode and every topic replays one recorded lesson (BST insertion). The home page says so. Real generation, doubts on any lesson and uploads need a key (Gemini works on the free tier).

## ✏️ Core rule: drawn, not generated
Nothing is pasted or AI-generated as an image. Every diagram, graph, tree or automaton is drawn stroke by stroke from code. If the source material contains a figure, Brofessor understands it and redraws it on the board.

## 🖍️ Sketch like a professor, not an artist
Outlines first. No heavy colouring or shading. Detail is added only where it carries meaning (for example, the coils of the small intestine show that it is a long tube packed into a small space).

## 🎯 Adaptive teaching
When material is uploaded, Brofessor scans it and builds a **Teaching Profile** (subject, content type, level, length, visual kit, pace), then teaches accordingly: maths numericals as step-by-step derivations, DSA with trees and dry runs, theory with flowcharts and timelines. The user can override level, length, language and mode.

## ✋ Doubts mid-lecture
Stop the class at any moment (press **D**) and type your doubt, or **click any part of a diagram** (a node, a cell, a state) to ask about exactly that. Brofessor answers in the chat, circles what it is talking about on the board, sketches on a doubt sheet when a picture helps, and only continues once you say it's clear.

## 🔍 Product references
- **Solvely.ai** (`docs/research/solvely-reference.md`): text-based step-by-step solutions. Brofessor teaches the same content on a live board with voice.
- **NotebookLM** (`docs/research/notebooklm-reference.md`): podcasts and whiteboard-style videos built from AI-generated images, pre-rendered. Brofessor is live, draws exact strokes, takes doubts mid-lesson and speaks Hinglish.

## 🎓 Teaching modes
- **Class Mode:** Brofessor teaches, the user is the student (MVP)
- **Bro Mode:** Brofessor plus an AI student character in conversation, synced with the board (later)

## 🏛️ Architecture
```
Input (topic / PDF / PPT / notes)
  -> Content Extractor              -> pages of text + candidate figures
  -> Figure classifier (CNN, ONNX)  -> skip text / plots / photos / logos, rank the rest
  -> Material Analyzer (LLM)        -> Teaching Profile + topics
  -> Figure reader (vision LLM)     -> part names + boxes -> Tracer (OpenCV) -> strokes
  -> Lesson Planner (LLM)
  -> Board Script Generator (LLM)   -> Board DSL (JSON)
  -> Validator + Layout Engine
  -> TTS (audio per step)
  -> Board Player (SVG stroke animation + audio sync)
```
Key decision: the LLM decides **what** to draw and say. The Layout Engine decides **where**.

## 🚀 Run it
```bash
# 1. backend (lesson generation)
cd backend
pip install -r requirements.txt
copy .env.example .env          # set BROFESSOR_PROVIDER + API key (or "replay" to run offline)
uvicorn app.main:app --port 8000

# 2. frontend (player)
cd frontend && npm install && npm run dev     # http://localhost:3000
```
Type any topic on the home page, or drop your slides / notes (PDF, PPTX, TXT, MD) on it. For a file, Brofessor shows what it understood first: a Teaching Profile, the topics with their pages and the figures it can redraw; pick one and the class is taught from your material, with its figures traced onto the board. Use a vision-capable model (e.g. Gemini 3.5 Flash-Lite) for figure redraw.

The lesson is planned, written step by step by the LLM, validated, and streamed into the player while it plays. If generation stops half-way, the steps that arrived stay playable and the player offers *Try again*. Four hand-written sample lessons work without the backend. Lesson format: `docs/dsl.md`. Backend details: `backend/README.md`.

**Deploy:** one-click Render blueprint (`render.yaml`), steps in [docs/deploy.md](docs/deploy.md), then `bash e2e/smoke.sh <site> <api>`. Run with `BROFESSOR_UPLOADS=off` until there are accounts (see [PRIVACY.md](PRIVACY.md)): uploaded material and lessons made from it are unlisted and deleted after `BROFESSOR_RETENTION_DAYS` (7), but anyone with a link can open them.

## ✅ Checks
Every push runs [CI](.github/workflows/ci.yml): backend tests (pytest, offline replay), `pip-audit`, `npm audit` (high), lesson validation, type-check, production build, and browser checks (`e2e/run.sh`, Playwright) for the flows that broke before:
- generation failing half-way (steps that arrived stay playable, retry offered),
- a cached lesson arriving in one burst (no duplicated steps),
- a doubt answer arriving after the chat was closed or the class jumped (no stale circle or sketch),
- the full doubt flow (pause, answer, circle, sheet, resume, recap),
- point-and-ask (hover names the part, click pauses and asks about it).

Run them locally: `cd frontend && npm run build`, then `cd e2e && npm ci && npx playwright install chromium && npm test`.

## 📏 Eval
```bash
python eval/run_eval.py --provider gemini --limit 10 --doubts --judge --publish --concurrency 1
```
Generates a lesson per topic in `eval/topics.yaml` and reports schema validity (first try / after repair), salvaged steps, time to first step (median / p90), tokens, cost, judge scores, and with `--doubts` two mid-class doubts per lesson (answer time, validity, how often the answer circles the board or sketches). It also writes `review.md`, a checklist for watching each lesson yourself: schema validity says a lesson renders, not that it teaches the right thing.

**Latest results** (Gemini 3.5 Flash-Lite, free tier, 10 DSA / theory-of-computation topics, 2 doubts per lesson; 5 Dec 2026):

| | Run 1 | Run 3 (after the fixes in D-028) |
|---|---|---|
| Lessons generated | 10/10 | 10/10 |
| Steps valid on first try (after self-repair) | 89% (100%) | **99% (100%)** |
| Model repair calls | 7 | **1** |
| Doubts answered / circled the right part of the board | 20/20 / 90% | 20/20 / 90% |
| LLM judge: accuracy / pedagogy / visual fit (1-5) | 4.8 / 4.9 / 4.9 | **4.9 / 5.0 / 4.9** |
| Teaching mistakes flagged by the judge | 2 (heap trace) | 1 (merge-sort split tree) |
| Time to first step, median (incl. free-tier queueing) | 22.3 s | 19.9 s |

**Hinglish run** (5 topics): steps 100% valid on first try, 10/10 doubts valid on first try (median answer 2.1 s), judge 4.8 / 4.8 / 5.0. Its only flag was wrong: it claimed BFS should mark nodes visited when dequeued, while the lesson correctly marks them when enqueued (the standard way, so no node is queued twice). An LLM judge is a hint, not ground truth.

**Speed:** when the free-tier queue was empty the first step arrived in **5.1 s and 6.1 s**; the ~20-37 s medians come from the eval itself filling Gemini's free limit of 12 requests per minute (each topic also runs a quiz, a judge and two doubts). A single student, or a paid key, sees the 5-6 s.

What changed between the runs: the two mistakes behind every repair are fixed in code, the step writer sees the exact values already on the board (the judge's complaints were values drifting between steps), and the quiz is written after the lesson. The judge is the same model family, so the manual review in `review.md` is still the real test. Details: [D-028](docs/decisions.md).

**Figure classifier** (before any vision call; full numbers in [ml/README.md](ml/README.md#results)). Tested on 300 figures from 53 lecture decks the model never saw:

| | Accuracy | Vision calls (53 decks, 6 per deck max) | Drawable figures that reach the vision model |
|---|---|---|---|
| Before: send figures in page order | - | 279 | 82 of 89 |
| **MobileNetV3, ACL-Fig + lecture figures** | **82.3%** | **135 (-52%)** | **85 of 89** |
| Same model, ACL-Fig only | 77.7% | 121 | 79 of 89 |
| Logistic regression on image features | 43% (macro-F1 0.34) | - | - |

Half the vision calls, and slightly more drawable figures redrawn, because the budget now goes to the best candidates instead of the first ones. 2.5 ms per figure on CPU (ONNX, 16.8 MB).

## 📁 Folder structure
```
Brofessor/
  frontend/      Next.js player + board engine + Board DSL v1 (Phase 1-2)
  backend/       FastAPI: LLM lesson generation pipeline, SSE streaming (Phase 3), material upload + figure tracing (Phase 5)
  eval/          Eval harness: topic set + metrics report
  ml/            Figure classifier: data collection, labelling tool, training, evaluation, ONNX export
  playground/    Early experiments: figure tracing, TTS scripts, the original schematic figure
  docs/
    log.md         Daily log
    decisions.md   Decisions with reasons
    dsl.md         Board DSL v1 reference
    week1.md       Week 1 day-by-day plan
    research/      Research notes
```

## 🧰 Tech stack

Planned for the full build; the parts in use today are Next.js, TypeScript, SVG, FastAPI, Pydantic, PyMuPDF, python-pptx and OpenCV.

Next.js, TypeScript, SVG, rough.js, perfect-freehand, opentype.js, KaTeX, GSAP | FastAPI, Pydantic, PyMuPDF, OpenCV | Sarvam Bulbul TTS (Hinglish, pre-generated per step)

## 🗺️ Roadmap
| Phase | Scope | Status |
|---|---|---|
| 0 | Research + DSL v0 | Mostly done |
| 1 | Renderer MVP (JSON to animated board) | Done |
| 2 | Smart templates (tree, automaton, flowchart, table) | Done |
| 3 | LLM lecture generation + eval harness | Done |
| 4 | Voice (English + Hinglish) + sync | Done |
| 5 | PDF/PPT scanning + figure redraw | Done |
| 6 | Doubts, quiz, notes export, Bro Mode | Doubt chat, point-and-ask, quiz score and notes done; Bro Mode in the backlog |
| 7 | Polish + deploy | Launch hardening done (privacy, stream recovery, CI, honest demo); deploy next |

## 🔒 Security and privacy

- API keys live only in `backend/.env`, never in the repo. The API is rate limited per IP and CORS is locked to the frontend origin.
- [PRIVACY.md](PRIVACY.md) explains what is sent to the AI provider, what is cached and how to get a lesson removed.
- Found a vulnerability? Please report it privately as described in [SECURITY.md](SECURITY.md).

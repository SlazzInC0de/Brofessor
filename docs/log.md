# Daily Log

Format: three lines a day. Done / Blocked on / Next.

---

## Day 1 (21 Oct 2026)
- Done: Project kickoff, repo structure, product references (Solvely, NotebookLM), first tracing demo (`playground/00-digestive-demo.html`).
- Blocked on:
- Next:

## Day 2 (22 Oct 2026)
- Done: Player UI redesign (classroom wall, aluminium frame, marker-tray controls, clickable chapters). Doubt interruption via chat with board sketches; class resumes only after the doubt is cleared (D-012). Figure-understanding research plan. Voice: player plays pre-generated neural TTS files (Sarvam script + bake-off plan, D-013). UX review fixes: chat close, chapter fades, caption bar, mobile bottom sheet, contrast, segmented language switch.
- Blocked on:
- Next:
- UI v2 (clean modern app, 3-marker board) after v1 was rejected; free neural voice path (Edge voices) added.

## Day 3 (22 Oct 2026)
- Done: Player v3 (D-014): pen cursor, single-line handwriting (futural), camera follow, board pages + recap flow chart, point & ask, doubt pins, sliding doubt sheet, timeline, karaoke captions, transcript, start/end screens, hand-drawn icons and logo, captions toggle, reduced motion.
- Hinglish limited to class narration; UI and doubt chat always English (D-015).
- Blocked on: real neural voice files (needs `generate_edge.py` or a Sarvam key run locally).
- Next:
- Phase 1-2 done (D-016): Next.js player in `frontend/`, Board DSL v1 with Zod validation, layout engine with auto pages, templates (tree, array, table, flowchart, automaton, turtle, traced figure), 4 sample lessons, all verified end to end.

## Day 4 (25-26 Oct 2026)
- Done: Phase 3 (D-018). FastAPI backend: Pydantic DSL mirror, semantic validator, planner + step writer prompts with few-shot samples, repair loop, salvage, providers (Gemini, OpenAI-compatible, replay), SSE endpoint, disk cache, rate limit. Eval harness with 30 topics and a markdown report. Frontend: "What do you want to learn?" form, live streaming into the player (start after the first step, waiting state), recently generated list. 17 backend tests; end-to-end verified offline with the replay provider.
- Blocked on: real eval numbers need an API key run locally.
- Next: run the eval with a real model, tune prompts from the report, then Phase 4 (voice per step).
- UI: scrapbook layer on home, start and end screens; hand-drawn headings in the board's own handwriting; Plex Sans + Kalam (D-019).

## Day 5 (1 Nov 2026)
- Done: Phase 4 (D-020). TTS module (Edge neural voices with word timings, Sarvam, fake for tests), `/api/tts` + `/api/audio` with disk cache, background voicing during generation, player uses server audio with word-accurate karaoke and next-step prefetch, fallback to files and browser voice. 21 backend tests; e2e verified with the fake voice.
- Blocked on: hearing the real Edge voices needs a local run (the build sandbox cannot reach the voice service).
- Next: listen to English + Hinglish, pick voices and rate; then Phase 5 (PDF/PPT scanning) or Phase 6 (doubt chat).

## Day 6 (2 Dec 2026)
- Done: Phase 5 (D-021). Upload PDF / PPTX / TXT / MD, per-page extraction with figures (raster + vector areas), analyzer -> Teaching Profile + topics, vision naming + automatic figure tracing (GrabCut per part, labels inpainted), material-grounded planner and step writer, `traced_figure` / `figure_part` open to the model with validation, home page upload + profile card (topic, level, language, figures found). 25 backend tests; e2e verified in the browser with a scripted model (upload -> profile -> lesson with the traced cell figure on the board).
- Blocked on: real numbers need a vision-capable key run locally (Gemini 2.5 Flash works for both text and vision).
- Next: try 5 real course PDFs/PPTs, check figure part boxes and tracing quality, then Phase 6 (doubt chat).

## Day 7 (3 Dec 2026)
- First real run on the laptop: Gemini 2.5 Flash is closed to new keys (default is now gemini-3.5-flash-lite) and the free tier's 15 requests/min crashed a lesson mid-way (now: limiter + retryDelay, D-021 follow-up).
- Done: D-022, voice menu (Edge, Gemini TTS, ElevenLabs, Sarvam) with server fallback to Edge; fixed narration dropping to the browser voice mid-lesson.
- Next: real PDFs with the new limits; compare voices for Hinglish.

## Day 8 (4 Dec 2026)
- Done: Phase 6 core (D-025). `/api/doubt` with board-state replay, pointer + doubt-sheet validation, repair and salvage; chat panel (pause on open, follow-up chips, resolve), red circle on the lesson board, doubt sheet over the board, doubt recap on the end screen, quiz score, printed notes with board snapshots. Array labels no longer overlap the first cell. 37 backend tests; e2e verified in the browser on desktop and phone with a scripted model.
- Next: try doubts with Gemini on real lessons; then Bro Mode or point-and-ask, and Phase 7 (deploy).
- Phase 7 hardening (D-026) after an external review: upload privacy (unlisted, 7-day retention, uploads flag, honest PRIVACY.md), stream recovery (index-keyed steps, keep partial class, retry), stale doubt answers ignored on the board, Next.js 16.5.0 + DOMPurify 3.5.1 (audit clean), sample-class entry and demo labels, CI with 4 Playwright browser checks. 41 backend tests.
- Deploy prep: `render.yaml` blueprint (API + static site, uploads off, spoof-safe rate-limit IP), `docs/deploy.md`, `e2e/smoke.sh`. Security pass with the launch checklist: no secrets in git history, no source maps, API security headers (ASGI middleware, SSE-safe), FastAPI 0.165 / Starlette 1.10 / uvicorn 0.55 (pip-audit clean, now in CI), lifespan instead of on_event. Polish: per-lesson tab titles, share preview image, robots.txt, 404 page. Eval: `--doubts`, median/p90 latency, `review.md` manual review sheet. 43 backend tests.
- Second review caught three deploy blockers, all reproduced and fixed: a fresh install pulled opentelemetry-api 1.46.0, which breaks FastAPI 0.165 on every request (pinned 1.45.3, starlette pinned; 44/44 in a fresh venv, pip-audit clean); the blueprint wired URLs with `fromService host`, which is Render's private-network name (now explicit public URLs, and a hosted build fails loudly without `NEXT_PUBLIC_API_URL`); the API was rooted at `backend/` so it could not read `frontend/public/lessons` (now built from the repo root; `/api/health` reports `samples`, smoke check verifies it).

## Day 9 (5 Dec 2026)
- Done: point-and-ask (D-027): click any part of a diagram to ask about it; hover names the part; `focus` validated on the backend. 46 backend tests, 5 browser checks.
- Waiting on Slazz: the live benchmark with Gemini (`--doubts --judge --publish`) and the manual review sheet, then the Render deploy.
- First live benchmark (D-028): 10/10 lessons, 100% steps valid after repair, 20/20 doubts, judge 4.8/4.9/4.9; first step 22 s. Fixed in code the two mistakes behind every repair, moved the quiz after the lesson, added a narration/board check for tree inserts. 48 backend tests.
- Benchmark run 3 on the fixes: 99% steps valid first try (from 89% / 84%), judge 4.9 / 5.0 / 4.9, no value-drift complaints. Eval now separates rate-limiter queueing from model time.
- Manual review of the heap lesson (judge 5/5/5) found a wrong final heap, an insert into a tree on a hidden page, a duplicate arrow and an ambiguous formula. Fixed (D-029): worked example as answer key from a higher-thinking plan call, visible-page rule in the validator, duplicate-edge check, formula rule, more spacing and modest upscaling on the board.
- Repo polish: demo GIF and headline results at the top of the README, MIT license, beta badge. The Britannica-derived digestive figure is replaced by an original schematic figure (`playground/figure/make_figure.py`, same part keys); the playground demo that embedded the old strokes and the pre-DSL `samples/` folder are removed.

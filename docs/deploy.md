# Deploy

Brofessor is two services: a static site (the Next.js export in `frontend/out`) and the FastAPI backend. Both fit Render's free plan, and `render.yaml` sets them up together.

## Render (one click)
1. Get a Gemini API key: https://aistudio.google.com/apikey (free tier is enough for a demo).
2. Render dashboard → **New → Blueprint** → pick this repository. Render reads `render.yaml` and creates:
   - `brofessor-api` (Python web service built from the repo root, so it can read the sample lessons in `frontend/public/lessons`), health check `/api/health`
   - `brofessor` (static site, `frontend/`, built with `npm ci && npm run build`)
3. Render asks for three values:
   - `GEMINI_API_KEY`
   - `BROFESSOR_CORS` (on the API): the site's public origin, normally `https://brofessor.onrender.com`
   - `NEXT_PUBLIC_API_URL` (on the site): the API's public URL, normally `https://brofessor-api.onrender.com`

   Render names services `https://<name>.onrender.com`, adding a suffix if the name is taken. After the first deploy, compare with the real URLs in the dashboard; if one differs, fix the variable and redeploy that service (the site bakes the API URL in at build time). These are not wired automatically on purpose: Render's `fromService … property: host` is the private-network host name, which a browser cannot reach.

   Everything else is preset:
   | Setting | Value | Why |
   |---|---|---|
   | `BROFESSOR_UPLOADS` | `off` | no uploads on a public server until there are accounts (PRIVACY.md) |
   | `BROFESSOR_RATE_LIMIT` / `BROFESSOR_DOUBT_LIMIT` | 10 / 40 per IP per hour | protects the free Gemini quota |
   | `BROFESSOR_TRUST_PROXY` | `1` | rate limits see the real client IP (the entry Render's proxy appends; the client cannot fake it) |
4. Wait for both deploys, then run the smoke check from your machine:
   ```bash
   bash e2e/smoke.sh https://<your-site>.onrender.com https://<your-api>.onrender.com
   ```
   It checks health, that the API can read the sample lessons, that uploads are refused, CORS, the static routes, security headers, and one real streamed generation.

## Things to know on the free plan
- **The API sleeps after ~15 minutes idle.** The first request after that takes about a minute; the home page shows the backend as offline until it answers. Sample classes always work (they are static files).
- **The disk is temporary.** Cached lessons and audio are lost on every redeploy or restart. That is fine for a demo; for a real launch add a persistent disk or object storage.
- **Voices:** `edge` uses the free voice service behind Edge's Read Aloud. It is unofficial; for production use Sarvam, ElevenLabs or Gemini TTS (see `backend/README.md`).
- **Custom domain:** add it to the static site in Render, set `NEXT_PUBLIC_SITE_URL=https://your.domain` on the static site (share previews), and add the domain to `BROFESSOR_CORS` on the API.

## Live deployment
The public demo runs the API on Render (`brofessor-api`, from `render.yaml`) and the site on Vercel (root directory `frontend`, `NEXT_PUBLIC_API_URL=https://brofessor-api.onrender.com`), with `BROFESSOR_CORS` on the API set to the Vercel URL.

## Other hosts
- **Frontend on Vercel:** import the repo, root directory `frontend`, set `NEXT_PUBLIC_API_URL=https://<your-api>`. Add the Vercel URL to the API's `BROFESSOR_CORS`.
- **Backend anywhere with Python 3.12:** deploy the whole repo (the API needs `frontend/public/lessons`), `pip install -r backend/requirements.txt`, then `uvicorn app.main:app --host 0.0.0.0 --port $PORT` from `backend/`. `/api/health` must say `"samples": true`. Behind exactly one reverse proxy set `BROFESSOR_TRUST_PROXY=1`; otherwise leave it off.

## Before every launch
CI must be green (tests, `npm audit`, `pip-audit`, build, browser checks), then run `e2e/smoke.sh` against the live URLs.

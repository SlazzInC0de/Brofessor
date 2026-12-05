"""Settings from environment variables (or backend/.env). See .env.example."""
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

DEFAULT_MODELS = {
    # Check each provider's docs for current model names; override with BROFESSOR_MODEL.
    "openai": "gpt-4.1-mini",
    "gemini": "gemini-3.5-flash-lite",
    "replay": "replay",
}

PROVIDER = os.getenv("BROFESSOR_PROVIDER", "replay").lower()
MODEL = os.getenv("BROFESSOR_MODEL") or DEFAULT_MODELS.get(PROVIDER, "")
JUDGE_MODEL = os.getenv("BROFESSOR_JUDGE_MODEL") or MODEL
REPLAY_FILE = os.getenv("BROFESSOR_REPLAY", str(ROOT / "tests" / "fixtures" / "bst-replay.json"))
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
CORS_ORIGINS = [o if o.startswith(("http://", "https://")) else f"https://{o}"     # bare hosts (Render blueprint) are https
                for o in (x.strip().rstrip("/") for x in os.getenv("BROFESSOR_CORS", "http://localhost:3000").split(",")) if o]
DATA_DIR = Path(os.getenv("BROFESSOR_DATA", str(ROOT / "data")))
SAMPLES_DIR = Path(os.getenv("BROFESSOR_SAMPLES", str(ROOT.parent / "frontend" / "public" / "lessons")))
MAX_REPAIRS = int(os.getenv("BROFESSOR_MAX_REPAIRS", "2"))
RATE_LIMIT_PER_HOUR = int(os.getenv("BROFESSOR_RATE_LIMIT", "20"))
# Uploads (Phase 5) keep extracted text and figures on the server. Turn them off on a shared/public deployment
# until there are accounts; material and the lessons made from it are deleted after RETENTION_DAYS.
UPLOADS = os.getenv("BROFESSOR_UPLOADS", "on").lower() not in ("off", "0", "false", "no")
RETENTION_DAYS = float(os.getenv("BROFESSOR_RETENTION_DAYS", "7"))
# Behind one reverse proxy (Render, Fly, nginx): rate-limit by the right-most X-Forwarded-For entry, which the proxy
# appends itself. Never trust the left-most one: the client can write anything there.
TRUST_PROXY = os.getenv("BROFESSOR_TRUST_PROXY", "0") in ("1", "true", "on")
# thinking level for the planning call only (Gemini 3.x): it fixes the worked example every step follows
PLAN_THINKING = os.getenv("BROFESSOR_PLAN_THINKING", "medium")
DOUBTS_PER_HOUR = int(os.getenv("BROFESSOR_DOUBT_LIMIT", "60"))

# USD per 1M tokens, for cost estimates in the eval report (set to your model's prices)
PRICE_IN = float(os.getenv("BROFESSOR_PRICE_IN", "0"))
PRICE_OUT = float(os.getenv("BROFESSOR_PRICE_OUT", "0"))

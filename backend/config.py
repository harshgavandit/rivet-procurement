import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://rivet_app:rivet-app-local@127.0.0.1:55438/rivet")
BOOTSTRAP_URL = os.getenv("BOOTSTRAP_DATABASE_URL", "postgresql://rivet:rivet-local@127.0.0.1:55438/rivet")
APP_DB_PASSWORD = os.getenv("APP_DB_PASSWORD", "rivet-app-local")
OPENAI_KEY = os.getenv("OPENAI_API_KEY", "").strip()
MODEL = os.getenv("OPENAI_MODEL", "gpt-5.4-mini").strip()
EMBED_MODEL = "text-embedding-3-small"
EMBED_DIM = 256
MODE = os.getenv("AI_MODE", "auto").lower()
if MODE not in {"auto", "openai", "demo"}:
    raise ValueError("AI_MODE must be auto, openai or demo")
LIVE = MODE == "openai" or (MODE == "auto" and bool(OPENAI_KEY))
if LIVE and not OPENAI_KEY:
    raise ValueError("OPENAI_API_KEY is required in openai mode")

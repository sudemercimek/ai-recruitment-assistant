"""Settings and constants. Environment variables are read when a function is
called, so tests can change them easily."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

# Scoring weights (they add up to 100)
REQUIRED_WEIGHT = 60
EXPERIENCE_WEIGHT = 25
PREFERRED_WEIGHT = 15
EXPERIENCE_TARGET_YEARS = 2.0  # this many years gives the full experience score

SHORTLIST_SIZE = 5
RECOMMENDATION_COUNT = 2
QUESTION_COUNT = 10
MAX_CV_BYTES = 10 * 1024 * 1024
MAX_ANSWER_CHARS = 3000
SESSION_TTL_HOURS = 8


def database_url() -> str:
    value = os.getenv("DATABASE_URL", "").strip()
    if not value:
        raise RuntimeError("DATABASE_URL is not set.")
    # Hosting services often give "postgres://..."; we use the psycopg 3 driver.
    for prefix in ("postgres://", "postgresql://"):
        if value.startswith(prefix):
            return "postgresql+psycopg://" + value[len(prefix):]
    return value


def api_key() -> str:
    return os.getenv("API_KEY", "").strip()


def gemini_api_key() -> str:
    return os.getenv("GEMINI_API_KEY", "").strip()


def gemini_model() -> str:
    return os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")


def app_base_url() -> str:
    return (
        os.getenv("APP_BASE_URL")
        or os.getenv("RENDER_EXTERNAL_URL")
        or "http://localhost:8501"
    ).rstrip("/")

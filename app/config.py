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


def database_path() -> Path:
    return Path(os.getenv("DATABASE_PATH", ROOT / "data" / "app.db"))


def gemini_api_key() -> str:
    return os.getenv("GEMINI_API_KEY", "").strip()


def gemini_model() -> str:
    return os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")


def app_base_url() -> str:
    return os.getenv("APP_BASE_URL", "http://localhost:8501").rstrip("/")


def app_password() -> str:
    return os.getenv("APP_PASSWORD", "")

import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DOTENV_FILE = PROJECT_ROOT / ".env"


class GeminiRequestError(RuntimeError):
    """Safe, user-facing Gemini request failure without provider payloads."""


def get_gemini_api_key() -> str:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        load_dotenv(dotenv_path=DOTENV_FILE, override=False)
        api_key = os.getenv("GEMINI_API_KEY", "").strip()

    if not api_key:
        raise ValueError(
            "Gemini is not configured. Set GEMINI_API_KEY in the process "
            "environment or in the project-root .env file, then restart the app."
        )

    return api_key


def create_gemini_client():
    try:
        return genai.Client(api_key=get_gemini_api_key())
    except ValueError:
        raise
    except Exception as error:
        raise GeminiRequestError(
            "Gemini client initialization failed "
            f"({type(error).__name__}). Check the SDK configuration."
        ) from None


def generate_gemini_content(client, **kwargs):
    try:
        return client.models.generate_content(**kwargs)
    except Exception as error:
        raise GeminiRequestError(
            "Gemini request failed "
            f"({type(error).__name__}). Check network access, API configuration, "
            "model availability, and request quota, then retry."
        ) from None

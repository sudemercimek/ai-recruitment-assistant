"""One small wrapper around the Google Gemini API. All AI features use it."""
import httpx
from google import genai
from google.genai.errors import APIError
from google.genai import types
from pydantic import BaseModel, ValidationError

from app.config import gemini_api_key, gemini_model

MAX_ATTEMPTS = 2  # try again once if the answer has the wrong structure
REQUEST_TIMEOUT_MS = 60000


class GeminiError(Exception):
    """Raised when the AI service cannot give a usable answer."""


def generate_json(prompt: str, schema: type[BaseModel]) -> BaseModel:
    """Ask Gemini for JSON that matches `schema`, then validate it with Pydantic."""
    if not gemini_api_key():
        raise GeminiError("GEMINI_API_KEY is not set. Add it to your .env file.")

    client = genai.Client(
        api_key=gemini_api_key(),
        http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS),
    )
    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_json_schema=schema.model_json_schema(),
        temperature=0.2,
    )

    last_error = "unknown error"
    for _ in range(MAX_ATTEMPTS):
        try:
            response = client.models.generate_content(
                model=gemini_model(), contents=prompt, config=config
            )
        except (APIError, httpx.TimeoutException, httpx.TransportError, TimeoutError):
            raise GeminiError(
                "Gemini request failed. Check the API key, connection, or service availability."
            ) from None

        try:
            return schema.model_validate_json(response.text or "")
        except ValidationError:
            last_error = "the response did not match the expected structure"

    raise GeminiError(f"Gemini returned an invalid structure: {last_error}.")

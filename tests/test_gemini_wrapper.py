import pytest
import httpx
from google.genai.errors import APIError

from app import gemini
from app.models import QuestionSet


def test_missing_api_key_gives_clear_error(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with pytest.raises(gemini.GeminiError, match="GEMINI_API_KEY"):
        gemini.generate_json("hi", QuestionSet)


def test_invalid_structure_is_retried_then_fails(monkeypatch):
    calls = []
    client_options = []

    class FakeModels:
        def generate_content(self, **kwargs):
            calls.append(1)
            return type("Response", (), {"text": '{"questions": []}'})()

    class FakeClient:
        def __init__(self, api_key, http_options):
            client_options.append(http_options.timeout)
            self.models = FakeModels()

    monkeypatch.setattr(gemini.genai, "Client", FakeClient)
    with pytest.raises(gemini.GeminiError, match="invalid structure"):
        gemini.generate_json("hi", QuestionSet)
    assert len(calls) == gemini.MAX_ATTEMPTS
    assert client_options == [gemini.REQUEST_TIMEOUT_MS]


@pytest.mark.parametrize(
    "request_error",
    [
        httpx.TimeoutException("private prompt data"),
        APIError(503, {"error": {"message": "secret"}}),
    ],
)
def test_request_errors_are_safe_and_do_not_leak_details(monkeypatch, request_error):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    class FakeModels:
        def generate_content(self, **kwargs):
            raise request_error

    class FakeClient:
        def __init__(self, api_key, http_options):
            self.models = FakeModels()

    monkeypatch.setattr(gemini.genai, "Client", FakeClient)
    with pytest.raises(gemini.GeminiError) as error:
        gemini.generate_json("private prompt data", QuestionSet)
    assert "private prompt data" not in str(error.value)
    assert "secret" not in str(error.value)
    assert "test-key" not in str(error.value)

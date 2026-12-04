import pytest

from app import gemini
from app.models import QuestionSet


def test_missing_api_key_gives_clear_error(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with pytest.raises(gemini.GeminiError, match="GEMINI_API_KEY"):
        gemini.generate_json("hi", QuestionSet)


def test_invalid_structure_is_retried_then_fails(monkeypatch):
    calls = []

    class FakeModels:
        def generate_content(self, **kwargs):
            calls.append(1)
            return type("Response", (), {"text": '{"questions": []}'})()

    class FakeClient:
        def __init__(self, api_key):
            self.models = FakeModels()

    monkeypatch.setattr(gemini.genai, "Client", FakeClient)
    with pytest.raises(gemini.GeminiError, match="invalid structure"):
        gemini.generate_json("hi", QuestionSet)
    assert len(calls) == gemini.MAX_ATTEMPTS

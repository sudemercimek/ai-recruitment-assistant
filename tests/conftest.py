import pytest

from app.models import Candidate, Job


@pytest.fixture(autouse=True)
def temp_database(tmp_path, monkeypatch):
    """Every test uses its own empty SQLite file and no password."""
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")


@pytest.fixture
def job():
    return Job(
        title="Junior AI Engineer",
        required_skills=["Python", "SQL", "REST API", "LLM / Generative AI"],
        preferred_skills=["FastAPI", "Git/GitHub"],
    )


@pytest.fixture
def strong_candidate():
    return Candidate(
        full_name="Ada Strong",
        skills=["python", "SQL", "REST APIs", "LLMs", "FastAPI", "Git"],
        experience_years=2,
    )


@pytest.fixture
def weak_candidate():
    return Candidate(full_name="Bob Weak", skills=["API", "Excel"], experience_years=0)

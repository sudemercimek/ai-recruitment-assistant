"""Regression tests for privacy, deploy settings and the HR review."""
import json

import pytest

from app import repository
from app.config import database_url
from app.models import Interview, InterviewQuestion
from app.privacy import sanitize_data, sanitize_text


def test_work_periods_are_not_treated_as_phone_numbers():
    text = "Data Intern 01.2021 - 03.2023"
    assert sanitize_text(text) == text
    assert "555" not in sanitize_text("+90 555 123 45 67")


def test_url_removal_keeps_data_structure():
    safe = sanitize_data({"projects": ["see https://github.com/a/b"], "years": 2.0})
    assert json.loads(json.dumps(safe)) == {"projects": ["see [REDACTED]"], "years": 2.0}


def test_turkish_personal_details_are_removed():
    safe = sanitize_text(
        "Ad Soyad: Ali Veli\nDoğum Tarihi: 01.02.2000\nOrta Doğu Teknik Üniversitesi"
    )
    assert "Ali" not in safe and "2000" not in safe and "Teknik" not in safe


def test_hosting_database_url_uses_psycopg(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@host/db")
    assert database_url() == "postgresql+psycopg://u:p@host/db"


def test_hr_review_is_saved_separately(job, strong_candidate):
    repository.save_job(job)
    repository.save_candidate(strong_candidate)
    interview = repository.save_interview(Interview(
        job_id=job.id,
        candidate_id=strong_candidate.id,
        questions=[InterviewQuestion(question="q", related_skill="s", reason="r")],
    ))
    with pytest.raises(ValueError):
        repository.save_hr_review(interview.id, 80, "too early")
    interview.status = "submitted"
    repository.save_interview(interview)
    repository.save_hr_review(interview.id, 80, " good ")
    saved = repository.get_interview(job.id, strong_candidate.id)
    assert (saved.hr_score, saved.hr_notes, saved.evaluation) == (80, "good", None)

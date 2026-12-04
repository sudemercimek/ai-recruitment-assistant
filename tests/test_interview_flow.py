"""The whole interview flow with a fake Gemini (no internet needed)."""
from datetime import date, timedelta

import pytest

from app import evaluation, gemini, interview as flow, repository
from app.models import Evaluation, InterviewQuestion, QuestionScore, QuestionSet


def fake_generate_json(prompt, schema):
    if schema is QuestionSet:
        return QuestionSet(questions=[
            InterviewQuestion(question=f"Question {i}?", related_skill="Python", reason="test")
            for i in range(1, 11)
        ])
    return Evaluation(
        question_scores=[
            QuestionScore(question_number=i, score=3, explanation="Good") for i in range(1, 11)
        ],
        strengths=["Clear"], weaknesses=["Few examples"], overall_comment="Solid.",
    )


@pytest.fixture
def prepared(monkeypatch, job, strong_candidate):
    monkeypatch.setattr(gemini, "generate_json", fake_generate_json)
    repository.save_job(job)
    repository.save_candidate(strong_candidate)
    return job, strong_candidate


def test_generates_ten_questions(prepared):
    job, candidate = prepared
    interview = flow.generate_questions(candidate, job)
    assert len(interview.questions) == 10
    assert repository.get_interview(job.id, candidate.id) is not None


def test_prompt_does_not_contain_email(monkeypatch, job):
    from app.models import Candidate
    prompts = []
    monkeypatch.setattr(gemini, "generate_json", lambda p, s: prompts.append(p) or fake_generate_json(p, s))
    candidate = Candidate(full_name="Eve", email="secret@example.com", skills=["Python"])
    repository.save_candidate(candidate)
    flow.generate_questions(candidate, job)
    assert "secret@example.com" not in prompts[0]


def test_token_is_stored_as_hash_only(prepared):
    job, candidate = prepared
    interview = flow.generate_questions(candidate, job)
    token = flow.create_invitation(interview, date.today() + timedelta(days=3))
    saved = repository.get_interview(job.id, candidate.id)
    assert token not in saved.model_dump_json()
    assert saved.token_hash and saved.status == "invited"
    assert flow.find_interview_by_token(token).id == interview.id
    assert flow.find_interview_by_token("wrong") is None


def test_expired_link_is_rejected(prepared):
    job, candidate = prepared
    interview = flow.generate_questions(candidate, job)
    flow.create_invitation(interview, date.today())
    interview.deadline = date.today() - timedelta(days=1)
    assert "expired" in flow.check_invitation(interview)


def test_answers_can_be_submitted_only_once(prepared):
    job, candidate = prepared
    interview = flow.generate_questions(candidate, job)
    flow.create_invitation(interview, date.today() + timedelta(days=1))
    flow.submit_answers(interview, ["answer"] * 10)
    with pytest.raises(ValueError, match="already submitted"):
        flow.submit_answers(interview, ["again"] * 10)


def test_incomplete_or_long_answers_are_rejected(prepared):
    job, candidate = prepared
    interview = flow.generate_questions(candidate, job)
    flow.create_invitation(interview, date.today() + timedelta(days=1))
    with pytest.raises(ValueError, match="all 10"):
        flow.submit_answers(interview, ["a"] * 9)
    with pytest.raises(ValueError, match="all 10"):
        flow.submit_answers(interview, ["a"] * 9 + ["  "])
    with pytest.raises(ValueError, match="at most"):
        flow.submit_answers(interview, ["a" * 5000] * 10)


def test_cannot_evaluate_before_submission(prepared):
    job, candidate = prepared
    interview = flow.generate_questions(candidate, job)
    with pytest.raises(ValueError, match="not submitted"):
        evaluation.evaluate_interview(candidate, job, interview)


def test_evaluation_and_top_two_recommendations(monkeypatch, job):
    from app.models import Candidate
    monkeypatch.setattr(gemini, "generate_json", fake_generate_json)
    repository.save_job(job)
    for index, name in enumerate(["A", "B", "C"]):
        candidate = Candidate(full_name=name, skills=["Python"])
        repository.save_candidate(candidate)
        interview = flow.generate_questions(candidate, job)
        flow.create_invitation(interview, date.today() + timedelta(days=1))
        flow.submit_answers(interview, ["answer"] * 10)
        evaluation.evaluate_interview(candidate, job, interview)
    top = evaluation.recommend(job.id)
    assert len(top) == 2
    assert [item.rank for item in top] == [1, 2]
    assert top[0].interview.evaluation.percent == 75.0


def test_evaluation_model_rejects_duplicate_question_numbers():
    scores = [QuestionScore(question_number=1, score=2, explanation="x") for _ in range(10)]
    with pytest.raises(ValueError):
        Evaluation(question_scores=scores)

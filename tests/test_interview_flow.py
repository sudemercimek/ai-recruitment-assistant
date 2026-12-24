"""The whole interview flow with a fake Gemini (no internet needed)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from app import auth, evaluation, gemini, hr_service, interview as flow, repository
from app.database import session_scope
from app.models import Evaluation, InterviewQuestion, QuestionScore, QuestionSet
from app.orm_models import Invitation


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
    repository.save_job(job)
    repository.save_candidate(candidate)
    flow.generate_questions(candidate, job)
    assert "secret@example.com" not in prompts[0]


def test_question_prompt_redacts_candidate_name_and_cv_identifiers(monkeypatch, job):
    from app.models import Candidate

    prompts = []
    monkeypatch.setattr(
        gemini,
        "generate_json",
        lambda prompt, schema: prompts.append(prompt) or fake_generate_json(prompt, schema),
    )
    candidate = Candidate(
        full_name="Jordan Lee",
        email="jordan@example.com",
        skills=["Python"],
        cv_text=(
            "Jordan Lee — Senior Data Engineer | jordan@example.com | +1 415 555 0198\n"
            "123 Main Street, London\nKadıköy, İstanbul\n"
            "Atatürk Mahallesi, İstanbul\n"
            "Worked at Acme Inc as a Python developer."
        ),
    )
    repository.save_job(job)
    repository.save_candidate(candidate)

    flow.generate_questions(candidate, job)

    assert "Jordan Lee" not in prompts[0]
    assert "jordan@example.com" not in prompts[0]
    assert "415 555 0198" not in prompts[0]
    assert "123 Main Street" not in prompts[0]
    assert "Kadıköy, İstanbul" not in prompts[0]
    assert "Atatürk Mahallesi" not in prompts[0]
    assert "Acme Inc" not in prompts[0]
    assert "Python developer" in prompts[0]
    saved_candidate = repository.get_candidate(candidate.id)
    assert saved_candidate.cv_text == candidate.cv_text


def test_question_generation_stops_when_sanitization_fails(monkeypatch, job):
    from app import interview as interview_module
    from app.models import Candidate

    monkeypatch.setattr(
        interview_module,
        "sanitize_cv_text",
        lambda *args: (_ for _ in ()).throw(
            ValueError("Could not safely prepare the CV for AI processing.")
        ),
    )
    monkeypatch.setattr(
        gemini,
        "generate_json",
        lambda *args: pytest.fail("Gemini must not receive unsanitized prompt data."),
    )
    with pytest.raises(ValueError, match="safely prepare"):
        flow.generate_questions(Candidate(full_name="Jordan Lee", skills=["Python"]), job)


def test_token_is_stored_as_hash_only(prepared):
    job, candidate = prepared
    interview = flow.generate_questions(candidate, job)
    before_creation = datetime.now(timezone.utc)
    token = flow.create_invitation(interview)
    after_creation = datetime.now(timezone.utc)
    saved = repository.get_interview(job.id, candidate.id)
    expires_at = saved.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    assert token not in saved.model_dump_json()
    assert saved.token_hash and saved.status == "invited"
    assert flow.find_interview_by_token(token).id == interview.id
    assert flow.find_interview_by_token("wrong") is None
    assert before_creation + timedelta(hours=48) <= expires_at
    assert expires_at <= after_creation + timedelta(hours=48)
    with pytest.raises(ValueError, match="not valid"):
        flow.save_draft_answer("wrong", 0, "answer")


def test_expired_link_is_rejected(prepared):
    job, candidate = prepared
    interview = flow.generate_questions(candidate, job)
    token = flow.create_invitation(interview)
    with session_scope() as session:
        invitation = session.get(Invitation, interview.id)
        invitation.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert flow.find_interview_by_token(token) is None
    with pytest.raises(ValueError, match="expired"):
        flow.save_draft_answer(token, 0, "answer")
    with pytest.raises(ValueError, match="expired"):
        flow.submit_answers(token)


def test_revoked_link_is_rejected(prepared):
    job, candidate = prepared
    interview = flow.generate_questions(candidate, job)
    token = flow.create_invitation(interview)
    assert flow.revoke_invitation(interview.id)
    assert flow.find_interview_by_token(token) is None
    with pytest.raises(ValueError, match="revoked"):
        flow.save_draft_answer(token, 0, "answer")


def test_reissuing_invitation_invalidates_the_old_token(prepared):
    job, candidate = prepared
    interview = flow.generate_questions(candidate, job)
    old_token = flow.create_invitation(interview)
    current_interview = repository.get_interview(job.id, candidate.id)

    new_token = flow.create_invitation(current_interview)

    assert flow.find_interview_by_token(old_token) is None
    assert flow.find_interview_by_token(new_token).id == interview.id


def _save_all_draft_answers(token):
    for question_index in range(10):
        flow.save_draft_answer(token, question_index, "answer")


def test_draft_answers_persist_and_submit_only_once(prepared, create_user):
    job, candidate = prepared
    create_user("hr-reviewer", "hr")
    hr_token = auth.authenticate("hr-reviewer", "Test-only-Password-42!")
    interview = flow.generate_questions(candidate, job)
    token = flow.create_invitation(interview)

    flow.save_draft_answer(token, 0, "saved draft")
    reopened = flow.find_interview_by_token(token)
    assert reopened.draft_answers[0] == "saved draft"

    _save_all_draft_answers(token)
    flow.submit_answers(token)
    submitted = repository.get_interview(job.id, candidate.id)
    assert submitted.status == "submitted"
    assert submitted.answers == ["answer"] * 10
    assert submitted.draft_answers == []
    assert flow.find_interview_by_token(token) is None
    hr_view = hr_service.get_interview(hr_token, job.id, candidate.id)
    assert hr_view.status == "submitted"
    assert hr_view.answers == ["answer"] * 10
    with pytest.raises(ValueError):
        flow.save_draft_answer(token, 0, "changed")
    with pytest.raises(ValueError):
        flow.submit_answers(token)


def test_incomplete_or_long_answers_are_rejected(prepared):
    job, candidate = prepared
    interview = flow.generate_questions(candidate, job)
    token = flow.create_invitation(interview)
    _save_all_draft_answers(token)
    flow.save_draft_answer(token, 0, "  ")
    with pytest.raises(ValueError, match="all 10 questions"):
        flow.submit_answers(token)
    with pytest.raises(ValueError, match="at most"):
        flow.save_draft_answer(token, 0, "a" * 5000)


def test_concurrent_submission_completes_interview_once(prepared):
    job, candidate = prepared
    interview = flow.generate_questions(candidate, job)
    token = flow.create_invitation(interview)
    _save_all_draft_answers(token)

    def submit():
        try:
            flow.submit_answers(token)
            return "submitted"
        except ValueError:
            return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _index: submit(), range(2)))

    assert results.count("submitted") == 1
    assert results.count("rejected") == 1
    assert repository.get_interview(job.id, candidate.id).status == "submitted"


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
        token = flow.create_invitation(interview)
        _save_all_draft_answers(token)
        flow.submit_answers(token)
        submitted_interview = repository.get_interview(job.id, candidate.id)
        evaluation.evaluate_interview(candidate, job, submitted_interview)
    top = evaluation.recommend(job.id)
    assert len(top) == 2
    assert [item.rank for item in top] == [1, 2]
    assert top[0].interview.evaluation.percent == 75.0


def test_evaluation_prompt_redacts_candidate_answer_identifiers(monkeypatch, job):
    from app.models import Candidate, Interview

    prompts = []
    monkeypatch.setattr(
        gemini, "generate_json", lambda prompt, schema: prompts.append(prompt) or fake_generate_json(prompt, schema)
    )
    candidate = Candidate(
        full_name="Jordan Lee",
        email="jordan@example.com",
        skills=["Python"],
    )
    repository.save_job(job)
    repository.save_candidate(candidate)
    interview = Interview(
        job_id=job.id,
        candidate_id=candidate.id,
        questions=[
            InterviewQuestion(question=f"Question {i}?", related_skill="Python", reason="test")
            for i in range(1, 11)
        ],
        status="submitted",
        answers=[
            "I built a Python API. My email is jordan@example.com and my phone is 415-555-0198."
        ] * 10,
    )

    evaluation.evaluate_interview(candidate, job, interview)

    assert "jordan@example.com" not in prompts[0]
    assert "415-555-0198" not in prompts[0]
    assert "Python" in prompts[0]
    stored = repository.get_interview(job.id, candidate.id)
    assert stored.answers == interview.answers


def test_evaluation_stops_when_sanitization_fails(monkeypatch, job):
    from app import evaluation as evaluation_module
    from app.models import Candidate, Interview

    monkeypatch.setattr(
        evaluation_module,
        "sanitize_text",
        lambda *args: (_ for _ in ()).throw(
            ValueError("Could not safely prepare text.")
        ),
    )
    monkeypatch.setattr(
        gemini,
        "generate_json",
        lambda *args: pytest.fail("Gemini must not receive unsanitized answers."),
    )
    candidate = Candidate(full_name="Jordan Lee", skills=["Python"])
    interview = Interview(
        job_id=job.id,
        candidate_id=candidate.id,
        questions=[
            InterviewQuestion(question=f"Question {i}?", related_skill="Python", reason="test")
            for i in range(1, 11)
        ],
        status="submitted",
        answers=["private answer"] * 10,
    )

    with pytest.raises(ValueError, match="safely prepare"):
        evaluation_module.evaluate_interview(candidate, job, interview)


def test_evaluation_model_rejects_duplicate_question_numbers():
    scores = [QuestionScore(question_number=1, score=2, explanation="x") for _ in range(10)]
    with pytest.raises(ValueError):
        Evaluation(question_scores=scores)

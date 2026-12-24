"""Open the real Streamlit app in a test runner and click through the pages."""

import pytest
from streamlit.testing.v1 import AppTest

from app import repository
from app.config import MAX_CV_BYTES, ROOT
from app.interview import create_invitation
from app.models import Candidate, Evaluation, Interview, InterviewQuestion, QuestionScore

APP = ROOT / "streamlit_app.py"


def open_app(username: str | None = None, password: str | None = None) -> AppTest:
    app = AppTest.from_file(str(APP), default_timeout=30).run()
    if username is not None:
        app.text_input[0].set_value(username)
        app.text_input[1].set_value(password)
        app.button[0].click().run()
    return app


def go_to(at: AppTest, page: str) -> AppTest:
    at.sidebar.radio[0].set_value(page).run()
    return at


def test_dashboard_loads_and_offers_sample_data(create_user):
    create_user("test-admin", "admin")
    at = open_app("test-admin", "Test-only-Password-42!")
    assert not at.exception
    assert at.title[0].value == "Dashboard"
    assert at.button[0].label == "Load sample data"


def test_all_pages_open_with_sample_data(create_user):
    create_user("test-admin", "admin")
    repository.load_sample_data()
    at = open_app("test-admin", "Test-only-Password-42!")
    for page in ["Dashboard", "Jobs", "Candidates", "Ranking", "Interviews", "Recommendations", "HR Users"]:
        go_to(at, page)
        assert not at.exception, page
        assert at.title[0].value == page


def test_streamlit_upload_rejects_large_file_before_getvalue(monkeypatch):
    from ui import candidates

    class OversizedFile:
        name = "large.txt"
        size = MAX_CV_BYTES + 1

        def getvalue(self):
            pytest.fail("The upload must be rejected before getvalue().")

    uploader_options = {}
    errors = []
    monkeypatch.setattr(candidates.st, "caption", lambda *args, **kwargs: None)
    monkeypatch.setattr(candidates.st, "info", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        candidates.st,
        "file_uploader",
        lambda *args, **kwargs: uploader_options.update(kwargs) or OversizedFile(),
    )
    monkeypatch.setattr(candidates.st, "button", lambda *args, **kwargs: True)
    monkeypatch.setattr(candidates.st, "error", errors.append)

    candidates.upload_tab(None)

    assert uploader_options["max_upload_size"] == 10
    assert errors == ["The file is larger than 10 MB."]


def test_ranking_page_shows_table(create_user):
    create_user("test-admin", "admin")
    repository.load_sample_data()
    at = go_to(open_app("test-admin", "Test-only-Password-42!"), "Ranking")
    assert len(at.dataframe) == 1


def test_candidate_delete_requires_confirmation_and_cancel_keeps_candidate(
    create_user, strong_candidate
):
    create_user("test-admin", "admin")
    repository.save_candidate(strong_candidate)
    at = go_to(open_app("test-admin", "Test-only-Password-42!"), "Candidates")

    next(button for button in at.button if button.label == "Delete").click().run()
    assert any(button.label == "Confirm delete" for button in at.button)
    assert repository.get_candidate(strong_candidate.id) is not None

    next(button for button in at.button if button.label == "Cancel").click().run()
    assert repository.get_candidate(strong_candidate.id) is not None
    assert not any(button.label == "Confirm delete" for button in at.button)

    next(button for button in at.button if button.label == "Delete").click().run()
    next(button for button in at.button if button.label == "Confirm delete").click().run()

    assert repository.get_candidate(strong_candidate.id) is None
    assert "0 candidate(s)" in [caption.value for caption in at.caption]
    assert not at.exception


def _save_evaluated_interview(job, name: str, answer_score: int, match_score: float) -> None:
    candidate = Candidate(full_name=name, skills=["Python"], experience_years=3)
    repository.save_candidate(candidate)
    questions = [
        InterviewQuestion(question=f"Question {number}", related_skill="Python", reason="test")
        for number in range(1, 11)
    ]
    evaluation = Evaluation(
        question_scores=[
            QuestionScore(
                question_number=number,
                score=answer_score,
                explanation="Evidence from the answer.",
            )
            for number in range(1, 11)
        ],
        overall_comment="Consistent interview evidence.",
    )
    repository.save_interview(
        Interview(
            job_id=job.id,
            candidate_id=candidate.id,
            questions=questions,
            answers=["A concise answer." for _ in questions],
            status="evaluated",
            evaluation=evaluation,
            match_score=match_score,
        )
    )


def test_recommendations_page_shows_top_two_in_score_order(create_user, job):
    create_user("test-admin", "admin")
    repository.save_job(job)
    _save_evaluated_interview(job, "Top Interview Score", 4, 72)
    _save_evaluated_interview(job, "Second Interview Score", 3, 91)
    _save_evaluated_interview(job, "Third Interview Score", 2, 99)

    at = go_to(open_app("test-admin", "Test-only-Password-42!"), "Recommendations")
    ranked_names = [
        heading.value
        for heading in at.subheader
        if heading.value.startswith("#")
    ]

    assert ranked_names[:2] == [
        "#1 · Top Interview Score",
        "#2 · Second Interview Score",
    ]
    assert "All evaluated interviews" in [heading.value for heading in at.subheader]
    assert not at.exception


def test_recommendations_page_shows_empty_state(create_user, job):
    create_user("test-admin", "admin")
    repository.save_job(job)

    at = go_to(open_app("test-admin", "Test-only-Password-42!"), "Recommendations")

    assert any(
        "No evaluated interviews for this job yet" in item.value for item in at.info
    )
    assert not at.exception


def test_login_is_required_before_hr_pages():
    at = open_app()
    assert at.text_input[0].label == "Username"
    assert not at.sidebar.radio


def test_hr_cannot_see_admin_user_management_page(create_user):
    create_user("test-hr", "hr")
    at = open_app("test-hr", "Test-only-Password-42!")
    assert "HR Users" not in at.sidebar.radio[0].options


def test_invalid_token_shows_error():
    at = AppTest.from_file(str(APP), default_timeout=30)
    at.query_params["token"] = "not-a-real-token"
    at.run()
    assert at.error[0].value == "This link is not valid."


def test_candidate_portal_shows_one_question_and_saves_progress(job, strong_candidate):
    from app.models import Interview, InterviewQuestion
    from app.interview import find_interview_by_token

    repository.save_job(job)
    repository.save_candidate(strong_candidate)
    interview = Interview(
        job_id=job.id, candidate_id=strong_candidate.id,
        questions=[InterviewQuestion(question=f"Q{i}", related_skill="Python", reason="r") for i in range(10)],
    )
    repository.save_interview(interview)
    token = create_invitation(interview)
    at = AppTest.from_file(str(APP), default_timeout=30)
    at.query_params["token"] = token
    at.run()
    assert not at.exception
    assert len(at.text_area) == 1
    assert "Question 1 of 10" in [caption.value for caption in at.caption]
    assert not at.sidebar.radio  # candidates never see the HR menu

    at.text_area[0].set_value("Persisted answer").run()
    assert find_interview_by_token(token).draft_answers[0] == "Persisted answer"

    reopened = AppTest.from_file(str(APP), default_timeout=30)
    reopened.query_params["token"] = token
    reopened.run()
    assert reopened.text_area[0].value == "Persisted answer"

    next(button for button in at.button if button.label == "Next").click().run()
    assert "Question 2 of 10" in [caption.value for caption in at.caption]
    next(button for button in at.button if button.label == "Previous").click().run()
    assert at.text_area[0].value == "Persisted answer"

    for question_index in range(10):
        at.text_area[0].set_value(f"Answer {question_index + 1}").run()
        button_label = "Review answers" if question_index == 9 else "Next"
        next(button for button in at.button if button.label == button_label).click().run()

    assert any(button.label == "Submit interview" for button in at.button)
    next(
        button for button in at.button if button.label == "Submit interview"
    ).click().run()
    submitted = repository.get_interview(job.id, strong_candidate.id)
    assert submitted.status == "submitted"
    assert at.success[0].value.startswith("Your answers")
    assert submitted.answers == [f"Answer {index + 1}" for index in range(10)]

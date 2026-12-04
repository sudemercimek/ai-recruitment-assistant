"""Open the real Streamlit app in a test runner and click through the pages."""
from datetime import date, timedelta

from streamlit.testing.v1 import AppTest

from app import repository
from app.config import ROOT
from app.interview import create_invitation

APP = ROOT / "streamlit_app.py"


def open_app() -> AppTest:
    return AppTest.from_file(str(APP), default_timeout=30).run()


def go_to(at: AppTest, page: str) -> AppTest:
    at.sidebar.radio[0].set_value(page).run()
    return at


def test_dashboard_loads_and_offers_sample_data():
    at = open_app()
    assert not at.exception
    assert at.title[0].value == "Dashboard"
    assert at.button[0].label == "Load sample data"


def test_all_pages_open_with_sample_data():
    repository.load_sample_data()
    at = open_app()
    for page in ["Dashboard", "Jobs", "Candidates", "Ranking", "Interviews", "Recommendations"]:
        go_to(at, page)
        assert not at.exception, page
        assert at.title[0].value == page


def test_ranking_page_shows_table():
    repository.load_sample_data()
    at = go_to(open_app(), "Ranking")
    assert len(at.dataframe) == 1


def test_password_blocks_hr_pages(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "secret")
    at = open_app()
    assert at.text_input[0].label == "HR password"
    assert not at.sidebar.radio


def test_invalid_token_shows_error():
    at = AppTest.from_file(str(APP), default_timeout=30)
    at.query_params["token"] = "not-a-real-token"
    at.run()
    assert at.error[0].value == "This link is not valid."


def test_candidate_portal_with_valid_token_shows_ten_questions(job, strong_candidate):
    from app.models import Interview, InterviewQuestion
    repository.save_job(job)
    repository.save_candidate(strong_candidate)
    interview = Interview(
        job_id=job.id, candidate_id=strong_candidate.id,
        questions=[InterviewQuestion(question=f"Q{i}", related_skill="Python", reason="r") for i in range(10)],
    )
    token = create_invitation(interview, date.today() + timedelta(days=2))
    at = AppTest.from_file(str(APP), default_timeout=30)
    at.query_params["token"] = token
    at.run()
    assert not at.exception
    assert len(at.text_area) == 10
    assert not at.sidebar.radio  # candidates never see the HR menu

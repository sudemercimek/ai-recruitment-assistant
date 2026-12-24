"""Small helpers shared by the pages."""
from datetime import datetime, timezone

import streamlit as st

from app import hr_service
from app.gemini import GeminiError


def session_token() -> str | None:
    return st.session_state.get("session_token")


def split_lines(text: str) -> list[str]:
    """Split text by new lines or commas and remove empty items."""
    items = text.replace(",", "\n").splitlines()
    return [item.strip() for item in items if item.strip()]


def run_ai(label: str, function, *args):
    """Run an AI call with a spinner. Show a friendly error instead of crashing."""
    try:
        with st.spinner(label):
            return function(*args)
    except (GeminiError, ValueError) as error:
        st.error(str(error))
        return None


def select_job(jobs, key: str):
    """Selectbox for jobs. Returns the chosen job or None."""
    if not jobs:
        st.info("Create an active job first (Jobs page).")
        return None
    labels = {job.id: job.title for job in jobs}
    job_id = st.selectbox("Job", list(labels), format_func=labels.get, key=key)
    return next(job for job in jobs if job.id == job_id)


def interview_status(interview) -> str:
    """Return a readable status from the interview and invitation records."""
    if interview is None:
        return "New"
    if interview.status == "questions_generated":
        return "Questions ready"
    if interview.status == "submitted":
        return "Completed"
    if interview.status == "evaluated":
        return "Evaluated"
    if interview.invitation_revoked_at is not None:
        return "Revoked"
    if interview.expires_at is not None:
        expires_at = interview.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            return "Expired"
    return "Pending"


def hr_review_form(interview) -> None:
    """HR's own score and notes, never filled from the AI result."""
    with st.form(f"hr_review_{interview.id}"):
        st.markdown("**HR review**")
        score = st.number_input(
            "HR score (0-100)", 0, 100, value=interview.hr_score, step=1
        )
        notes = st.text_area("HR notes", value=interview.hr_notes, max_chars=3000)
        if st.form_submit_button("Save HR review"):
            try:
                hr_service.save_hr_review(session_token(), interview.id, score, notes)
            except ValueError as error:
                st.error(str(error))
            else:
                st.success("HR review saved.")


STATUS_COLORS = {
    "Pending": "orange",
    "Completed": "blue",
    "Evaluated": "green",
    "Expired": "red",
    "Revoked": "red",
}

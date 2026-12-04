"""Small helpers shared by the pages."""
import streamlit as st

from app.gemini import GeminiError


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

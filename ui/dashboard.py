"""HR overview built from the current jobs, candidates, and interviews."""
import streamlit as st

from app import hr_service
from ui.helpers import interview_status, session_token


def render() -> None:
    st.title("Dashboard")
    st.caption("A clear view of your hiring work. Final decisions stay with people.")

    token = session_token()
    jobs = hr_service.list_jobs(token)
    candidates = hr_service.list_candidates(token)
    interviews = hr_service.list_interviews(token)

    active_jobs = sum(job.active for job in jobs)
    pending = sum(interview_status(item) == "Pending" for item in interviews)
    completed = sum(
        item.status in {"submitted", "evaluated"} for item in interviews
    )

    metric_columns = st.columns(4)
    metric_columns[0].metric("Total candidates", len(candidates))
    metric_columns[1].metric("Active jobs", active_jobs)
    metric_columns[2].metric("Pending interviews", pending)
    metric_columns[3].metric("Completed interviews", completed)

    if not jobs and not candidates:
        with st.container(border=True):
            st.write("The database is empty. Load synthetic demo data to try the app.")
            if st.button("Load sample data", type="primary"):
                hr_service.load_sample_data(token)
                st.rerun()

    candidate_ids_with_interviews = {item.candidate_id for item in interviews}
    stages = [
        ("New", sum(item.id not in candidate_ids_with_interviews for item in candidates)),
        (
            "Questions ready",
            sum(item.status == "questions_generated" for item in interviews),
        ),
        ("Invited", pending),
        ("Completed", sum(item.status == "submitted" for item in interviews)),
        (
            "Evaluated",
            sum(item.status == "evaluated" for item in interviews),
        ),
    ]
    largest_stage = max((count for _, count in stages), default=0)

    pipeline_col, pending_col = st.columns([1.1, 1])
    with pipeline_col, st.container(border=True):
        st.subheader("Candidate pipeline")
        st.caption("Where candidates are in the interview process")
        if not candidates:
            st.info("No candidates yet. Add candidates to start the pipeline.")
        else:
            for label, count in stages:
                label_col, bar_col, count_col = st.columns([1.2, 3, 0.35])
                label_col.write(label)
                bar_col.progress(count / largest_stage if largest_stage else 0)
                count_col.write(str(count))

    active_invitations = [
        item for item in interviews if interview_status(item) == "Pending"
    ]
    candidate_names = {candidate.id: candidate.full_name for candidate in candidates}
    job_names = {job.id: job.title for job in jobs}
    with pending_col, st.container(border=True):
        st.subheader("Pending interview invitations")
        st.caption("Links that are still waiting for answers.")
        if not active_invitations:
            st.info("No active invitations are waiting for a response.")
        for interview in active_invitations[:4]:
            st.markdown(
                f"**{candidate_names.get(interview.candidate_id, 'Candidate')}**"
            )
            st.caption(
                f"{job_names.get(interview.job_id, 'Job')} · "
                f"Link expires {interview.expires_at or 'not available'}"
            )

    st.caption(
        "Candidate matching uses transparent rules. AI interview grades are a "
        "review aid; HR owns the final decision."
    )

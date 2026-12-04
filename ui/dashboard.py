import streamlit as st

from app import repository


def render() -> None:
    st.title("Dashboard")
    st.caption("A decision-support tool for HR. Final hiring decisions stay with people.")

    jobs = repository.list_jobs()
    candidates = repository.list_candidates()
    interviews = repository.list_interviews()

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Active jobs", sum(job.active for job in jobs))
    col2.metric("Candidates", len(candidates))
    waiting = sum(i.status in ("invited", "submitted") for i in interviews)
    col3.metric("Interviews in progress", waiting)
    col4.metric("Evaluated", sum(i.status == "evaluated" for i in interviews))

    if not jobs and not candidates:
        with st.container(border=True):
            st.write("The database is empty. Load synthetic demo data to try the app.")
            if st.button("Load sample data", type="primary"):
                repository.load_sample_data()
                st.rerun()

    with st.container(border=True):
        st.subheader("How it works")
        st.markdown(
            "1. **Jobs**: create a job with required and preferred skills.\n"
            "2. **Candidates**: upload a CV, review the extracted profile, save it.\n"
            "3. **Ranking**: candidates are scored by rules (no AI) and the top 5 are shortlisted.\n"
            "4. **Interviews**: generate 10 questions and send a one-time link.\n"
            "5. **Recommendations**: AI grades the answers (0-4) and shows the top 2.\n"
            "6. **Human review**: HR makes the final decision."
        )
    st.warning(
        "CV text is sent to Google Gemini. Use synthetic or consented data only. "
        "AI output can be wrong and must be reviewed by a person."
    )

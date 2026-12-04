import pandas as pd
import streamlit as st

from app import repository
from app.config import SHORTLIST_SIZE
from app.retrieval import find_evidence
from app.scoring import rank_candidates
from ui.helpers import select_job


def render() -> None:
    st.title("Ranking")
    st.caption("Scores come from fixed rules (no AI): required 60, experience 25, preferred 15.")

    job = select_job(repository.list_jobs(active_only=True), "ranking_job")
    candidates = repository.list_candidates()
    if job is None:
        return
    if not candidates:
        st.info("No candidates yet. Add some on the Candidates page.")
        return

    ranked = rank_candidates(candidates, job)
    table = pd.DataFrame(
        {
            "Rank": position,
            "Shortlist": "Yes" if position <= SHORTLIST_SIZE else "",
            "Candidate": candidate.full_name,
            "Total": result.total,
            "Required (60)": result.required_points,
            "Experience (25)": result.experience_points,
            "Preferred (15)": result.preferred_points,
        }
        for position, (candidate, result) in enumerate(ranked, start=1)
    )
    st.dataframe(
        table,
        hide_index=True,
        use_container_width=True,
        column_config={
            "Total": st.column_config.ProgressColumn(
                "Total", min_value=0, max_value=100, format="%.1f"
            )
        },
    )

    st.subheader("Why this score?")
    names = {candidate.id: candidate.full_name for candidate, _ in ranked}
    chosen_id = st.selectbox("Candidate", list(names), format_func=names.get)
    candidate, result = next((c, r) for c, r in ranked if c.id == chosen_id)

    left, right = st.columns(2)
    with left, st.container(border=True):
        st.markdown("**Required skills**")
        for skill in result.matched_required:
            st.write(f"✅ {skill}")
        for skill in result.missing_required:
            st.write(f"❌ {skill}")
    with right, st.container(border=True):
        st.markdown("**Preferred skills**")
        for skill in result.matched_preferred:
            st.write(f"✅ {skill}")
        for skill in result.missing_preferred:
            st.write(f"➖ {skill}")

    if candidate.cv_text:
        evidence = find_evidence(candidate.cv_text, job.required_skills)
        with st.expander("CV lines related to the required skills (keyword search)"):
            if not evidence:
                st.write("No related lines found.")
            for skill, chunk in evidence.items():
                st.markdown(f"**{skill}**")
                st.caption(chunk)

"""Explainable, rules-based candidate ranking for an active job."""
import pandas as pd
import streamlit as st

from app import hr_service
from app.config import SHORTLIST_SIZE
from app.scoring import rank_candidates
from ui.helpers import select_job, session_token


def render() -> None:
    st.title("Ranking")
    st.caption("Candidate ranking · compare evidence for one active role.")
    token = session_token()
    job = select_job(hr_service.list_jobs(token, active_only=True), "ranking_job")
    if job is None:
        return

    candidates = hr_service.list_candidates(token)
    if not candidates:
        st.info("No candidates yet. Add a candidate on the Candidates page.")
        return

    ranked = rank_candidates(candidates, job)
    st.caption(
        "Weights: required skills 60 points · experience 25 points · "
        "preferred skills 15 points"
    )
    table = pd.DataFrame(
        {
            "Rank": position,
            "Shortlist": "Yes" if position <= SHORTLIST_SIZE else "",
            "Candidate": candidate.full_name,
            "CV match / 100": result.total,
            "Matched skills": ", ".join(
                result.matched_required + result.matched_preferred
            ) or "None",
            "Missing skills": ", ".join(
                result.missing_required + result.missing_preferred
            ) or "None",
            "Experience points": f"{result.experience_points:g} / 25",
        }
        for position, (candidate, result) in enumerate(ranked, start=1)
    )
    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
        column_config={
            "CV match / 100": st.column_config.ProgressColumn(
                "CV match / 100", min_value=0, max_value=100, format="%.1f"
            )
        },
    )

    st.subheader("Why this score?")
    names = {candidate.id: candidate.full_name for candidate, _ in ranked}
    chosen_id = st.selectbox("Candidate", list(names), format_func=names.get)
    candidate, result = next((c, r) for c, r in ranked if c.id == chosen_id)
    score_cols = st.columns(3)
    score_cols[0].metric("Required skills", f"{result.required_points:g} / 60")
    score_cols[1].metric("Experience", f"{result.experience_points:g} / 25")
    score_cols[2].metric("Preferred skills", f"{result.preferred_points:g} / 15")

    matched_col, missing_col = st.columns(2)
    with matched_col, st.container(border=True):
        st.subheader("Matched skills")
        matched = result.matched_required + result.matched_preferred
        st.write(", ".join(matched) if matched else "No required or preferred skills matched.")
    with missing_col, st.container(border=True):
        st.subheader("Missing skills")
        missing = result.missing_required + result.missing_preferred
        st.write(", ".join(missing) if missing else "No required or preferred skills missing.")

    st.caption(
        f"{candidate.full_name} has {candidate.experience_years:g} years of experience. "
        "Education is not part of the current scoring rules."
    )

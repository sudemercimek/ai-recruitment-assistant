import streamlit as st
from pydantic import ValidationError

from app import repository
from app.cv_reader import read_cv
from app.extractor import extract_profile
from app.models import Candidate
from ui.helpers import run_ai, split_lines


def upload_tab() -> None:
    st.caption("Step 1: upload a CV. Step 2: check the AI-extracted profile. Step 3: save.")
    st.info("The CV text will be sent to Google Gemini. Use synthetic or consented CVs.")

    file = st.file_uploader("CV file (PDF or TXT, max 10 MB)", type=["pdf", "txt"])
    if file and st.button("Extract profile", type="primary"):
        try:
            cv_text = read_cv(file.name, file.getvalue())
        except ValueError as error:
            st.error(str(error))
            return
        profile = run_ai("Reading the CV with Gemini...", extract_profile, cv_text)
        if profile:
            st.session_state["draft"] = {"profile": profile, "cv_text": cv_text}

    draft = st.session_state.get("draft")
    if not draft:
        return

    profile = draft["profile"]
    st.subheader("Review the extracted profile")
    with st.form("review_profile"):
        name = st.text_input("Full name", value=profile.full_name)
        email = st.text_input("Email", value=profile.email or "")
        skills = st.text_area("Skills (one per line)", value="\n".join(profile.skills))
        years = st.number_input("Experience (years)", 0.0, 50.0, profile.experience_years, 0.5)
        education = st.text_input("Education", value=profile.education or "")
        projects = st.text_area("Projects (one per line)", value="\n".join(profile.projects))
        summary = st.text_area("Summary", value=profile.summary)
        if st.form_submit_button("Save candidate", type="primary"):
            try:
                candidate = Candidate(
                    full_name=name.strip(),
                    email=email.strip() or None,
                    skills=split_lines(skills),
                    experience_years=years,
                    education=education.strip() or None,
                    projects=split_lines(projects),
                    summary=summary.strip(),
                    cv_text=draft["cv_text"],
                )
            except ValidationError:
                st.error("Full name is required.")
            else:
                repository.save_candidate(candidate)
                del st.session_state["draft"]
                st.success(f"Saved: {candidate.full_name}")


def pool_tab() -> None:
    candidates = repository.list_candidates()
    search = st.text_input("Search by name or skill").strip().casefold()
    if search:
        candidates = [
            c for c in candidates
            if search in c.full_name.casefold()
            or any(search in skill.casefold() for skill in c.skills)
        ]
    st.caption(f"{len(candidates)} candidate(s)")

    for candidate in candidates:
        with st.expander(f"{candidate.full_name}  ·  {candidate.experience_years} yrs"):
            st.markdown("**Skills:** " + (", ".join(candidate.skills) or "-"))
            st.markdown(f"**Education:** {candidate.education or '-'}")
            st.markdown("**Projects:** " + (", ".join(candidate.projects) or "-"))
            st.write(candidate.summary)
            st.caption(f"Source: {candidate.source}")
            with st.popover("Delete candidate"):
                st.write("This also deletes the candidate's interviews.")
                if st.button("Yes, delete", key=f"delete_{candidate.id}"):
                    repository.delete_candidate(candidate.id)
                    st.rerun()


def render() -> None:
    st.title("Candidates")
    pool, upload = st.tabs(["Candidate pool", "Upload CV"])
    with pool:
        pool_tab()
    with upload:
        upload_tab()

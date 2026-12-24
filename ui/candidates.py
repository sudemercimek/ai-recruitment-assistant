"""Candidate search, CV upload, and profile review screens."""
import streamlit as st
from pydantic import ValidationError

from app import hr_service
from app.config import MAX_CV_BYTES
from app.cv_reader import read_cv
from app.models import Candidate
from app.privacy import find_contact
from app.retrieval import find_evidence
from app.scoring import rank_candidates, score_candidate
from ui.helpers import STATUS_COLORS, hr_review_form, interview_status, run_ai, session_token, split_lines


def upload_tab(token: str | None) -> None:
    st.caption("Upload a CV, review the extracted profile, then save it.")
    st.info(
        "Common identifying details are removed locally before CV text is sent "
        "to Google Gemini. Use synthetic or consented data."
    )

    file = st.file_uploader(
        "CV file (PDF or TXT, max 10 MB)",
        type=["pdf", "txt"],
        max_upload_size=10,
    )
    if file and st.button("Extract profile", type="primary"):
        if file.size > MAX_CV_BYTES:
            st.error("The file is larger than 10 MB.")
            return
        try:
            cv_text = read_cv(file.name, file.getvalue())
        except ValueError as error:
            st.error(str(error))
            return
        profile = run_ai(
            "Reading the CV with Gemini...",
            hr_service.extract_candidate_profile,
            token,
            cv_text,
        )
        if profile:
            st.session_state["draft"] = {"profile": profile, "cv_text": cv_text}

    draft = st.session_state.get("draft")
    if not draft:
        return

    profile = draft["profile"]
    found_name, found_email = find_contact(draft["cv_text"])
    st.subheader("Review the extracted profile")
    with st.form("review_profile"):
        name = st.text_input("Full name", value=found_name)
        email = st.text_input("Email", value=found_email)
        skills = st.text_area("Skills (one per line)", value="\n".join(profile.skills))
        years = st.number_input(
            "Experience (years)", 0.0, 50.0, profile.experience_years, 0.5
        )
        education = st.text_input("Education", value=profile.education or "")
        projects = st.text_area(
            "Projects (one per line)", value="\n".join(profile.projects)
        )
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
                hr_service.save_candidate(token, candidate)
                del st.session_state["draft"]
                st.success(f"Saved: {candidate.full_name}")


def _delete_confirmation(token: str | None, candidate: Candidate) -> None:
    st.warning(
        f"Delete {candidate.full_name}? This also deletes the candidate's interviews."
    )
    confirm_col, cancel_col = st.columns(2)
    if confirm_col.button("Confirm delete", key=f"confirm_delete_{candidate.id}"):
        hr_service.delete_candidate(token, candidate.id)
        st.session_state.pop("confirm_delete_candidate_id", None)
        st.session_state.pop("selected_candidate_id", None)
        st.rerun()
    if cancel_col.button("Cancel", key=f"cancel_delete_{candidate.id}"):
        st.session_state.pop("confirm_delete_candidate_id", None)
        st.rerun()


def _candidate_detail(token: str | None, candidate: Candidate) -> None:
    if st.button("← Back to candidates"):
        st.session_state.pop("selected_candidate_id", None)
        st.rerun()

    st.title(candidate.full_name)
    st.caption("Candidate profile · extracted from the CV and reviewed by HR")
    if st.button("Delete candidate", key=f"request_delete_{candidate.id}"):
        st.session_state["confirm_delete_candidate_id"] = candidate.id
        st.rerun()
    if st.session_state.get("confirm_delete_candidate_id") == candidate.id:
        _delete_confirmation(token, candidate)

    jobs = hr_service.list_jobs(token)
    selected_job = None
    if jobs:
        selected_job = st.selectbox(
            "Compare against job",
            jobs,
            format_func=lambda job: job.title,
            key="candidate_detail_job",
        )

    left, right = st.columns([1.2, 1])
    with left, st.container(border=True):
        st.subheader("Professional profile")
        st.write(f"**Experience:** {candidate.experience_years:g} years")
        st.write(f"**Education:** {candidate.education or 'Not provided'}")
        st.write(f"**Email:** {candidate.email or 'Not provided'}")
        st.write(f"**Summary:** {candidate.summary or 'Not provided'}")
        if candidate.projects:
            st.markdown("**Projects**")
            for project in candidate.projects:
                st.write(f"• {project}")

    with right, st.container(border=True):
        st.subheader("CV information")
        st.write(f"**Source:** {candidate.source.title()}")
        st.write(
            f"**CV text:** {len(candidate.cv_text)} characters stored"
            if candidate.cv_text
            else "No CV text stored."
        )
        st.caption("The full CV text is not copied into dashboard activity or logs.")

    if selected_job:
        result = score_candidate(candidate, selected_job)
        interview = hr_service.get_interview(token, selected_job.id, candidate.id)
        status = interview_status(interview)

        score_col, status_col = st.columns(2)
        score_col.metric("CV match score · rules", f"{result.total:.1f} / 100")
        status_col.metric("Interview status", status)
        st.caption(
            "This score is rule-based (required skills 60, experience 25, "
            "preferred skills 15). It is not an AI score or hiring decision."
        )

        matched_col, missing_col = st.columns(2)
        with matched_col, st.container(border=True):
            st.subheader("Matched skills")
            st.write(", ".join(result.matched_required + result.matched_preferred) or "None")
            st.subheader("Experience match")
            st.write(
                f"{result.experience_points:g} of 25 points · "
                f"candidate has {candidate.experience_years:g} years"
            )
        with missing_col, st.container(border=True):
            st.subheader("Missing skills")
            st.write(", ".join(result.missing_required + result.missing_preferred) or "None")
            st.subheader("Education match")
            st.write(candidate.education or "Education is not provided.")
            st.caption("Education is not scored by the current matching rules.")

        if candidate.cv_text:
            evidence = find_evidence(candidate.cv_text, selected_job.required_skills)
            with st.expander("CV evidence for required skills"):
                if not evidence:
                    st.write("No related CV lines were found by keyword search.")
                for skill, excerpt in evidence.items():
                    st.markdown(f"**{skill}**")
                    st.write(excerpt)

        st.subheader("Interview")
        if interview is None:
            st.info("No interview has been created for this candidate and job.")
        else:
            st.caption(f"Status: {status}")
            if interview.answers:
                for number, (question, answer) in enumerate(
                    zip(interview.questions, interview.answers), start=1
                ):
                    with st.container(border=True):
                        st.markdown(f"**Question {number}: {question.question}**")
                        st.write(answer)
                        if interview.evaluation:
                            evaluation = next(
                                (
                                    item
                                    for item in interview.evaluation.question_scores
                                    if item.question_number == number
                                ),
                                None,
                            )
                            if evaluation:
                                st.write(f"**AI rubric score:** {evaluation.score} / 4")
                                st.write(f"**AI explanation:** {evaluation.explanation}")
                                st.write(f"**Evidence:** {evaluation.evidence or 'None'}")
            if interview.evaluation:
                st.metric("AI interview evaluation", f"{interview.evaluation.percent:.1f}%")
                st.write(interview.evaluation.overall_comment)

    if selected_job and interview and interview.status in {"submitted", "evaluated"}:
        hr_review_form(interview)
    st.caption("The final hiring decision is always made by a person.")


def _candidate_list(token: str | None) -> None:
    candidates = hr_service.list_candidates(token)
    jobs = hr_service.list_jobs(token, active_only=True)

    search_col, job_col, status_col, sort_col = st.columns([1.4, 1.2, 1, 1])
    search = search_col.text_input(
        "Search candidates", placeholder="Name or skill"
    ).strip().casefold()
    jobs_by_id = {job.id: job for job in jobs}
    job_id = job_col.selectbox(
        "Score against job",
        [None, *jobs_by_id],
        format_func=lambda value: jobs_by_id[value].title if value else "No job",
    )
    selected_job = jobs_by_id.get(job_id)
    status_filter = status_col.selectbox(
        "Interview status",
        ["All statuses", "New", "Questions ready", "Pending", "Expired", "Revoked", "Completed", "Evaluated"],
    )
    sort_order = sort_col.selectbox(
        "Sort by", ["Name", "CV match: high to low", "CV match: low to high"]
    )

    interviews = hr_service.list_interviews(token)
    interview_by_candidate = {}
    for interview in interviews:
        if selected_job is None or interview.job_id == selected_job.id:
            interview_by_candidate.setdefault(interview.candidate_id, interview)

    candidates = [
        candidate
        for candidate in candidates
        if not search
        or search in candidate.full_name.casefold()
        or any(search in skill.casefold() for skill in candidate.skills)
    ]

    if status_filter != "All statuses":
        candidates = [
            candidate
            for candidate in candidates
            if interview_status(interview_by_candidate.get(candidate.id)) == status_filter
        ]

    if selected_job:
        ranked = rank_candidates(candidates, selected_job)
        score_by_id = {candidate.id: result.total for candidate, result in ranked}
        if sort_order == "CV match: low to high":
            ranked.reverse()
        elif sort_order == "Name":
            ranked.sort(key=lambda item: item[0].full_name.casefold())
        candidates = [candidate for candidate, _ in ranked]
    else:
        score_by_id = {}

    st.caption(f"{len(candidates)} candidate(s)")
    if not selected_job:
        st.caption("Choose a job to see and sort by CV match scores.")

    if not candidates:
        st.info("No candidates match these filters.")
        return

    for candidate in candidates:
        interview = interview_by_candidate.get(candidate.id)
        status = interview_status(interview)
        with st.container(border=True):
            name_col, score_col, status_col, action_col, delete_col = st.columns(
                [2.4, 1, 1.2, 1, 0.8]
            )
            name_col.markdown(f"**{candidate.full_name}**")
            name_col.caption(", ".join(candidate.skills[:4]) or "No skills listed")
            score = score_by_id.get(candidate.id)
            score_col.write(f"{score:.1f} / 100" if score is not None else "—")
            status_col.badge(status, color=STATUS_COLORS.get(status, "gray"))
            if action_col.button("View profile", key=f"view_candidate_{candidate.id}"):
                st.session_state["selected_candidate_id"] = candidate.id
                st.rerun()
            if delete_col.button("Delete", key=f"request_delete_{candidate.id}"):
                st.session_state["confirm_delete_candidate_id"] = candidate.id
                st.rerun()
            if st.session_state.get("confirm_delete_candidate_id") == candidate.id:
                _delete_confirmation(token, candidate)


def render() -> None:
    token = session_token()
    selected_id = st.session_state.get("selected_candidate_id")
    if selected_id:
        candidate = next(
            (item for item in hr_service.list_candidates(token) if item.id == selected_id),
            None,
        )
        if candidate:
            _candidate_detail(token, candidate)
            return
        st.session_state.pop("selected_candidate_id", None)

    st.title("Candidates")
    st.caption("Search candidate profiles and review evidence against an active role.")
    list_tab, upload = st.tabs(["Candidate list", "Upload CV"])
    with list_tab:
        _candidate_list(token)
    with upload:
        upload_tab(token)

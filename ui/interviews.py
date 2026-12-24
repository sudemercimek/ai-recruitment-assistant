"""Interview question, invitation, answer, and evaluation workflow."""
import streamlit as st

from app import hr_service
from app.config import SHORTLIST_SIZE, app_base_url
from app.scoring import rank_candidates
from ui.helpers import STATUS_COLORS, hr_review_form, interview_status, run_ai, select_job, session_token


def candidate_card(token, candidate, result, job) -> None:
    interview = hr_service.get_interview(token, job.id, candidate.id)
    status = interview_status(interview)

    with st.container(border=True):
        name_col, status_col = st.columns([3, 1], vertical_alignment="center")
        name_col.markdown(f"**{candidate.full_name}**")
        name_col.caption(f"CV match {result.total:.1f} / 100")
        status_col.badge(status, color=STATUS_COLORS.get(status, "gray"))

        if interview is None:
            if st.button("Generate interview questions", key=f"gen_{candidate.id}"):
                if run_ai(
                    "Writing questions with Gemini...",
                    hr_service.generate_interview_questions,
                    token,
                    candidate,
                    job,
                ):
                    st.rerun()
            return

        with st.expander("Interview questions"):
            for number, question in enumerate(interview.questions, start=1):
                st.markdown(f"**{number}. {question.question}**")
                st.caption(f"Skill: {question.related_skill}")

        if interview.status in {"questions_generated", "invited"}:
            label = (
                "Create replacement invitation link"
                if status in {"Expired", "Revoked"}
                else "Create a new 48-hour link"
            )
            if st.button(label, key=f"invite_{candidate.id}"):
                invitation_token = hr_service.create_interview_invitation(token, interview)
                st.session_state[f"link_{interview.id}"] = (
                    f"{app_base_url()}/?token={invitation_token}"
                )
                st.rerun()

            link = st.session_state.get(f"link_{interview.id}")
            if link:
                st.code(link)
                st.caption(
                    "Copy the link now and send it to the candidate. "
                    "It cannot be shown again."
                )

            if status == "Pending":
                st.caption(f"Invitation expires at {interview.expires_at}.")
                if st.button("Revoke invitation", key=f"revoke_{interview.id}"):
                    hr_service.revoke_interview_invitation(token, interview.id)
                    st.session_state.pop(f"link_{interview.id}", None)
                    st.rerun()

        if interview.status in {"submitted", "evaluated"}:
            with st.expander("Candidate answers"):
                for number, answer in enumerate(interview.answers, start=1):
                    st.markdown(f"**{number}.** {answer}")
            hr_review_form(interview)

        if interview.status == "submitted":
            if st.button(
                "Evaluate answers with AI",
                key=f"eval_{candidate.id}",
                type="primary",
            ):
                if run_ai(
                    "Grading with Gemini...",
                    hr_service.evaluate_candidate_interview,
                    token,
                    candidate,
                    job,
                    interview,
                ):
                    st.rerun()

        if interview.evaluation:
            st.markdown("**AI interview evaluation**")
            st.metric("Rubric score", f"{interview.evaluation.percent:.1f}%")
            st.write(interview.evaluation.overall_comment)


def render() -> None:
    st.title("Interviews")
    st.caption(
        "Manage candidate questions and secure invitation links. The app does not "
        "store scheduled meeting times."
    )
    token = session_token()
    job = select_job(hr_service.list_jobs(token, active_only=True), "interview_job")
    if job is None:
        return

    candidates = hr_service.list_candidates(token)
    if not candidates:
        st.info("No candidates yet.")
        return

    ranked = rank_candidates(candidates, job)
    interviews = hr_service.list_interviews(token, job.id)
    status_counts = {name: 0 for name in ("Pending", "Completed", "Expired", "Revoked")}
    for interview in interviews:
        status = interview_status(interview)
        if status in status_counts:
            status_counts[status] += 1

    metric_columns = st.columns(4)
    for column, label in zip(
        metric_columns,
        ("Pending", "Completed", "Expired", "Revoked"),
    ):
        column.metric(label, status_counts[label])

    interview_by_candidate = {item.candidate_id: item for item in interviews}
    ranked_by_id = {candidate.id: (candidate, result) for candidate, result in ranked}
    ordered_ids = [candidate.id for candidate, _ in ranked[:SHORTLIST_SIZE]]
    ordered_ids.extend(
        candidate_id
        for candidate_id in interview_by_candidate
        if candidate_id not in ordered_ids
    )

    st.subheader("Candidates and invitations")
    st.caption("The shortlist is shown first; existing interview records remain available below.")
    for candidate_id in ordered_ids:
        candidate, result = ranked_by_id[candidate_id]
        candidate_card(token, candidate, result, job)

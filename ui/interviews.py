from datetime import date, timedelta

import streamlit as st

from app import repository
from app.config import SHORTLIST_SIZE, app_base_url
from app.evaluation import evaluate_interview
from app.interview import create_invitation, generate_questions
from app.scoring import rank_candidates
from ui.helpers import run_ai, select_job

STATUS_TEXT = {
    None: "No questions yet",
    "questions_generated": "Questions ready",
    "invited": "Invitation sent, waiting for answers",
    "submitted": "Answers received",
    "evaluated": "Evaluated",
}


def candidate_card(candidate, result, job) -> None:
    interview = repository.get_interview(job.id, candidate.id)
    status = interview.status if interview else None

    with st.container(border=True):
        st.markdown(f"**{candidate.full_name}**  ·  match score {result.total}")
        st.caption(STATUS_TEXT[status])

        if interview is None:
            if st.button("Generate 10 questions", key=f"gen_{candidate.id}"):
                if run_ai("Writing questions with Gemini...", generate_questions, candidate, job):
                    st.rerun()
            return

        with st.expander("Questions"):
            for number, question in enumerate(interview.questions, start=1):
                st.markdown(f"**{number}. {question.question}**")
                st.caption(f"Skill: {question.related_skill}")

        if status in ("questions_generated", "invited"):
            deadline = st.date_input(
                "Deadline", value=date.today() + timedelta(days=7),
                min_value=date.today(), key=f"deadline_{candidate.id}",
            )
            label = "Create invitation link" if status == "questions_generated" else "Create a new link"
            if st.button(label, key=f"invite_{candidate.id}"):
                token = create_invitation(interview, deadline)
                st.session_state[f"link_{interview.id}"] = f"{app_base_url()}/?token={token}"
                st.rerun()
            link = st.session_state.get(f"link_{interview.id}")
            if link:
                st.code(link)
                st.caption("Copy it now. The link cannot be shown again, only replaced.")
            elif status == "invited":
                st.caption(f"Link valid until {interview.deadline}.")

        if status == "submitted":
            with st.expander("Candidate answers"):
                for number, answer in enumerate(interview.answers, start=1):
                    st.markdown(f"**{number}.** {answer}")
            if st.button("Evaluate answers with AI", key=f"eval_{candidate.id}", type="primary"):
                if run_ai("Grading with Gemini...", evaluate_interview, candidate, job, interview):
                    st.rerun()

        if status == "evaluated":
            st.success(f"Interview score: {interview.evaluation.percent}%. See Recommendations.")


def render() -> None:
    st.title("Interviews")
    st.caption(f"Top {SHORTLIST_SIZE} candidates by match score for the selected job.")

    job = select_job(repository.list_jobs(active_only=True), "interview_job")
    if job is None:
        return
    candidates = repository.list_candidates()
    if not candidates:
        st.info("No candidates yet.")
        return

    for candidate, result in rank_candidates(candidates, job)[:SHORTLIST_SIZE]:
        candidate_card(candidate, result, job)

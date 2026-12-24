"""The page candidates see when they open their invitation link."""
import streamlit as st

from app import repository
from app.config import MAX_ANSWER_CHARS
from app.interview import (
    check_invitation,
    find_interview_by_token,
    save_draft_answer,
    submit_answers,
)
from app.models import Interview


def _show_review(token: str, interview: Interview) -> None:
    interview_id = interview.id
    index_key = f"candidate_question_{interview_id}"
    review_key = f"candidate_review_{interview_id}"
    answers_complete = len(interview.draft_answers) == len(interview.questions) and all(
        answer.strip() for answer in interview.draft_answers
    )

    st.subheader("Review your answers")
    for number, (question, answer) in enumerate(
        zip(interview.questions, interview.draft_answers), start=1
    ):
        st.markdown(f"**{number}. {question.question}**")
        st.write(answer or "No answer")
        if st.button("Edit answer", key=f"edit_answer_{interview_id}_{number}"):
            st.session_state[index_key] = number - 1
            st.session_state[review_key] = False
            st.rerun()

    if not answers_complete:
        st.warning("Please answer every question before submitting.")
    if st.button(
        "Submit interview",
        type="primary",
        disabled=not answers_complete,
        key=f"submit_interview_{interview_id}",
    ):
        try:
            submit_answers(token)
        except ValueError as problem:
            st.error(str(problem))
        else:
            st.session_state["submitted_token"] = token
            st.rerun()


def render(token: str) -> None:
    # A narrow, quiet column so the candidate can focus on one question.
    st.html("<style>[data-testid='stMainBlockContainer']{max-width:720px}</style>")
    st.title("Technical Interview")

    if st.session_state.get("submitted_token") == token:
        st.success("Your answers have been submitted. You can close this page.")
        return

    interview = find_interview_by_token(token)
    error = check_invitation(interview)
    if error:
        st.error(error)
        return

    candidate = repository.get_candidate(interview.candidate_id)
    job = repository.get_job(interview.job_id)
    if candidate is None or job is None:
        st.error("This interview is not available.")
        return

    st.write(f"Hello {candidate.full_name}, thank you for applying for **{job.title}**.")
    st.info(
        "Answer all questions in your own words. Your draft is saved as you go. "
        f"This link expires at {interview.expires_at}."
    )

    interview_id = interview.id
    index_key = f"candidate_question_{interview_id}"
    review_key = f"candidate_review_{interview_id}"
    if index_key not in st.session_state:
        st.session_state[index_key] = 0
    if review_key not in st.session_state:
        st.session_state[review_key] = False

    if st.session_state[review_key]:
        _show_review(token, interview)
        return

    total_questions = len(interview.questions)
    if total_questions == 0:
        st.error("This interview has no questions.")
        return
    question_index = min(st.session_state[index_key], total_questions - 1)
    st.session_state[index_key] = question_index
    st.caption(f"Question {question_index + 1} of {total_questions}")
    st.progress((question_index + 1) / total_questions)

    question = interview.questions[question_index]
    st.markdown(f"**{question.question}**")
    answer_key = f"candidate_answer_{interview_id}_{question_index}"
    if answer_key not in st.session_state:
        st.session_state[answer_key] = interview.draft_answers[question_index]

    answer = st.text_area(
        f"Answer {question_index + 1}",
        key=answer_key,
        max_chars=MAX_ANSWER_CHARS,
    )
    if answer != interview.draft_answers[question_index]:
        try:
            save_draft_answer(token, question_index, answer)
        except ValueError as problem:
            st.error(str(problem))
            return

    previous, next_question = st.columns(2)
    with previous:
        if st.button("Previous", disabled=question_index == 0):
            st.session_state[index_key] = question_index - 1
            st.rerun()
    with next_question:
        label = "Review answers" if question_index == total_questions - 1 else "Next"
        if st.button(label):
            if question_index == total_questions - 1:
                st.session_state[review_key] = True
            else:
                st.session_state[index_key] = question_index + 1
            st.rerun()

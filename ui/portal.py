"""The page candidates see when they open their invitation link."""
import streamlit as st

from app import repository
from app.config import MAX_ANSWER_CHARS
from app.interview import check_invitation, find_interview_by_token, submit_answers


def render(token: str) -> None:
    st.title("Technical Interview")

    interview = find_interview_by_token(token)
    error = check_invitation(interview)
    if error:
        st.error(error)
        return

    candidate = repository.get_candidate(interview.candidate_id)
    job = repository.get_job(interview.job_id)
    st.write(f"Hello {candidate.full_name}, thank you for applying for **{job.title}**.")
    st.info(
        "Answer all questions in your own words. You can submit only once. "
        f"The link works until {interview.deadline}."
    )

    with st.form("answers"):
        answers = []
        for number, question in enumerate(interview.questions, start=1):
            st.markdown(f"**{number}. {question.question}**")
            answers.append(
                st.text_area(
                    f"Answer {number}", key=f"answer_{number}",
                    max_chars=MAX_ANSWER_CHARS, label_visibility="collapsed",
                )
            )
        sent = st.form_submit_button("Submit answers", type="primary")

    if sent:
        try:
            submit_answers(interview, answers)
        except ValueError as problem:
            st.error(str(problem))
        else:
            st.success("Thank you! Your answers were submitted.")
            st.balloons()

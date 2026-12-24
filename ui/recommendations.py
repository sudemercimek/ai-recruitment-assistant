"""Interview evaluation review, with AI feedback kept separate from HR review."""
import streamlit as st

from app import hr_service
from ui.helpers import hr_review_form, select_job, session_token


def render() -> None:
    st.title("Recommendations")
    st.caption("Evaluations · review submitted answers and AI rubric feedback for one role.")
    st.warning(
        "AI grades can be wrong. They support review and do not make hiring decisions."
    )

    token = session_token()
    job = select_job(hr_service.list_jobs(token), "evaluation_job")
    if job is None:
        return

    recommendations = hr_service.get_recommendations(token, job.id)
    candidates = {candidate.id: candidate for candidate in hr_service.list_candidates(token)}
    interviews = [
        interview
        for interview in hr_service.list_interviews(token, job.id)
        if interview.evaluation is not None
    ]
    if not recommendations:
        st.info("No evaluated interviews for this job yet. Evaluate submitted answers on the Interviews page.")
        return

    st.subheader("Top recommendations")
    st.caption("Ordered by interview evaluation score, with the existing CV match tie-breaker.")
    for item in recommendations:
        evaluation = item.interview.evaluation
        with st.container(border=True):
            name_col, interview_score_col, cv_score_col = st.columns([2, 1, 1])
            name_col.subheader(f"#{item.rank} · {item.candidate.full_name}")
            name_col.caption(job.title)
            interview_score_col.metric("AI interview score", f"{evaluation.percent:.1f}%")
            cv_score_col.metric("CV match · rules", f"{item.interview.match_score:.1f} / 100")
            st.write(evaluation.overall_comment or "No overall explanation was saved.")

    st.subheader("All evaluated interviews")
    st.caption(f"{len(interviews)} evaluation record(s) · detailed answers and scores")
    for interview in interviews:
        candidate = candidates.get(interview.candidate_id)
        if candidate is None:
            continue
        evaluation = interview.evaluation

        with st.container(border=True):
            name_col, ai_col, match_col = st.columns([2, 1, 1])
            name_col.subheader(candidate.full_name)
            name_col.caption(job.title)
            ai_col.metric("AI interview score", f"{evaluation.percent:.1f}%")
            match_col.metric("CV match · rules", f"{interview.match_score:.1f} / 100")

            st.markdown("**AI evaluation explanation**")
            st.write(evaluation.overall_comment or "No overall explanation was saved.")
            strengths_col, weaknesses_col = st.columns(2)
            with strengths_col:
                st.markdown("**Strengths noted by AI**")
                st.write("\n".join(f"• {item}" for item in evaluation.strengths) or "None recorded.")
            with weaknesses_col:
                st.markdown("**Areas to review**")
                st.write("\n".join(f"• {item}" for item in evaluation.weaknesses) or "None recorded.")

            with st.expander("Answers, evidence, and question scores"):
                for number, question in enumerate(interview.questions, start=1):
                    score = None
                    for item in evaluation.question_scores:
                        if item.question_number == number:
                            score = item
                            break
                    answer = interview.answers[number - 1] if number <= len(interview.answers) else ""
                    st.markdown(f"**Question {number}: {question.question}**")
                    st.markdown("**Candidate answer / evidence**")
                    st.write(answer or "No answer stored.")
                    if score:
                        st.write(f"**AI score:** {score.score} / 4")
                        st.write(f"**AI explanation:** {score.explanation}")
                        st.write(f"**Evidence from the answer:** {score.evidence or 'None'}")
                    st.divider()

            hr_review_form(interview)

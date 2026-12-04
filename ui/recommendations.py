import pandas as pd
import streamlit as st

from app import repository
from app.config import RECOMMENDATION_COUNT
from app.evaluation import recommend
from ui.helpers import select_job


def render() -> None:
    st.title("Recommendations")
    st.warning("AI grades can be wrong. A person must review the answers before any decision.")

    job = select_job(repository.list_jobs(), "recommendation_job")
    if job is None:
        return

    recommendations = recommend(job.id)
    if not recommendations:
        st.info("No evaluated interviews yet. Evaluate answers on the Interviews page.")
        return

    st.caption(f"Top {RECOMMENDATION_COUNT} candidates by interview score.")
    for item in recommendations:
        evaluation = item.interview.evaluation
        with st.container(border=True):
            st.subheader(f"#{item.rank}  {item.candidate.full_name}")
            left, right = st.columns(2)
            left.metric("Interview score", f"{evaluation.percent}%")
            right.metric("CV match score", item.interview.match_score)
            st.write(evaluation.overall_comment)

            good, bad = st.columns(2)
            good.markdown("**Strengths**\n" + "\n".join(f"- {s}" for s in evaluation.strengths))
            bad.markdown("**Weaknesses**\n" + "\n".join(f"- {w}" for w in evaluation.weaknesses))

            with st.expander("Scores per question"):
                rows = [
                    {
                        "Question": score.question_number,
                        "Score (0-4)": score.score,
                        "Explanation": score.explanation,
                    }
                    for score in evaluation.question_scores
                ]
                st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

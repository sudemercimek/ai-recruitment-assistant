"""Entry point: streamlit run streamlit_app.py"""
import streamlit as st

from ui import auth, candidates, dashboard, interviews, jobs, portal, ranking, recommendations, style

PAGES = {
    "Dashboard": dashboard.render,
    "Jobs": jobs.render,
    "Candidates": candidates.render,
    "Ranking": ranking.render,
    "Interviews": interviews.render,
    "Recommendations": recommendations.render,
}


def main() -> None:
    st.set_page_config(page_title="AI Recruitment Assistant", page_icon="🤝", layout="wide")
    style.apply()

    # Candidates arrive with ?token=... and only see their interview page.
    token = st.query_params.get("token")
    if token:
        portal.render(token)
        return

    if not auth.login():
        return

    with st.sidebar:
        st.header("AI Recruitment Assistant")
        page = st.radio("Menu", list(PAGES), label_visibility="collapsed")
    PAGES[page]()


main()

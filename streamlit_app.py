"""Entry point for the Streamlit HR workspace and candidate interview portal."""
import streamlit as st

from app.database import DatabaseUnavailableError

from ui import (
    auth,
    candidates,
    dashboard,
    interviews,
    jobs,
    portal,
    ranking,
    recommendations,
    style,
    users,
)


PAGES = {
    "Dashboard": dashboard.render,
    "Jobs": jobs.render,
    "Candidates": candidates.render,
    "Ranking": ranking.render,
    "Interviews": interviews.render,
    "Recommendations": recommendations.render,
}

PAGE_ICONS = {
    "Dashboard": ":material/space_dashboard:",
    "Jobs": ":material/work:",
    "Candidates": ":material/group:",
    "Ranking": ":material/leaderboard:",
    "Interviews": ":material/forum:",
    "Recommendations": ":material/fact_check:",
    "HR Users": ":material/manage_accounts:",
}


def main() -> None:
    st.set_page_config(page_title="TalentFlow · HR workspace", page_icon="🧭", layout="wide")
    style.apply()

    # Candidate invitations use the existing token-only portal flow.
    token = st.query_params.get("token")
    if token:
        portal.render(token)
        return

    if not auth.login():
        return

    user = auth.current_user()
    if user is None:
        return

    pages = dict(PAGES)
    if user.role == "admin":
        pages["HR Users"] = users.render

    requested_page = st.session_state.pop("navigate_to_page", None)
    if requested_page in pages:
        st.session_state["workspace_page"] = requested_page

    with st.sidebar:
        st.markdown("### TalentFlow")
        st.markdown(f"**{user.username}**")
        st.caption("Administrator" if user.role == "admin" else "HR team")
        if st.button("Log out", width="stretch"):
            auth.logout()
            st.rerun()
        st.divider()
        page = st.radio(
            "Workspace",
            list(pages),
            format_func=lambda name: f"{PAGE_ICONS[name]} {name}",
            key="workspace_page",
            label_visibility="collapsed",
        )

    pages[page]()


try:
    main()
except DatabaseUnavailableError:
    st.error("The database is unavailable. Please try again in a moment.")

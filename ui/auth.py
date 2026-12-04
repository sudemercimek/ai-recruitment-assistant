"""Optional password for the HR pages (set APP_PASSWORD in .env)."""
import hmac

import streamlit as st

from app.config import app_password


def login() -> bool:
    """Return True when the HR user may see the app."""
    password = app_password()
    if not password:
        st.sidebar.warning("Demo mode: no APP_PASSWORD is set.")
        return True
    if st.session_state.get("logged_in"):
        return True

    st.title("AI Recruitment Assistant")
    with st.form("login"):
        typed = st.text_input("HR password", type="password")
        if st.form_submit_button("Log in"):
            if hmac.compare_digest(typed, password):
                st.session_state["logged_in"] = True
                st.rerun()
            st.error("Wrong password.")
    return False

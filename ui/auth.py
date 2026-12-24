"""Streamlit login UI backed by revocable server-side sessions."""
import streamlit as st

from app.auth import authenticate, get_current_user, revoke_session


def login() -> bool:
    """Return True only for a currently valid server-side session."""
    token = st.session_state.get("session_token")
    if get_current_user(token) is not None:
        return True
    st.session_state.pop("session_token", None)

    _, center, _ = st.columns([1, 1.1, 1])
    with center, st.container(border=True):
        st.markdown("## TalentFlow")
        st.caption("Sign in to review candidates and run interviews.")
        with st.form("login"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            if st.form_submit_button("Log in", type="primary", width="stretch"):
                token = authenticate(username, password)
                if token:
                    st.session_state["session_token"] = token
                    st.rerun()
                st.error("Invalid username or password.")
    return False


def current_user():
    return get_current_user(st.session_state.get("session_token"))


def logout() -> None:
    token = st.session_state.get("session_token")
    revoke_session(token)
    st.session_state.pop("session_token", None)

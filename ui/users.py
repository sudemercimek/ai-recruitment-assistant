"""Admin-only HR account management page."""
import streamlit as st

from app.user_management import (
    activate_hr_user,
    create_hr_user,
    deactivate_hr_user,
    list_hr_users,
    reset_hr_password,
)
from ui.helpers import session_token


def render() -> None:
    st.title("HR Users")
    st.caption("Admin-only access · create and disable HR accounts.")
    token = session_token()

    with st.form("create_hr_user"):
        username = st.text_input("Username")
        password = st.text_input("Temporary password", type="password")
        confirmation = st.text_input("Confirm password", type="password")
        submitted = st.form_submit_button("Create HR account", type="primary")

    if submitted:
        if password != confirmation:
            st.error("Passwords do not match.")
        else:
            try:
                create_hr_user(token, username, password)
            except (PermissionError, ValueError, RuntimeError) as error:
                st.error(str(error))
            else:
                st.success("HR account created.")
                st.rerun()

    st.subheader("Existing HR accounts")
    users = list_hr_users(token)
    if not users:
        st.info("No HR accounts have been created.")
    for user in users:
        status = "Active" if user.active else "Disabled"
        with st.container(border=True):
            st.write(f"**{user.username}** · HR · {status}")
            if user.active and st.button(
                "Disable account", key=f"disable_{user.id}"
            ):
                try:
                    deactivate_hr_user(token, user.id)
                except (PermissionError, ValueError) as error:
                    st.error(str(error))
                else:
                    st.rerun()

            if not user.active and st.button("Enable account", key=f"enable_{user.id}"):
                activate_hr_user(token, user.id)
                st.rerun()
            with st.popover("Reset password"):
                new_password = st.text_input(
                    "New password", type="password", key=f"password_{user.id}"
                )
                if st.button("Save password", key=f"reset_{user.id}"):
                    try:
                        reset_hr_password(token, user.id, new_password)
                    except ValueError as error:
                        st.error(str(error))
                    else:
                        st.success("Password changed.")

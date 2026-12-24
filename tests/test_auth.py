from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import auth, hr_service
from app.database import session_scope
from app.orm_models import Role, User, UserSession
from app.user_management import (
    create_hr_user,
    deactivate_hr_user,
    list_hr_users,
)

TEST_PASSWORD = "Test-only-Password-42!"


def test_login_success_and_password_is_stored_as_argon2_hash(create_user):
    user_id = create_user("hr-one", "hr", TEST_PASSWORD)

    token = auth.authenticate("hr-one", TEST_PASSWORD)

    assert token
    assert auth.get_current_user(token).role == "hr"
    with session_scope() as session:
        user = session.get(User, user_id)
        stored_session = session.scalar(
            select(UserSession).where(UserSession.user_id == user_id)
        )
        assert user.password_hash.startswith("$argon2id$")
        assert user.password_hash != TEST_PASSWORD
        assert stored_session.token_hash != token


@pytest.mark.parametrize(
    ("username", "password"),
    [("hr-one", "Wrong-password-123!"), ("missing-user", TEST_PASSWORD)],
)
def test_wrong_password_and_missing_user_are_rejected(
    create_user, username, password
):
    create_user("hr-one", "hr", TEST_PASSWORD)
    assert auth.authenticate(username, password) is None


def test_disabled_user_cannot_login(create_user):
    user_id = create_user("disabled-hr", "hr", TEST_PASSWORD)
    with session_scope() as session:
        session.get(User, user_id).is_active = False

    assert auth.authenticate("disabled-hr", TEST_PASSWORD) is None


def test_session_expiry_and_logout_revoke_access(create_user):
    user_id = create_user("session-hr", "hr", TEST_PASSWORD)
    token = auth.authenticate("session-hr", TEST_PASSWORD)
    assert auth.get_current_user(token) is not None

    with session_scope() as session:
        login_session = session.scalar(
            select(UserSession).where(UserSession.user_id == user_id)
        )
        login_session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert auth.get_current_user(token) is None

    fresh_token = auth.authenticate("session-hr", TEST_PASSWORD)
    auth.revoke_session(fresh_token)
    assert auth.get_current_user(fresh_token) is None


def test_bootstrap_admin_only_succeeds_once():
    auth.bootstrap_admin("first-admin", TEST_PASSWORD)
    with pytest.raises(ValueError, match="already exists"):
        auth.bootstrap_admin("second-admin", TEST_PASSWORD)
    assert auth.authenticate("first-admin", TEST_PASSWORD)
    assert auth.authenticate("second-admin", TEST_PASSWORD) is None


def test_admin_can_create_list_and_disable_hr(create_user):
    admin_id = create_user("admin-user", "admin", TEST_PASSWORD)
    admin_token = auth.authenticate("admin-user", TEST_PASSWORD)
    create_hr_user(admin_token, "new-hr", TEST_PASSWORD)
    hr_user = next(user for user in list_hr_users(admin_token) if user.username == "new-hr")
    hr_token = auth.authenticate("new-hr", TEST_PASSWORD)
    assert hr_token
    assert not hasattr(hr_user, "password_hash")

    deactivate_hr_user(admin_token, hr_user.id)
    assert auth.get_current_user(hr_token) is None
    assert auth.authenticate("new-hr", TEST_PASSWORD) is None
    with session_scope() as session:
        assert session.get(User, admin_id).is_active


def test_hr_cannot_manage_users_or_grant_admin_role(create_user):
    create_user("regular-hr", "hr", TEST_PASSWORD)
    hr_token = auth.authenticate("regular-hr", TEST_PASSWORD)

    with pytest.raises(PermissionError):
        create_hr_user(hr_token, "another-hr", TEST_PASSWORD)
    with pytest.raises(PermissionError):
        list_hr_users(hr_token)
    with pytest.raises(PermissionError):
        deactivate_hr_user(hr_token, "someone-else")

    with session_scope() as session:
        hr_role = session.scalar(select(Role).where(Role.name == "hr"))
        assert session.scalar(
            select(User.id).where(User.role_id == hr_role.id, User.username == "another-hr")
        ) is None


def test_hr_business_service_rejects_missing_or_invalid_session(job):
    with pytest.raises(PermissionError):
        hr_service.list_jobs(None)
    with pytest.raises(PermissionError):
        hr_service.save_job("not-a-session", job)


def test_every_hr_service_operation_checks_the_session():
    operations = [
        lambda: hr_service.list_jobs(None),
        lambda: hr_service.save_job(None, None),
        lambda: hr_service.delete_job(None, "job-id"),
        lambda: hr_service.list_candidates(None),
        lambda: hr_service.save_candidate(None, None),
        lambda: hr_service.delete_candidate(None, "candidate-id"),
        lambda: hr_service.list_interviews(None),
        lambda: hr_service.get_interview(None, "job-id", "candidate-id"),
        lambda: hr_service.load_sample_data(None),
        lambda: hr_service.extract_candidate_profile(None, "CV text"),
        lambda: hr_service.generate_interview_questions(None, None, None),
        lambda: hr_service.create_interview_invitation(None, None),
        lambda: hr_service.revoke_interview_invitation(None, "interview-id"),
        lambda: hr_service.evaluate_candidate_interview(None, None, None, None),
        lambda: hr_service.get_recommendations(None, "job-id"),
    ]

    for operation in operations:
        with pytest.raises(PermissionError):
            operation()


def test_hr_user_creation_always_assigns_hr_role(create_user):
    create_user("admin-user", "admin", TEST_PASSWORD)
    admin_token = auth.authenticate("admin-user", TEST_PASSWORD)
    create_hr_user(admin_token, "new-hr", TEST_PASSWORD)

    with session_scope() as session:
        user = session.scalar(select(User).where(User.username == "new-hr"))
        assert user.role.name == "hr"

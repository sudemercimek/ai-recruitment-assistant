"""Admin-only operations for HR accounts."""
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.auth import AuthenticatedUser, get_current_user, hash_password, normalize_username
from app.database import session_scope
from app.orm_models import Role, User, UserSession


@dataclass(frozen=True)
class HRUserSummary:
    id: str
    username: str
    active: bool


def _require_admin(token: str | None) -> AuthenticatedUser:
    user = get_current_user(token)
    if user is None:
        raise PermissionError("A valid login is required.")
    if user.role != "admin":
        raise PermissionError("Admin access is required.")
    return user


def create_hr_user(token: str | None, username: str, password: str) -> None:
    _require_admin(token)
    normalized = normalize_username(username)
    password_hash = hash_password(password)

    try:
        with session_scope() as session:
            role = session.scalar(select(Role).where(Role.name == "hr"))
            if role is None:
                raise RuntimeError("The HR role is missing. Run Alembic migrations.")
            if session.scalar(select(User.id).where(User.username == normalized)) is not None:
                raise ValueError("That username is already in use.")
            session.add(
                User(
                    id=uuid4().hex,
                    username=normalized,
                    email=None,
                    password_hash=password_hash,
                    role_id=role.id,
                    is_active=True,
                )
            )
    except IntegrityError as error:
        raise ValueError("That username is already in use.") from error


def list_hr_users(token: str | None) -> list[HRUserSummary]:
    _require_admin(token)
    with session_scope() as session:
        records = session.scalars(
            select(User)
            .options(joinedload(User.role))
            .where(User.role.has(name="hr"))
            .order_by(User.username)
        ).all()
        return [
            HRUserSummary(record.id, record.username, record.is_active)
            for record in records
        ]


def deactivate_hr_user(token: str | None, user_id: str) -> None:
    _require_admin(token)
    now = datetime.now(timezone.utc)
    with session_scope() as session:
        user = session.scalar(
            select(User).options(joinedload(User.role)).where(User.id == user_id)
        )
        if user is None or user.role.name != "hr":
            raise ValueError("HR user not found.")
        user.is_active = False
        session.execute(
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )


def _get_hr_user(session, user_id: str) -> User:
    user = session.get(User, user_id)
    if user is None or user.role.name != "hr":
        raise ValueError("HR user not found.")
    return user


def activate_hr_user(token: str | None, user_id: str) -> None:
    _require_admin(token)
    with session_scope() as session:
        _get_hr_user(session, user_id).is_active = True


def reset_hr_password(token: str | None, user_id: str, password: str) -> None:
    """Set a new password and log the user out everywhere."""
    _require_admin(token)
    password_hash = hash_password(password)
    with session_scope() as session:
        _get_hr_user(session, user_id).password_hash = password_hash
        session.execute(
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=datetime.now(timezone.utc))
        )

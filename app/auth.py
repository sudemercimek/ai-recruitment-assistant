"""Password verification and server-side, revocable login sessions."""
import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.config import SESSION_TTL_HOURS
from app.database import session_scope
from app.orm_models import Role, User, UserSession

PASSWORD_HASHER = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
_DUMMY_PASSWORD_HASH = PASSWORD_HASHER.hash(secrets.token_urlsafe(32))
_USERNAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,63}$")
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128


@dataclass(frozen=True)
class AuthenticatedUser:
    id: str
    username: str
    role: str


def normalize_username(username: str) -> str:
    normalized = username.strip().lower()
    if not _USERNAME_PATTERN.fullmatch(normalized):
        raise ValueError("Username must be 3-64 characters using letters, digits, dot, _ or -.")
    return normalized


def hash_password(password: str) -> str:
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must be {MIN_PASSWORD_LENGTH}-{MAX_PASSWORD_LENGTH} characters."
        )
    return PASSWORD_HASHER.hash(password)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def authenticate(username: str, password: str) -> str | None:
    """Return a raw session token on success; only its hash is persisted."""
    normalized = username.strip().lower()
    with session_scope() as session:
        user = session.scalar(
            select(User)
            .options(joinedload(User.role))
            .where(User.username == normalized)
        )
        stored_hash = user.password_hash if user else _DUMMY_PASSWORD_HASH
        try:
            password_matches = PASSWORD_HASHER.verify(stored_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            password_matches = False

        if user is None or not user.is_active or not password_matches:
            return None

        token = secrets.token_urlsafe(32)
        session.add(
            UserSession(
                token_hash=_token_hash(token),
                user_id=user.id,
                expires_at=datetime.now(timezone.utc)
                + timedelta(hours=SESSION_TTL_HOURS),
            )
        )
        return token


def get_current_user(token: str | None) -> AuthenticatedUser | None:
    if not token:
        return None
    with session_scope() as session:
        login_session = session.scalar(
            select(UserSession)
            .options(joinedload(UserSession.user).joinedload(User.role))
            .where(UserSession.token_hash == _token_hash(token))
        )
        if login_session is None or login_session.revoked_at is not None:
            return None

        expires_at = login_session.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            login_session.revoked_at = datetime.now(timezone.utc)
            return None

        user = login_session.user
        if not user.is_active:
            return None
        return AuthenticatedUser(user.id, user.username, user.role.name)


def revoke_session(token: str | None) -> None:
    if not token:
        return
    with session_scope() as session:
        login_session = session.get(UserSession, _token_hash(token))
        if login_session is not None and login_session.revoked_at is None:
            login_session.revoked_at = datetime.now(timezone.utc)


def bootstrap_admin(username: str, password: str) -> None:
    """Create the first Admin only; row-locking serializes concurrent attempts."""
    normalized = normalize_username(username)
    password_hash = hash_password(password)
    with session_scope() as session:
        admin_role = session.scalar(
            select(Role).where(Role.name == "admin").with_for_update()
        )
        if admin_role is None:
            raise RuntimeError("Roles are not initialized. Run Alembic migrations first.")
        existing_admin = session.scalar(
            select(User.id).where(User.role_id == admin_role.id).limit(1)
        )
        if existing_admin is not None:
            raise ValueError("An Admin account already exists.")
        session.add(
            User(
                id=uuid4().hex,
                username=normalized,
                email=None,
                password_hash=password_hash,
                role_id=admin_role.id,
                is_active=True,
            )
        )

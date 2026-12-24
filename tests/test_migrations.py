import json
from datetime import date, datetime, time, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from app.auth import authenticate, hash_password
from app.database import get_engine
from app.orm_models import User


ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


def _migration_database(tmp_path, monkeypatch):
    database_path = (tmp_path / "migration.db").as_posix()
    database_url = f"sqlite+pysqlite:///{database_path}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_INI))
    engine = create_engine(database_url)
    return config, engine


def _insert_legacy_users(engine, users):
    with engine.begin() as connection:
        connection.execute(
            text("INSERT INTO roles (id, name) VALUES (1, 'hr')")
        )
        for user_id, email, password_hash_value in users:
            connection.execute(
                text(
                    "INSERT INTO users "
                    "(id, email, password_hash, role_id, is_active) "
                    "VALUES (:id, :email, :password_hash, 1, 1)"
                ),
                {
                    "id": user_id,
                    "email": email,
                    "password_hash": password_hash_value,
                },
            )


def test_migration_preserves_long_mixed_case_legacy_user(tmp_path, monkeypatch):
    config, engine = _migration_database(tmp_path, monkeypatch)
    password = "Legacy-user-password-42!"
    email = f"Legacy{'x' * 70}@Example.com"
    authentication_engine = None

    try:
        command.upgrade(config, "0001_initial")
        _insert_legacy_users(engine, [("legacy-user", email, hash_password(password))])
        command.upgrade(config, "head")

        with engine.connect() as connection:
            user = connection.execute(
                text(
                    "SELECT id, email, username, is_active "
                    "FROM users WHERE id = 'legacy-user'"
                )
            ).one()
        username_column = next(
            column
            for column in inspect(engine).get_columns("users")
            if column["name"] == "username"
        )
        assert user.email == email
        assert user.username == email.lower()
        assert len(user.username) > 64
        assert user.is_active
        assert username_column["type"].length == User.__table__.c.username.type.length
        assert username_column["nullable"] is False
        assert any(
            constraint["name"] == "uq_users_username"
            for constraint in inspect(engine).get_unique_constraints("users")
        )

        get_engine.cache_clear()
        assert authenticate(email.upper(), password)
        authentication_engine = get_engine()
    finally:
        if authentication_engine is not None:
            authentication_engine.dispose()
        engine.dispose()
        get_engine.cache_clear()


def test_initial_username_backfill_rejects_case_collisions(tmp_path, monkeypatch):
    config, engine = _migration_database(tmp_path, monkeypatch)

    try:
        command.upgrade(config, "0001_initial")
        _insert_legacy_users(
            engine,
            [
                ("legacy-one", "Person@example.com", "hash-one"),
                ("legacy-two", "person@example.com", "hash-two"),
            ],
        )
        with pytest.raises(RuntimeError, match="differ only by letter case"):
            command.upgrade(config, "head")

        with engine.connect() as connection:
            users = connection.execute(
                text("SELECT id, email FROM users ORDER BY id")
            ).all()
            revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
        assert [(user.id, user.email) for user in users] == [
            ("legacy-one", "Person@example.com"),
            ("legacy-two", "person@example.com"),
        ]
        assert revision == "0001_initial"
    finally:
        engine.dispose()


def test_candidate_draft_migration_adds_fields_and_preserves_old_deadline(
    tmp_path, monkeypatch
):
    config, engine = _migration_database(tmp_path, monkeypatch)
    old_deadline = date(2026, 12, 20)

    try:
        command.upgrade(config, "0002_auth_sessions")
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO jobs "
                    "(id, title, description, required_skills, preferred_skills, "
                    "min_experience_years, active) "
                    "VALUES ('job-1', 'Engineer', '', '[]', '[]', 0, 1)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO candidates "
                    "(id, full_name, skills, experience_years, projects, summary, "
                    "source, cv_text) "
                    "VALUES ('candidate-1', 'Candidate', '[]', 0, '[]', '', 'uploaded', '')"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO interviews "
                    "(id, job_id, candidate_id, questions, status, answers, match_score) "
                    "VALUES ('interview-1', 'job-1', 'candidate-1', '[]', "
                    "'invited', '[]', 0)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO invitations "
                    "(interview_id, token_hash, deadline) "
                    "VALUES ('interview-1', :token_hash, :deadline)"
                ),
                {"token_hash": "a" * 64, "deadline": old_deadline.isoformat()},
            )

        command.upgrade(config, "head")

        with engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT interviews.draft_answers, invitations.deadline, "
                    "invitations.expires_at "
                    "FROM interviews JOIN invitations "
                    "ON interviews.id = invitations.interview_id "
                    "WHERE interviews.id = 'interview-1'"
                )
            ).one()
        stored_expiry = row.expires_at
        if isinstance(stored_expiry, str):
            stored_expiry = datetime.fromisoformat(stored_expiry)
        if stored_expiry.tzinfo is None:
            stored_expiry = stored_expiry.replace(tzinfo=timezone.utc)

        assert json.loads(row.draft_answers) == []
        assert row.deadline == old_deadline.isoformat()
        assert stored_expiry == datetime.combine(
            old_deadline, time.max, tzinfo=timezone.utc
        )

        columns = {
            column["name"]: column
            for table in ("interviews", "invitations")
            for column in inspect(engine).get_columns(table)
        }
        assert columns["draft_answers"]["nullable"] is False
        assert columns["expires_at"]["nullable"] is False
    finally:
        engine.dispose()

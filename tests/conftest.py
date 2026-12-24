import os

import pytest

from sqlalchemy import select

from app.auth import hash_password
from app.database import get_engine, session_scope
from app.models import Candidate, Job
from app.orm_models import Base, Role, User
from uuid import uuid4


@pytest.fixture(autouse=True)
def temp_database(tmp_path, monkeypatch):
    """Use a fresh schema per test, PostgreSQL in CI and SQLite locally."""
    database = os.getenv("TEST_DATABASE_URL")
    if not database:
        database = f"sqlite+pysqlite:///{tmp_path / 'test.db'}"
    monkeypatch.setenv("DATABASE_URL", database)
    get_engine.cache_clear()
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with session_scope() as session:
        session.add_all([Role(name="admin"), Role(name="hr")])
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    yield
    Base.metadata.drop_all(engine)
    engine.dispose()
    get_engine.cache_clear()


@pytest.fixture
def create_user():
    def create(username: str, role_name: str, password: str = "Test-only-Password-42!"):
        with session_scope() as session:
            role = session.scalar(select(Role).where(Role.name == role_name))
            user = User(
                id=uuid4().hex,
                username=username,
                email=None,
                password_hash=hash_password(password),
                role_id=role.id,
                is_active=True,
            )
            session.add(user)
            session.flush()
            return user.id

    return create


@pytest.fixture
def job():
    return Job(
        title="Junior AI Engineer",
        required_skills=["Python", "SQL", "REST API", "LLM / Generative AI"],
        preferred_skills=["FastAPI", "Git/GitHub"],
    )


@pytest.fixture
def strong_candidate():
    return Candidate(
        full_name="Ada Strong",
        skills=["python", "SQL", "REST APIs", "LLMs", "FastAPI", "Git"],
        experience_years=2,
    )


@pytest.fixture
def weak_candidate():
    return Candidate(full_name="Bob Weak", skills=["API", "Excel"], experience_years=0)

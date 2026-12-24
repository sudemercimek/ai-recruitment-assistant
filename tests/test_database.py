import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.database import session_scope
from app.models import Candidate, Interview, InterviewQuestion, Job
from app.orm_models import Candidate as CandidateRecord
from app.orm_models import Interview as InterviewRecord
from app.orm_models import Job as JobRecord
from app.orm_models import Role, User
from app import repository


def test_orm_relationships_and_repository_crud(job, strong_candidate):
    repository.save_job(job)
    repository.save_candidate(strong_candidate)
    interview = Interview(
        job_id=job.id,
        candidate_id=strong_candidate.id,
        questions=[
            InterviewQuestion(question="Q1", related_skill="Python", reason="test")
        ],
    )
    repository.save_interview(interview)

    loaded = repository.get_interview(job.id, strong_candidate.id)
    assert loaded is not None
    assert loaded.questions[0].question == "Q1"
    assert repository.get_job(job.id).id == job.id
    assert repository.get_candidate(strong_candidate.id).id == strong_candidate.id
    assert CandidateRecord.interviews.property.back_populates == "candidate"
    assert JobRecord.interviews.property.back_populates == "job"
    assert InterviewRecord.candidate.property.back_populates == "interviews"


def test_failed_foreign_key_insert_rolls_back():
    with pytest.raises(IntegrityError):
        with session_scope() as session:
            session.add(
                InterviewRecord(
                    id="orphan",
                    job_id="missing-job",
                    candidate_id="missing-candidate",
                    questions=[],
                    status="questions_generated",
                    answers=[],
                    match_score=0,
                )
            )
    assert repository.list_interviews() == []


def test_connection_error_does_not_expose_database_details(monkeypatch):
    from sqlalchemy.exc import OperationalError

    import app.database as database

    def fail_to_connect(*_args, **_kwargs):
        raise OperationalError("connect", {}, Exception("secret-password"))

    monkeypatch.setattr(database, "get_engine", fail_to_connect)
    with pytest.raises(database.DatabaseUnavailableError) as error:
        with session_scope():
            pass
    assert "secret-password" not in str(error.value)


def test_model_tables_are_separate_from_pydantic_domain_models():
    assert Candidate.__module__ == "app.models"
    assert Job.__module__ == "app.models"
    assert Interview.__module__ == "app.models"


def test_user_has_a_role_relationship():
    with session_scope() as session:
        role = session.scalar(select(Role).where(Role.name == "hr"))
        user = User(
            id="hr-user",
            username="hr-user",
            email="hr@example.test",
            password_hash="hashed-value",
            role_id=role.id,
        )
        session.add(user)

    with session_scope() as session:
        loaded = session.get(User, "hr-user")
        assert loaded.role.name == "hr"



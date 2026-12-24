"""Read and write domain models through the shared SQLAlchemy session layer."""
import json
from datetime import date, datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session, contains_eager, joinedload

from app.config import MAX_ANSWER_CHARS, QUESTION_COUNT, ROOT
from app.database import session_scope
from app.models import Candidate as CandidateData
from app.models import Evaluation, Interview as InterviewData
from app.models import InterviewQuestion, Job as JobData
from app.orm_models import (
    Candidate as CandidateRecord,
    Invitation,
    Interview as InterviewRecord,
    Job as JobRecord,
)


def _candidate_data(record: CandidateRecord) -> CandidateData:
    return CandidateData(
        id=record.id,
        full_name=record.full_name,
        email=record.email,
        skills=record.skills,
        experience_years=record.experience_years,
        education=record.education,
        projects=record.projects,
        summary=record.summary,
        source=record.source,
        cv_text=record.cv_text,
    )


def _job_data(record: JobRecord) -> JobData:
    return JobData(
        id=record.id,
        title=record.title,
        description=record.description,
        required_skills=record.required_skills,
        preferred_skills=record.preferred_skills,
        min_experience_years=record.min_experience_years,
        active=record.active,
    )


def _interview_data(record: InterviewRecord) -> InterviewData:
    invitation = record.invitation
    draft_answers = record.draft_answers or []
    if not draft_answers and record.status in ("questions_generated", "invited"):
        draft_answers = [""] * len(record.questions)
    return InterviewData(
        id=record.id,
        job_id=record.job_id,
        candidate_id=record.candidate_id,
        questions=[InterviewQuestion.model_validate(item) for item in record.questions],
        status=record.status,
        token_hash=invitation.token_hash if invitation else None,
        deadline=invitation.deadline if invitation else None,
        expires_at=invitation.expires_at if invitation else None,
        invitation_revoked_at=invitation.revoked_at if invitation else None,
        draft_answers=draft_answers,
        answers=record.answers,
        submitted_at=record.submitted_at,
        match_score=record.match_score,
        evaluation=Evaluation.model_validate(record.evaluation)
        if record.evaluation
        else None,
        hr_score=record.hr_score,
        hr_notes=record.hr_notes or "",
    )


def list_candidates() -> list[CandidateData]:
    with session_scope() as session:
        records = session.scalars(
            select(CandidateRecord).order_by(CandidateRecord.full_name)
        ).all()
        return [_candidate_data(record) for record in records]


def get_candidate(candidate_id: str) -> CandidateData | None:
    with session_scope() as session:
        record = session.get(CandidateRecord, candidate_id)
        return _candidate_data(record) if record else None


def save_candidate(candidate: CandidateData) -> None:
    with session_scope() as session:
        record = session.get(CandidateRecord, candidate.id)
        if record is None:
            record = CandidateRecord(id=candidate.id)
            session.add(record)
        record.full_name = candidate.full_name
        record.email = candidate.email
        record.skills = candidate.skills
        record.experience_years = candidate.experience_years
        record.education = candidate.education
        record.projects = candidate.projects
        record.summary = candidate.summary
        record.source = candidate.source
        record.cv_text = candidate.cv_text


def delete_candidate(candidate_id: str) -> None:
    with session_scope() as session:
        record = session.get(CandidateRecord, candidate_id)
        if record is not None:
            session.delete(record)


def list_jobs(active_only: bool = False) -> list[JobData]:
    statement = select(JobRecord)
    if active_only:
        statement = statement.where(JobRecord.active.is_(True))
    with session_scope() as session:
        records = session.scalars(statement.order_by(JobRecord.title)).all()
        return [_job_data(record) for record in records]


def get_job(job_id: str) -> JobData | None:
    with session_scope() as session:
        record = session.get(JobRecord, job_id)
        return _job_data(record) if record else None


def save_job(job: JobData) -> None:
    with session_scope() as session:
        record = session.get(JobRecord, job.id)
        if record is None:
            record = JobRecord(id=job.id)
            session.add(record)
        record.title = job.title
        record.description = job.description
        record.required_skills = job.required_skills
        record.preferred_skills = job.preferred_skills
        record.min_experience_years = job.min_experience_years
        record.active = job.active


def delete_job(job_id: str) -> None:
    with session_scope() as session:
        record = session.get(JobRecord, job_id)
        if record is not None:
            session.delete(record)


def list_interviews(job_id: str | None = None) -> list[InterviewData]:
    statement = select(InterviewRecord).options(joinedload(InterviewRecord.invitation))
    if job_id:
        statement = statement.where(InterviewRecord.job_id == job_id)
    with session_scope() as session:
        records = session.scalars(statement).all()
        return [_interview_data(record) for record in records]


def get_interview(job_id: str, candidate_id: str) -> InterviewData | None:
    statement = (
        select(InterviewRecord)
        .options(joinedload(InterviewRecord.invitation))
        .where(
            InterviewRecord.job_id == job_id,
            InterviewRecord.candidate_id == candidate_id,
        )
    )
    with session_scope() as session:
        record = session.scalar(statement)
        return _interview_data(record) if record else None


def get_interview_by_token_hash(token_hash: str) -> InterviewData | None:
    now = datetime.now(timezone.utc)
    statement = (
        select(InterviewRecord)
        .join(InterviewRecord.invitation)
        .options(contains_eager(InterviewRecord.invitation))
        .where(
            Invitation.token_hash == token_hash,
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > now,
            InterviewRecord.status == "invited",
        )
    )
    with session_scope() as session:
        record = session.scalar(statement)
        return _interview_data(record) if record else None


def save_invitation(
    interview_id: str,
    token_hash: str,
    deadline: date,
    expires_at: datetime,
) -> None:
    with session_scope() as session:
        invitation = session.scalar(
            select(Invitation)
            .where(Invitation.interview_id == interview_id)
            .with_for_update()
        )
        record = session.scalar(
            select(InterviewRecord)
            .where(InterviewRecord.id == interview_id)
            .with_for_update()
        )
        if record is None:
            raise ValueError("Interview not found.")
        if record.status in ("submitted", "evaluated"):
            raise ValueError("The candidate has already submitted answers.")

        if invitation is None:
            invitation = Invitation(interview_id=interview_id)
            session.add(invitation)
        invitation.token_hash = token_hash
        invitation.deadline = deadline
        invitation.expires_at = expires_at
        invitation.revoked_at = None
        record.status = "invited"


def revoke_invitation(interview_id: str) -> bool:
    with session_scope() as session:
        invitation = session.scalar(
            select(Invitation)
            .where(Invitation.interview_id == interview_id)
            .with_for_update()
        )
        if invitation is None or invitation.revoked_at is not None:
            return False
        invitation.revoked_at = datetime.now(timezone.utc).replace(tzinfo=None)
        return True


def _active_interview_for_token(
    session: Session, token_hash: str
) -> tuple[Invitation, InterviewRecord]:
    invitation = session.scalar(
        select(Invitation)
        .where(Invitation.token_hash == token_hash)
        .with_for_update()
    )
    if invitation is None:
        raise ValueError("This link is not valid.")
    if invitation.revoked_at is not None:
        raise ValueError("This link has been revoked.")

    record = session.scalar(
        select(InterviewRecord)
        .where(InterviewRecord.id == invitation.interview_id)
        .with_for_update()
    )
    if record is None:
        raise ValueError("This link is not valid.")
    if record.status != "invited":
        raise ValueError("Answers for this interview were already submitted.")

    expires_at = invitation.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= datetime.now(timezone.utc):
        raise ValueError("This link has expired.")
    return invitation, record


def save_interview_draft(token_hash: str, question_index: int, answer: str) -> None:
    with session_scope() as session:
        _invitation, record = _active_interview_for_token(session, token_hash)
        if question_index < 0 or question_index >= len(record.questions):
            raise ValueError("Invalid question.")

        draft_answers = list(record.draft_answers or [])
        if len(draft_answers) != len(record.questions):
            draft_answers = [""] * len(record.questions)
        draft_answers[question_index] = answer

        result = session.execute(
            update(InterviewRecord)
            .where(
                InterviewRecord.id == record.id,
                InterviewRecord.status == "invited",
            )
            .values(draft_answers=draft_answers)
        )
        if result.rowcount != 1:
            raise ValueError("Answers for this interview were already submitted.")


def submit_interview_answers(token_hash: str) -> None:
    with session_scope() as session:
        invitation, record = _active_interview_for_token(session, token_hash)
        draft_answers = list(record.draft_answers or [])
        if (
            len(record.questions) != QUESTION_COUNT
            or len(draft_answers) != QUESTION_COUNT
        ):
            raise ValueError(f"Please answer all {QUESTION_COUNT} questions.")

        answers = [answer.strip() for answer in draft_answers]
        if any(not answer for answer in answers):
            raise ValueError(f"Please answer all {QUESTION_COUNT} questions.")
        if any(len(answer) > MAX_ANSWER_CHARS for answer in answers):
            raise ValueError(
                f"Each answer can have at most {MAX_ANSWER_CHARS} characters."
            )

        now = datetime.now(timezone.utc)
        result = session.execute(
            update(InterviewRecord)
            .where(
                InterviewRecord.id == record.id,
                InterviewRecord.status == "invited",
            )
            .values(
                answers=answers,
                draft_answers=[],
                status="submitted",
                submitted_at=now.replace(tzinfo=None),
            )
        )
        if result.rowcount != 1:
            raise ValueError("Answers for this interview were already submitted.")

        revoked = session.execute(
            update(Invitation)
            .where(
                Invitation.interview_id == record.id,
                Invitation.token_hash == token_hash,
                Invitation.revoked_at.is_(None),
            )
            .values(revoked_at=now.replace(tzinfo=None))
        )
        if revoked.rowcount != 1:
            raise ValueError("This link is no longer valid.")


def save_interview(interview: InterviewData) -> InterviewData:
    with session_scope() as session:
        record = session.get(InterviewRecord, interview.id)
        if record is None:
            record = session.scalar(
                select(InterviewRecord)
                .options(joinedload(InterviewRecord.invitation))
                .where(
                    InterviewRecord.job_id == interview.job_id,
                    InterviewRecord.candidate_id == interview.candidate_id,
                )
            )
        if record is None:
            record = InterviewRecord(id=interview.id)
            session.add(record)
        record.job_id = interview.job_id
        record.candidate_id = interview.candidate_id
        record.questions = [question.model_dump() for question in interview.questions]
        record.status = interview.status
        record.draft_answers = (
            interview.draft_answers
            if interview.draft_answers
            else (
                [""] * len(interview.questions)
                if interview.status in ("questions_generated", "invited")
                else []
            )
        )
        record.answers = interview.answers
        record.submitted_at = interview.submitted_at
        record.match_score = interview.match_score
        record.evaluation = (
            interview.evaluation.model_dump(mode="json")
            if interview.evaluation
            else None
        )

        if interview.token_hash and interview.deadline and interview.expires_at:
            invitation = session.get(Invitation, interview.id)
            if invitation is None:
                invitation = Invitation(interview_id=record.id)
                session.add(invitation)
            invitation.token_hash = interview.token_hash
            invitation.deadline = interview.deadline
            invitation.expires_at = interview.expires_at
            invitation.revoked_at = interview.invitation_revoked_at
            record.invitation = invitation
        elif record.invitation is not None:
            session.delete(record.invitation)

        session.flush()
        saved = _interview_data(record)
    return saved


def save_hr_review(interview_id: str, score: int | None, notes: str) -> None:
    with session_scope() as session:
        record = session.get(InterviewRecord, interview_id)
        if record is None or record.status not in ("submitted", "evaluated"):
            raise ValueError("Only submitted interviews can be reviewed.")
        if score is not None and not 0 <= score <= 100:
            raise ValueError("The HR score must be between 0 and 100.")
        record.hr_score = score
        record.hr_notes = notes.strip()


def load_sample_data() -> None:
    """Load synthetic candidates and jobs from data/sample_data.json."""
    sample = json.loads((ROOT / "data" / "sample_data.json").read_text("utf-8"))
    for item in sample["candidates"]:
        save_candidate(CandidateData(source="synthetic", **item))
    for item in sample["jobs"]:
        save_job(JobData(**item))

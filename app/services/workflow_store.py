import hashlib
import hmac
import json
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.models.job import JobDescription
from app.services.evaluation_service import InterviewEvaluation
from app.services.interview_service import InterviewQuestionSet


class InterviewWorkflow(BaseModel):
    job_id: str
    candidate_id: str
    candidate_name: str
    questions: InterviewQuestionSet
    job_fingerprint: str = ""
    answers: list[str] = Field(default_factory=list)
    status: Literal[
        "questions_generated",
        "invited",
        "submitted",
        "evaluated",
    ] = "questions_generated"
    invite_token_hash: str | None = None
    invite_created_at: datetime | None = None
    invite_sent_at: datetime | None = None
    invite_deadline: date | None = None
    submitted_at: datetime | None = None
    evaluation: InterviewEvaluation | None = None
    job_match_score: float
    score_breakdown: dict[str, float]
    evidence: dict


def job_fingerprint(job: JobDescription) -> str:
    canonical_job = json.dumps(
        job.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical_job.encode("utf-8")).hexdigest()


def load_workflows(file_path: str | Path) -> list[InterviewWorkflow]:
    path = Path(file_path)
    if not path.exists():
        return []

    with path.open("r", encoding="utf-8") as file:
        raw_records = json.load(file)
    if not isinstance(raw_records, list):
        raise ValueError("Interview data must be a JSON list.")

    return [InterviewWorkflow.model_validate(record) for record in raw_records]


def save_workflows(
    file_path: str | Path,
    workflows: list[InterviewWorkflow],
) -> None:
    path = Path(file_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            [workflow.model_dump(mode="json") for workflow in workflows],
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def workflow_for(
    workflows: list[InterviewWorkflow],
    job_id: str,
    candidate_id: str,
) -> InterviewWorkflow | None:
    return next(
        (
            workflow
            for workflow in workflows
            if workflow.job_id == job_id
            and workflow.candidate_id == candidate_id
        ),
        None,
    )


def workflow_for_invite_token(
    workflows: list[InterviewWorkflow],
    token: str,
) -> InterviewWorkflow | None:
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return next(
        (
            workflow
            for workflow in workflows
            if workflow.invite_token_hash
            and hmac.compare_digest(workflow.invite_token_hash, token_hash)
        ),
        None,
    )


def upsert_workflow(
    workflows: list[InterviewWorkflow],
    updated: InterviewWorkflow,
) -> list[InterviewWorkflow]:
    result = [
        workflow
        for workflow in workflows
        if not (
            workflow.job_id == updated.job_id
            and workflow.candidate_id == updated.candidate_id
        )
    ]
    result.append(updated)
    return result

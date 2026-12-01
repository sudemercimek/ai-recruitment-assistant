import hashlib
import secrets
from datetime import date, datetime, timezone

from app.services.workflow_store import InterviewWorkflow


def issue_invitation(
    workflow: InterviewWorkflow,
    deadline: date,
) -> tuple[InterviewWorkflow, str]:
    if workflow.status == "submitted" or workflow.submitted_at is not None:
        raise ValueError("A submitted interview invitation cannot be replaced.")
    if deadline < date.today():
        raise ValueError("The invitation deadline cannot be in the past.")
    token = secrets.token_urlsafe(32)
    updated = workflow.model_copy(
        update={
            "invite_token_hash": hashlib.sha256(
                token.encode("utf-8")
            ).hexdigest(),
            "invite_created_at": datetime.now(timezone.utc),
            "invite_sent_at": None,
            "invite_deadline": deadline,
            "submitted_at": None,
            "answers": [],
            "evaluation": None,
            "status": "invited",
        }
    )
    return updated, token


def invitation_is_expired(workflow: InterviewWorkflow, today: date | None = None) -> bool:
    if not workflow.invite_deadline:
        return False
    return (today or date.today()) > workflow.invite_deadline


def submit_candidate_answers(
    workflow: InterviewWorkflow,
    answers: list[str],
) -> InterviewWorkflow:
    if workflow.status == "submitted" or workflow.submitted_at is not None:
        raise ValueError("This invitation has already been submitted.")
    if workflow.status != "invited" or not workflow.invite_token_hash:
        raise ValueError("This interview invitation is not active.")
    if invitation_is_expired(workflow):
        raise ValueError("This interview invitation has expired.")
    if len(answers) != 10:
        raise ValueError("The submitted form must contain exactly 10 answers.")
    missing_answers = [
        str(index)
        for index, answer in enumerate(answers, start=1)
        if not answer.strip()
    ]
    if missing_answers:
        raise ValueError(
            "Please answer every question before submitting. Missing answers: "
            + ", ".join(missing_answers)
        )

    return workflow.model_copy(
        update={
            "answers": answers,
            "submitted_at": datetime.now(timezone.utc),
            "status": "submitted",
            "evaluation": None,
        }
    )


def mark_invitation_sent(workflow: InterviewWorkflow) -> InterviewWorkflow:
    if workflow.status != "invited" or not workflow.invite_token_hash:
        raise ValueError("Cannot mark an inactive invitation as sent.")
    return workflow.model_copy(
        update={"invite_sent_at": datetime.now(timezone.utc)}
    )

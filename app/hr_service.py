"""Server-side authorization boundary for Streamlit HR operations."""
from app import evaluation, interview, repository
from app.auth import AuthenticatedUser, get_current_user
from app.extractor import extract_profile
from app.evaluation import Recommendation
from app.models import Candidate, ExtractedProfile, Interview, Job


def require_hr_user(token: str | None) -> AuthenticatedUser:
    user = get_current_user(token)
    if user is None:
        raise PermissionError("A valid login is required.")
    if user.role not in {"admin", "hr"}:
        raise PermissionError("HR access is required.")
    return user


def list_jobs(token: str | None, active_only: bool = False) -> list[Job]:
    require_hr_user(token)
    return repository.list_jobs(active_only=active_only)


def save_job(token: str | None, job: Job) -> None:
    require_hr_user(token)
    repository.save_job(job)


def delete_job(token: str | None, job_id: str) -> None:
    require_hr_user(token)
    repository.delete_job(job_id)


def list_candidates(token: str | None) -> list[Candidate]:
    require_hr_user(token)
    return repository.list_candidates()


def save_candidate(token: str | None, candidate: Candidate) -> None:
    require_hr_user(token)
    repository.save_candidate(candidate)


def delete_candidate(token: str | None, candidate_id: str) -> None:
    require_hr_user(token)
    repository.delete_candidate(candidate_id)


def list_interviews(token: str | None, job_id: str | None = None) -> list[Interview]:
    require_hr_user(token)
    return repository.list_interviews(job_id)


def get_interview(
    token: str | None, job_id: str, candidate_id: str
) -> Interview | None:
    require_hr_user(token)
    return repository.get_interview(job_id, candidate_id)


def load_sample_data(token: str | None) -> None:
    require_hr_user(token)
    repository.load_sample_data()


def extract_candidate_profile(token: str | None, cv_text: str) -> ExtractedProfile:
    require_hr_user(token)
    return extract_profile(cv_text)


def generate_interview_questions(
    token: str | None, candidate: Candidate, job: Job
) -> Interview:
    require_hr_user(token)
    return interview.generate_questions(candidate, job)


def create_interview_invitation(token: str | None, interview_data: Interview) -> str:
    require_hr_user(token)
    return interview.create_invitation(interview_data)


def revoke_interview_invitation(token: str | None, interview_id: str) -> bool:
    require_hr_user(token)
    return interview.revoke_invitation(interview_id)


def evaluate_candidate_interview(
    token: str | None,
    candidate: Candidate,
    job: Job,
    interview_data: Interview,
) -> Interview:
    require_hr_user(token)
    return evaluation.evaluate_interview(candidate, job, interview_data)


def get_recommendations(token: str | None, job_id: str) -> list[Recommendation]:
    require_hr_user(token)
    return evaluation.recommend(job_id)


def save_hr_review(
    token: str | None, interview_id: str, score: int | None, notes: str
) -> None:
    require_hr_user(token)
    repository.save_hr_review(interview_id, score, notes)

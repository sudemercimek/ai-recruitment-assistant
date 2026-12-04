"""Read and write candidates, jobs and interviews."""
import json

from app.config import ROOT
from app.database import connect
from app.models import Candidate, Interview, Job


# ---------- candidates ----------
def list_candidates() -> list[Candidate]:
    with connect() as db:
        rows = db.execute("SELECT data FROM candidates ORDER BY full_name").fetchall()
    return [Candidate.model_validate_json(row[0]) for row in rows]


def get_candidate(candidate_id: str) -> Candidate | None:
    with connect() as db:
        row = db.execute(
            "SELECT data FROM candidates WHERE id = ?", (candidate_id,)
        ).fetchone()
    return Candidate.model_validate_json(row[0]) if row else None


def save_candidate(candidate: Candidate) -> None:
    with connect() as db:
        db.execute(
            "INSERT OR REPLACE INTO candidates (id, full_name, data) VALUES (?, ?, ?)",
            (candidate.id, candidate.full_name, candidate.model_dump_json()),
        )


def delete_candidate(candidate_id: str) -> None:
    with connect() as db:
        db.execute("DELETE FROM interviews WHERE candidate_id = ?", (candidate_id,))
        db.execute("DELETE FROM candidates WHERE id = ?", (candidate_id,))


# ---------- jobs ----------
def list_jobs(active_only: bool = False) -> list[Job]:
    query = "SELECT data FROM jobs"
    if active_only:
        query += " WHERE active = 1"
    with connect() as db:
        rows = db.execute(query + " ORDER BY title").fetchall()
    return [Job.model_validate_json(row[0]) for row in rows]


def get_job(job_id: str) -> Job | None:
    with connect() as db:
        row = db.execute("SELECT data FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return Job.model_validate_json(row[0]) if row else None


def save_job(job: Job) -> None:
    with connect() as db:
        db.execute(
            "INSERT OR REPLACE INTO jobs (id, title, active, data) VALUES (?, ?, ?, ?)",
            (job.id, job.title, int(job.active), job.model_dump_json()),
        )


def delete_job(job_id: str) -> None:
    with connect() as db:
        db.execute("DELETE FROM interviews WHERE job_id = ?", (job_id,))
        db.execute("DELETE FROM jobs WHERE id = ?", (job_id,))


# ---------- interviews ----------
def list_interviews(job_id: str | None = None) -> list[Interview]:
    query, params = "SELECT data FROM interviews", ()
    if job_id:
        query, params = query + " WHERE job_id = ?", (job_id,)
    with connect() as db:
        rows = db.execute(query, params).fetchall()
    return [Interview.model_validate_json(row[0]) for row in rows]


def get_interview(job_id: str, candidate_id: str) -> Interview | None:
    with connect() as db:
        row = db.execute(
            "SELECT data FROM interviews WHERE job_id = ? AND candidate_id = ?",
            (job_id, candidate_id),
        ).fetchone()
    return Interview.model_validate_json(row[0]) if row else None


def get_interview_by_token_hash(token_hash: str) -> Interview | None:
    with connect() as db:
        row = db.execute(
            "SELECT data FROM interviews WHERE token_hash = ?", (token_hash,)
        ).fetchone()
    return Interview.model_validate_json(row[0]) if row else None


def save_interview(interview: Interview) -> None:
    with connect() as db:
        db.execute(
            "INSERT OR REPLACE INTO interviews "
            "(id, job_id, candidate_id, status, token_hash, data) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                interview.id,
                interview.job_id,
                interview.candidate_id,
                interview.status,
                interview.token_hash,
                interview.model_dump_json(),
            ),
        )


# ---------- sample data ----------
def load_sample_data() -> None:
    """Load the synthetic candidates and jobs from data/sample_data.json."""
    sample = json.loads((ROOT / "data" / "sample_data.json").read_text("utf-8"))
    for item in sample["candidates"]:
        save_candidate(Candidate(source="synthetic", **item))
    for item in sample["jobs"]:
        save_job(Job(**item))

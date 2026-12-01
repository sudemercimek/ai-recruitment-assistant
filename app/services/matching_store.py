import hashlib
import json
from pathlib import Path

from app.services.candidate_scoring import score_candidate


SCORING_VERSION = "semantic-skill-matching-v2"


def _fingerprint(candidate_data: dict, job_data: dict) -> str:
    canonical = json.dumps(
        {
            "scoring_version": SCORING_VERSION,
            "candidate": candidate_data,
            "job": job_data,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def refresh_matching_scores(
    candidate_records: list[dict],
    jobs: list[dict],
    file_path: str | Path,
) -> dict[tuple[str, str], dict]:
    path = Path(file_path)
    if path.exists():
        try:
            stored_records = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise ValueError("Matching score data is invalid JSON.") from error
        if not isinstance(stored_records, list) or any(
            not isinstance(record, dict)
            or not isinstance(record.get("candidate_id"), str)
            or not isinstance(record.get("job_id"), str)
            or not isinstance(record.get("fingerprint"), str)
            or not isinstance(record.get("score"), dict)
            for record in stored_records
        ):
            raise ValueError("Matching score data has an invalid record format.")
    else:
        stored_records = []

    stored = {
        (record["candidate_id"], record["job_id"]): record
        for record in stored_records
    }
    fresh_records = []
    fresh_scores = {}
    for candidate_record in candidate_records:
        candidate_id = candidate_record["candidate_id"]
        candidate = candidate_record["profile"]
        candidate_data = candidate.model_dump(mode="json")
        for job_record in jobs:
            job_id = job_record["id"]
            job = job_record["job"]
            job_data = job.model_dump(mode="json")
            fingerprint = _fingerprint(candidate_data, job_data)
            key = (candidate_id, job_id)
            existing = stored.get(key)
            score = (
                existing["score"]
                if existing and existing["fingerprint"] == fingerprint
                else score_candidate(candidate, job)
            )
            fresh_records.append({
                "candidate_id": candidate_id,
                "job_id": job_id,
                "fingerprint": fingerprint,
                "score": score,
            })
            fresh_scores[key] = score

    if fresh_records != stored_records:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(fresh_records, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return fresh_scores

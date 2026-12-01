import json
import uuid
from pathlib import Path

from app.models.candidate import CandidateProfile


_CANDIDATE_NAMESPACE = uuid.UUID("c07fc5f5-85d5-4db4-b0aa-0b41e8b533ea")
SUPPORTED_CV_EXTENSIONS = {".pdf", ".txt"}
_CANDIDATE_METADATA_KEYS = {
    "candidate_id",
    "source",
    "cv_path",
    "content_sha256",
}


def load_candidate_records(file_path: str | Path) -> list[dict]:
    path = Path(file_path)
    with path.open("r", encoding="utf-8") as file:
        raw_records = json.load(file)

    if not isinstance(raw_records, list):
        raise ValueError("Candidate data must be a JSON list.")

    records = []
    for index, raw in enumerate(raw_records):
        if not isinstance(raw, dict):
            raise ValueError("Each candidate record must be a JSON object.")

        profile = CandidateProfile.model_validate(raw)
        candidate_id = raw.get("candidate_id")
        if not isinstance(candidate_id, str) or not candidate_id.strip():
            fingerprint = json.dumps(
                profile.model_dump(), sort_keys=True, ensure_ascii=False
            )
            candidate_id = str(
                uuid.uuid5(
                    _CANDIDATE_NAMESPACE,
                    f"{index}:{fingerprint}",
                )
            )

        records.append({
            "candidate_id": candidate_id,
            "profile": profile,
            "cv_path": raw.get("cv_path"),
            "source": raw.get("source", "synthetic"),
            "content_sha256": raw.get("content_sha256"),
            "persist_metadata": any(
                raw.get(key)
                for key in ("candidate_id", "cv_path", "content_sha256")
            )
            or raw.get("source") not in (None, "synthetic"),
            "extra_fields": {
                key: value
                for key, value in raw.items()
                if key not in CandidateProfile.model_fields
                and key not in _CANDIDATE_METADATA_KEYS
            },
        })

    return records


def save_candidate_records(
    file_path: str | Path,
    records: list[dict],
) -> None:
    serialized = []
    for record in records:
        profile = record["profile"]
        if not isinstance(profile, CandidateProfile):
            profile = CandidateProfile.model_validate(profile)

        extra_fields = record.get("extra_fields", {})
        if not isinstance(extra_fields, dict):
            raise ValueError("Candidate extra fields must be a JSON object.")

        raw = dict(extra_fields)
        raw.update(profile.model_dump())
        persist_metadata = record.get("persist_metadata", True)
        if persist_metadata:
            raw["candidate_id"] = record["candidate_id"]
            raw["source"] = record.get("source", "synthetic")
        if record.get("cv_path"):
            raw["cv_path"] = record["cv_path"]
        if record.get("content_sha256"):
            raw["content_sha256"] = record["content_sha256"]
        serialized.append(raw)

    path = Path(file_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(serialized, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def save_original_cv(
    content: bytes,
    extension: str,
    candidate_id: str,
    storage_dir: str | Path,
    project_root: str | Path,
) -> str:
    normalized_extension = extension.casefold()
    if normalized_extension not in SUPPORTED_CV_EXTENSIONS:
        raise ValueError("Only PDF and TXT CV files are supported.")
    if not content:
        raise ValueError("CV file is empty.")
    if not candidate_id or any(
        character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"
        for character in candidate_id
    ):
        raise ValueError("Invalid candidate identifier.")

    root = Path(project_root).resolve()
    directory = Path(storage_dir).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    try:
        directory.relative_to(root)
    except ValueError as error:
        raise ValueError("CV storage must be inside the project directory.") from error

    path = directory / f"{candidate_id}{normalized_extension}"
    path.write_bytes(content)
    return path.relative_to(root).as_posix()

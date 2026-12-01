import html
import hashlib
import json
import os
import re
import uuid
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import streamlit as st
from pydantic import ValidationError
from pypdf.errors import PdfReadError

from app.models.job import JobDescription
from app.services.candidate_store import (
    load_candidate_records,
    save_candidate_records,
    save_original_cv,
)
from app.services.candidate_loader import load_candidates
from app.services.candidate_scoring import score_candidate
from app.services.document import extract_text_from_file
from app.services.email_service import send_interview_invitation, smtp_settings_from_env
from app.services.evaluation_service import (
    RUBRIC,
    evaluation_score,
    evaluate_interview_answers,
    recommend_top_candidates,
)
from app.services.gemini_config import GeminiRequestError
from app.services.interview_service import (
    InterviewQuestionSet,
    generate_interview_questions,
)
from app.services.matching_store import refresh_matching_scores
from app.services.invitation_service import (
    invitation_is_expired,
    issue_invitation,
    mark_invitation_sent,
    submit_candidate_answers,
)
from app.services.profile_extractor import extract_candidate_profile
from app.services.text_normalization import normalize_for_matching
from app.services.workflow_store import (
    InterviewWorkflow,
    job_fingerprint,
    load_workflows,
    save_workflows,
    upsert_workflow,
    workflow_for,
    workflow_for_invite_token,
)


PROJECT_ROOT = Path(__file__).resolve().parent
CANDIDATES_FILE = PROJECT_ROOT / "data" / "candidates.json"
JOBS_FILE = PROJECT_ROOT / "data" / "jobs.json"
INTERVIEWS_FILE = PROJECT_ROOT / "data" / "interviews.json"
MATCHING_SCORES_FILE = PROJECT_ROOT / "data" / "matching_scores.json"
CV_DIRECTORY = PROJECT_ROOT / "data" / "cvs"

NAVIGATION = (
    "Overview",
    "Job Listings",
    "Candidate Pool",
    "Interview Process",
    "Evaluation & Recommendations",
    "Settings",
)


def load_jobs() -> list[dict]:
    with JOBS_FILE.open("r", encoding="utf-8") as file:
        records = json.load(file)

    if not isinstance(records, list):
        raise ValueError("Jobs data must be a JSON list.")

    jobs = []
    for record in records:
        if not isinstance(record, dict) or not record.get("id"):
            raise ValueError("Each job must have an id and job details.")

        job = JobDescription.model_validate(
            {key: value for key, value in record.items()
             if key not in {"id", "active"}}
        )
        jobs.append({
            "id": str(record["id"]),
            "job": job,
            "active": record.get("active", True) is True,
            "metadata": {
                key: value
                for key, value in record.items()
                if key not in {"id", "active"} | set(JobDescription.model_fields)
            },
        })

    return jobs


def save_jobs(jobs: list[dict]) -> None:
    records = [
        {
            "id": item["id"],
            "active": item["active"],
            **item.get("metadata", {}),
            **item["job"].model_dump(),
        }
        for item in jobs
    ]
    JOBS_FILE.write_text(
        json.dumps(records, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def parse_skills(value: str) -> list[str]:
    skills = []
    seen = set()
    for item in re.split(r"[,\n]", value):
        skill = item.strip()
        normalized = skill.casefold()
        if skill and normalized not in seen:
            skills.append(skill)
            seen.add(normalized)
    return skills


def set_page(page: str) -> None:
    st.session_state.page_view = page


def navigate_back(page: str) -> None:
    st.session_state.navigation_selection = (
        "Job Listings" if page == "job_details" else page
    )
    st.session_state.page_view = page
    st.session_state.editing_job_id = None
    st.session_state.pending_delete_id = None
    if page == "job_details":
        st.session_state.selected_job_id = st.session_state.get("profile_job_id")
    else:
        st.session_state.selected_job_id = None
        clear_query_parameter("job_id")


def render_back_button(label: str, page: str, key: str) -> None:
    st.button(label, key=key, on_click=navigate_back, args=(page,))


def on_navigation_change() -> None:
    st.session_state.page_view = st.session_state.navigation_selection
    st.session_state.selected_job_id = None
    st.session_state.editing_job_id = None
    st.session_state.pending_delete_id = None
    clear_query_parameter("job_id")


def clear_query_parameter(name: str) -> None:
    try:
        del st.query_params[name]
    except KeyError:
        pass


def candidate_name_matches(query: str, candidate_name: str) -> bool:
    return normalize_for_matching(query) in normalize_for_matching(candidate_name)


def matching_score(candidate_id: str, job_id: str) -> dict | None:
    return st.session_state.get("matching_scores", {}).get((candidate_id, job_id))


def rank_candidates_for_job(
    candidates: list,
    candidate_records: list[dict],
    job_id: str,
) -> list[dict]:
    ranked = []
    unavailable = 0
    for candidate_index, (_, record) in enumerate(
        zip(candidates, candidate_records)
    ):
        score = matching_score(record["candidate_id"], job_id)
        if score is None:
            unavailable += 1
            continue
        ranked.append({
            **score,
            "candidate_id": record["candidate_id"],
            "candidate_index": candidate_index,
        })
    if unavailable:
        st.warning(
            f"Matching score is unavailable for {unavailable} candidate(s). "
            "Their scores are not shown as zero."
        )
    return sorted(
        ranked,
        key=lambda item: item["total_score"],
        reverse=True,
    )


def job_by_id(jobs: list[dict], job_id: str | None) -> dict | None:
    return next((item for item in jobs if item["id"] == job_id), None)


def candidate_record_at(index: int, candidate) -> dict:
    try:
        with CANDIDATES_FILE.open("r", encoding="utf-8") as file:
            records = json.load(file)
        record = records[index]
    except (OSError, json.JSONDecodeError, IndexError, TypeError):
        return {}
    if (
        not isinstance(record, dict)
        or normalize_for_matching(record.get("full_name", ""))
        != normalize_for_matching(candidate.full_name)
    ):
        return {}
    return record


def process_cv_upload(
    filename: str,
    file_content: bytes,
    candidate_records: list[dict],
) -> dict:
    extension = Path(filename).suffix.casefold()
    if extension not in {".pdf", ".txt"}:
        raise ValueError("Only PDF and TXT CV files are supported.")
    if not file_content:
        raise ValueError("The uploaded CV is empty.")
    if len(file_content) > 10 * 1024 * 1024:
        raise ValueError("CV files must be 10 MB or smaller.")
    content_hash = hashlib.sha256(file_content).hexdigest()
    if any(
        record.get("content_sha256") == content_hash
        for record in candidate_records
    ):
        raise ValueError("This CV has already been added to the candidate pool.")
    if extension == ".pdf" and not file_content.startswith(b"%PDF-"):
        raise ValueError("The uploaded file is not a valid PDF.")

    extracted_text = extract_text_from_file(
        file_content,
        extension.lstrip("."),
    )
    if not extracted_text.strip():
        raise ValueError("No readable text was found in the CV.")

    profile = extract_candidate_profile(extracted_text)
    if not profile.full_name.strip():
        raise ValueError("Extracted candidate profile is missing a name.")

    existing_ids = {
        record.get("candidate_id")
        for record in candidate_records
        if record.get("candidate_id")
    }
    candidate_id = uuid.uuid4().hex
    while candidate_id in existing_ids:
        candidate_id = uuid.uuid4().hex
    relative_cv_path = save_original_cv(
        file_content,
        extension,
        candidate_id,
        CV_DIRECTORY,
        PROJECT_ROOT,
    )
    record = {
        "candidate_id": candidate_id,
        "profile": profile,
        "cv_path": relative_cv_path,
        "source": "uploaded_cv",
        "content_sha256": content_hash,
        "persist_metadata": True,
    }
    try:
        save_candidate_records(CANDIDATES_FILE, [*candidate_records, record])
    except OSError:
        saved_path = (PROJECT_ROOT / relative_cv_path).resolve()
        try:
            saved_path.relative_to(PROJECT_ROOT.resolve())
            saved_path.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass
        raise
    return record


def refresh_current_matching_scores(
    candidate_records: list[dict],
    jobs: list[dict],
) -> None:
    try:
        scores = refresh_matching_scores(
            candidate_records,
            jobs,
            MATCHING_SCORES_FILE,
        )
    except (OSError, ValueError) as error:
        raise RuntimeError(
            "Current candidate-job matching scores could not be updated."
        ) from error
    st.session_state["matching_scores"] = scores


def original_cv_path(index: int, candidate) -> Path | None:
    record = candidate_record_at(index, candidate)
    if record.get("source") != "uploaded_cv":
        return None

    candidate_id = record.get("candidate_id")
    if not isinstance(candidate_id, str) or not candidate_id:
        return None

    cv_reference = next(
        (
            record.get(key)
            for key in ("cv_path", "resume_path", "cv_file", "resume_file")
            if isinstance(record.get(key), str) and record.get(key).strip()
        ),
        None,
    )
    if not cv_reference:
        return None

    reference = Path(cv_reference)
    if reference.is_absolute():
        return None
    try:
        resolved = (PROJECT_ROOT / reference).resolve(strict=True)
        resolved.relative_to(PROJECT_ROOT.resolve())
    except (OSError, ValueError):
        return None
    if not resolved.is_file() or resolved.suffix.casefold() not in {".pdf", ".txt"}:
        return None
    if (
        resolved.parent != CV_DIRECTORY.resolve()
        or resolved.stem != candidate_id
    ):
        return None
    return resolved


def _restore_file(path: Path, contents: bytes | None) -> None:
    if contents is None:
        path.unlink(missing_ok=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)


def delete_candidate_by_id(
    candidate_id: str,
    candidate_records: list[dict],
    workflows: list[InterviewWorkflow],
) -> None:
    candidate_index = next(
        (
            index
            for index, record in enumerate(candidate_records)
            if record.get("candidate_id") == candidate_id
        ),
        None,
    )
    if candidate_index is None:
        raise LookupError("The selected candidate no longer exists.")

    deleted_record = candidate_records[candidate_index]
    cv_path = original_cv_path(
        candidate_index,
        deleted_record["profile"],
    )
    remaining_records = [
        record
        for index, record in enumerate(candidate_records)
        if index != candidate_index
    ]
    # Persist legacy synthetic IDs before list positions shift, keeping their
    # workflow associations stable after a candidate is removed.
    for record in remaining_records:
        record["persist_metadata"] = True
    remaining_workflows = [
        workflow
        for workflow in workflows
        if workflow.candidate_id != candidate_id
    ]

    candidate_backup = (
        CANDIDATES_FILE.read_bytes() if CANDIDATES_FILE.exists() else None
    )
    workflow_backup = (
        INTERVIEWS_FILE.read_bytes() if INTERVIEWS_FILE.exists() else None
    )
    try:
        save_candidate_records(CANDIDATES_FILE, remaining_records)
        save_workflows(INTERVIEWS_FILE, remaining_workflows)
        if cv_path:
            cv_path.unlink(missing_ok=True)
    except OSError:
        try:
            _restore_file(CANDIDATES_FILE, candidate_backup)
            _restore_file(INTERVIEWS_FILE, workflow_backup)
        except OSError as rollback_error:
            raise RuntimeError(
                "Candidate deletion failed and stored data could not be fully restored."
            ) from rollback_error
        raise


def open_candidate_profile(
    index: int,
    return_page: str,
    job_id: str | None = None,
) -> None:
    st.session_state.profile_candidate_index = index
    st.session_state.profile_return_page = return_page
    st.session_state.profile_job_id = job_id
    set_page("candidate_profile")


def map_ranked_candidate_indexes(
    candidates: list,
    job: JobDescription,
    ranked_candidates: list[dict],
) -> list[int | None]:
    if ranked_candidates and all(
        "candidate_index" in ranked for ranked in ranked_candidates
    ):
        return [ranked["candidate_index"] for ranked in ranked_candidates]

    indexes = []
    used = set()
    scored_candidates = [
        score_candidate(candidate, job) for candidate in candidates
    ]
    for ranked in ranked_candidates:
        index = next(
            (
                candidate_index
                for candidate_index, scored in enumerate(scored_candidates)
                if candidate_index not in used and scored == ranked
            ),
            None,
        )
        indexes.append(index)
        if index is not None:
            used.add(index)
    return indexes


def render_score_card(
    candidate: dict,
    rank: int,
    candidate_index: int | None,
    return_page: str,
    job_id: str,
) -> None:
    is_shortlisted = rank <= 5
    status = "SHORTLIST" if is_shortlisted else "RANKED CANDIDATE"
    st.markdown(
        f"""
        <div class="candidate-score-card {'shortlisted' if is_shortlisted else ''}">
          <div class="candidate-rank">#{rank} · {status}</div>
          <div class="candidate-name">{html.escape(candidate["full_name"])}</div>
          <div class="score-number">{candidate["total_score"]:.2f}
            <span>/ 100</span></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.progress(
        min(max(float(candidate["total_score"]) / 100, 0), 1),
        text=f"Match score · {candidate['total_score']:.2f} / 100",
    )
    if candidate_index is not None and st.button(
        f"View {candidate['full_name']} profile",
        key=f"profile_{job_id}_{candidate_index}",
        width="stretch",
    ):
        open_candidate_profile(candidate_index, return_page, job_id)
        st.rerun()

    breakdown = candidate["score_breakdown"]
    score_columns = st.columns(3)
    score_columns[0].metric(
        "Required skills", f"{breakdown['required_skills']:.2f} / 60"
    )
    score_columns[1].metric(
        "Experience", f"{breakdown['experience']:.2f} / 25"
    )
    score_columns[2].metric(
        "Preferred skills", f"{breakdown['preferred_skills']:.2f} / 15"
    )

    evidence = candidate["evidence"]
    with st.expander("Score evidence"):
        st.markdown("**Required skills**")
        st.write(
            "Matched: "
            + (", ".join(evidence["matched_required_skills"]) or "None")
        )
        st.write(
            "Not listed: "
            + (", ".join(evidence["not_listed_required_skills"]) or "None")
        )
        st.caption(
            "Not listed means the profile does not mention this skill; "
            "it is not proof the candidate lacks it."
        )
        st.markdown("**Preferred skills**")
        st.write(
            "Matched: "
            + (", ".join(evidence["matched_preferred_skills"]) or "None")
        )
        st.write(
            "Not listed: "
            + (", ".join(evidence["not_listed_preferred_skills"]) or "None")
        )
        st.caption(
            "Not listed means the profile does not mention this skill; "
            "it is not proof the candidate lacks it."
        )
        st.write(
            f"Reported experience: "
            f"{evidence['reported_experience_years']} years"
        )


def render_ranked_candidates(
    ranked_candidates: list[dict],
    candidates: list,
    job: JobDescription,
    search_key: str,
    score_key: str,
    return_page: str,
    job_id: str,
) -> None:
    st.subheader("Top 5 shortlist")
    shortlist = ranked_candidates[:5]
    candidate_indexes = map_ranked_candidate_indexes(
        candidates, job, ranked_candidates
    )
    if shortlist:
        columns = st.columns(min(len(shortlist), 5))
        for rank, candidate in enumerate(shortlist, start=1):
            with columns[rank - 1]:
                st.markdown(
                    f"""
                    <div class="shortlist-card">
                      <div class="shortlist-rank">SHORTLIST #{rank}</div>
                      <div class="shortlist-name">{html.escape(candidate["full_name"])}</div>
                      <div class="shortlist-score">{candidate["total_score"]:.2f}
                        <span>/ 100</span></div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                candidate_index = candidate_indexes[rank - 1]
                if candidate_index is not None and st.button(
                    f"View {candidate['full_name']} profile",
                    key=f"shortlist_profile_{job_id}_{candidate_index}",
                    width="stretch",
                ):
                    open_candidate_profile(
                        candidate_index, return_page, job_id
                    )
                    st.rerun()

    search_col, score_col = st.columns([2, 1])
    with search_col:
        search = st.text_input("Search candidates", key=search_key)
    with score_col:
        minimum_score = st.slider(
            "Minimum score",
            min_value=0,
            max_value=100,
            value=0,
            key=score_key,
        )

    filtered = [
        (rank, candidate, candidate_indexes[rank - 1])
        for rank, candidate in enumerate(ranked_candidates, start=1)
        if candidate_name_matches(search, candidate["full_name"])
        and candidate["total_score"] >= minimum_score
    ]
    st.caption(
        f"Showing {len(filtered)} of {len(ranked_candidates)} evaluated candidates. "
        "Shortlist above reflects the unfiltered ranking."
    )
    if not filtered:
        st.info("No candidates match these filters.")
        return

    for rank, candidate, candidate_index in filtered:
        with st.container(border=True):
            render_score_card(
                candidate,
                rank,
                candidate_index,
                return_page,
                job_id,
            )


def render_candidate_profile(
    candidates: list,
    candidate_records: list[dict],
    jobs: list[dict],
) -> None:
    index = st.session_state.get("profile_candidate_index")
    if not isinstance(index, int) or not 0 <= index < len(candidates):
        st.error("Candidate profile could not be found.")
        return_page = st.session_state.get("profile_return_page", "Candidate Pool")
        st.button(
            "Back to candidates",
            key="profile_missing_back",
            on_click=navigate_back,
            args=(return_page,),
        )
        return

    candidate = candidates[index]
    record = candidate_record_at(index, candidate)
    source_label = (
        "Uploaded CV"
        if record.get("source") == "uploaded_cv"
        else "Synthetic sample"
    )
    return_page = st.session_state.get("profile_return_page", "Candidate Pool")
    if return_page not in NAVIGATION and return_page != "job_details":
        return_page = "Candidate Pool"
    st.button(
        "← Back",
        key="candidate_profile_back",
        on_click=navigate_back,
        args=(return_page,),
    )

    st.markdown('<div class="eyebrow">CANDIDATE PROFILE</div>', unsafe_allow_html=True)
    st.title(candidate.full_name or "Bilgi bulunamadı")
    st.caption("Candidate profile information is shown from the available candidate data.")
    st.caption(f"Candidate source: {source_label}")

    contact_col, experience_col = st.columns(2)
    contact_col.markdown("**Email**")
    contact_col.write(candidate.email or record.get("email") or "Bilgi bulunamadı")
    contact_col.markdown("**Phone / contact**")
    contact_col.write(
        record.get("phone")
        or record.get("contact")
        or record.get("contact_info")
        or "Bilgi bulunamadı"
    )
    experience_col.markdown("**Experience**")
    if "experience_years" in record:
        experience_col.write(f"{candidate.experience_years:g} years")
    else:
        experience_col.write("Bilgi bulunamadı")

    st.markdown("**Technical skills**")
    st.write(", ".join(candidate.skills) or "Bilgi bulunamadı")
    st.markdown("**Education**")
    st.write(candidate.education or record.get("education") or "Bilgi bulunamadı")
    st.markdown("**Projects**")
    if candidate.projects:
        for project in candidate.projects:
            st.markdown(f"- {html.escape(project)}")
    else:
        st.write("Bilgi bulunamadı")

    prior_experience = (
        record.get("previous_experience")
        or record.get("work_experience")
        or record.get("employment_history")
    )
    st.markdown("**Previous experience**")
    if prior_experience:
        if isinstance(prior_experience, (dict, list)):
            st.json(prior_experience)
        else:
            st.write(prior_experience)
    else:
        st.write("Bilgi bulunamadı")

    st.markdown("**CV summary**")
    st.write(candidate.summary or record.get("summary") or "Bilgi bulunamadı")

    cv_path = original_cv_path(index, candidate)
    if cv_path:
        mime_type = "application/pdf" if cv_path.suffix.casefold() == ".pdf" else "text/plain"
        with cv_path.open("rb") as file:
            cv_contents = file.read()
        st.download_button(
            "Download CV",
            data=cv_contents,
            file_name=cv_path.name,
            mime=mime_type,
            key=f"download_cv_{index}",
            width="stretch",
        )
    else:
        st.button(
            "Download CV",
            key=f"download_cv_unavailable_{index}",
            disabled=True,
            width="stretch",
        )
        if source_label == "Synthetic sample":
            st.info("CV mevcut değil — sentetik aday.")
        else:
            st.info("Orijinal CV dosyası bu aday için mevcut değil.")

    context_job = job_by_id(jobs, st.session_state.get("profile_job_id"))
    if context_job:
        job = context_job["job"]
        candidate_id = candidate_records[index]["candidate_id"]
        score = matching_score(candidate_id, context_job["id"])
        if score is None:
            st.info("Match score is unavailable for this candidate and job.")
            return
        ranked = rank_candidates_for_job(
            candidates,
            candidate_records,
            context_job["id"],
        )
        rank_indexes = map_ranked_candidate_indexes(candidates, job, ranked)
        rank = next(
            (
                position
                for position, candidate_index in enumerate(rank_indexes, start=1)
                if candidate_index == index
            ),
            None,
        )
        st.subheader(f"Match for {job.title}")
        if rank is not None:
            st.markdown(
                f'<div class="profile-score">{score["total_score"]:.2f}'
                f'<span> / 100 · Rank #{rank}</span></div>',
                unsafe_allow_html=True,
            )
            st.progress(
                min(max(float(score["total_score"]) / 100, 0), 1),
                text=f"Job match · {score['total_score']:.2f} / 100",
            )
            breakdown = score["score_breakdown"]
            columns = st.columns(3)
            columns[0].metric(
                "Required skills", f"{breakdown['required_skills']:.2f} / 60"
            )
            columns[1].metric(
                "Experience", f"{breakdown['experience']:.2f} / 25"
            )
            columns[2].metric(
                "Preferred skills", f"{breakdown['preferred_skills']:.2f} / 15"
            )
            evidence = score["evidence"]
            st.markdown("**Scoring evidence**")
            st.write(
                "Required skills matched: "
                + (", ".join(evidence["matched_required_skills"]) or "None")
            )
            st.write(
                "Required skills not listed: "
                + (", ".join(evidence["not_listed_required_skills"]) or "None")
            )
            st.write(
                "Preferred skills matched: "
                + (", ".join(evidence["matched_preferred_skills"]) or "None")
            )
            st.write(
                "Preferred skills not listed: "
                + (", ".join(evidence["not_listed_preferred_skills"]) or "None")
            )


def render_job_details(
    jobs: list[dict],
    candidates: list,
    candidate_records: list[dict],
    workflows: list[InterviewWorkflow],
) -> None:
    job_record = job_by_id(jobs, st.session_state.selected_job_id)
    if job_record is None:
        set_page("Job Listings")
        st.rerun()

    if st.button("← Back to Job Listings", key="back_to_jobs"):
        set_page("Job Listings")
        st.session_state.selected_job_id = None
        clear_query_parameter("job_id")
        st.rerun()

    job = job_record["job"]
    st.markdown('<div class="eyebrow">JOB DETAILS</div>', unsafe_allow_html=True)
    st.title(job.title)
    st.write(job.description)
    st.markdown(
        f"**Required skills:** {', '.join(job.required_skills) or 'Not specified'}"
    )
    st.markdown(
        f"**Preferred skills:** {', '.join(job.preferred_skills) or 'Not specified'}"
    )
    st.caption(f"Minimum experience: {job.min_experience_years:g} years")
    st.caption(
        "Current score formula evaluates experience on its existing fixed "
        "scale; the job minimum is displayed but is not a scoring cutoff."
    )

    if not candidates:
        st.info("No candidates are available to evaluate.")
        return

    ranked = rank_candidates_for_job(
        candidates,
        candidate_records,
        job_record["id"],
    )
    best_score = ranked[0]["total_score"] if ranked else 0
    metric_col, best_col = st.columns(2)
    metric_col.metric("Candidates evaluated", len(ranked))
    best_col.metric("Best match score", f"{best_score:.2f} / 100")
    render_ranked_candidates(
        ranked,
        candidates,
        job,
        f"job_search_{job_record['id']}",
        f"job_score_{job_record['id']}",
        "job_details",
        job_record["id"],
    )
    rank_indexes = map_ranked_candidate_indexes(candidates, job, ranked)
    shortlisted_ids = {
        candidate_records[index]["candidate_id"]
        for index in rank_indexes[:5]
        if index is not None
    }
    st.subheader("Interview invitations and evaluations")
    if not shortlisted_ids:
        st.info("There are no candidates in this job's shortlist yet.")
    for candidate_index in rank_indexes[:5]:
        if candidate_index is None:
            continue
        candidate_id = candidate_records[candidate_index]["candidate_id"]
        workflow = workflow_for(workflows, job_record["id"], candidate_id)
        if workflow and workflow.job_fingerprint != job_fingerprint(job):
            workflow = None
        with st.container(border=True):
            st.markdown(f"**{candidates[candidate_index].full_name}**")
            status = (
                workflow.status.replace("_", " ").title()
                if workflow
                else "Questions not generated"
            )
            st.write(f"Status: {status}")
            if workflow and workflow.invite_sent_at:
                st.caption(
                    "Invitation email sent "
                    + workflow.invite_sent_at.strftime("%Y-%m-%d %H:%M UTC")
                )
            if workflow and workflow.submitted_at:
                st.caption(
                    "Answers submitted "
                    + workflow.submitted_at.strftime("%Y-%m-%d %H:%M UTC")
                )
                with st.expander(
                    f"Submitted answers · {workflow.candidate_name}"
                ):
                    for index, (question, answer) in enumerate(
                        zip(workflow.questions.questions, workflow.answers),
                        start=1,
                    ):
                        st.markdown(f"**{index}. {question.question}**")
                        st.write(answer)
            if workflow and workflow.evaluation:
                st.metric(
                    "Interview score",
                    f"{evaluation_score(workflow.evaluation):.2f} / 100",
                )
                st.write(workflow.evaluation.overall_explanation)


def render_job_form(jobs: list[dict]) -> None:
    editing = job_by_id(jobs, st.session_state.editing_job_id)
    if st.session_state.editing_job_id and editing is None:
        st.error("The job being edited no longer exists.")
        set_page("Job Listings")
        st.rerun()

    mode = "Edit" if editing else "Add"
    job = editing["job"] if editing else None
    render_back_button("← Back to Job Listings", "Job Listings", "job_form_back")
    st.markdown(
        f'<div class="eyebrow">JOB MANAGEMENT</div><h1>{mode} job</h1>',
        unsafe_allow_html=True,
    )
    st.caption("Complete the job details below. Fields marked with * are required.")

    with st.form("job_editor_form"):
        title = st.text_input(
            "Job title *",
            value=job.title if job else "",
            key="editor_title",
        )
        description = st.text_area(
            "Job description *",
            value=job.description if job else "",
            height=130,
            key="editor_description",
        )
        required = st.text_area(
            "Required skills",
            value=", ".join(job.required_skills) if job else "",
            key="editor_required_skills",
            help="Separate skills with commas or new lines.",
        )
        preferred = st.text_area(
            "Preferred skills",
            value=", ".join(job.preferred_skills) if job else "",
            key="editor_preferred_skills",
            help="Separate skills with commas or new lines.",
        )
        experience = st.number_input(
            "Minimum experience (years)",
            min_value=0.0,
            value=float(job.min_experience_years) if job else 0.0,
            step=0.5,
            key="editor_min_experience",
        )
        save_col, cancel_col = st.columns([1, 1])
        with save_col:
            save_clicked = st.form_submit_button(
                "Save job", type="primary", width="stretch"
            )
        with cancel_col:
            cancel_clicked = st.form_submit_button(
                "Cancel", width="stretch"
            )

    if cancel_clicked:
        st.session_state.editing_job_id = None
        set_page("Job Listings")
        st.rerun()

    if save_clicked:
        if not title.strip() or not description.strip():
            st.error("Enter both a job title and a job description.")
            return

        job = JobDescription(
            title=title.strip(),
            description=description.strip(),
            required_skills=parse_skills(required),
            preferred_skills=parse_skills(preferred),
            min_experience_years=experience,
        )
        if editing:
            editing["job"] = job
            message = "Job posting updated."
        else:
            jobs.append({
                "id": uuid.uuid4().hex,
                "job": job,
                "active": True,
                "metadata": {"created_at": date.today().isoformat()},
            })
            message = "Job posting created."

        try:
            save_jobs(jobs)
        except OSError:
            st.error("Could not save the job data file. Check write permissions.")
            return

        st.session_state.editing_job_id = None
        st.session_state.flash_message = message
        set_page("Job Listings")
        st.rerun()


def render_job_listings(
    jobs: list[dict],
    candidates: list,
    candidate_records: list[dict],
) -> None:
    render_back_button("← Back to Overview", "Overview", "jobs_back_overview")
    title_col, action_col = st.columns([4, 1])
    with title_col:
        st.markdown('<div class="eyebrow">TALENT WORKSPACE</div>', unsafe_allow_html=True)
        st.title("Job Listings")
        st.caption("Manage openings and review candidate matches for each role.")
    with action_col:
        st.write("")
        if st.button(
            "Add New Job",
            type="primary",
            width="stretch",
            key="add_new_job",
        ):
            st.session_state.editing_job_id = None
            set_page("job_form")
            st.rerun()

    if "flash_message" in st.session_state:
        st.success(st.session_state.pop("flash_message"))

    if not jobs:
        st.info("No job postings yet. Use Add New Job to create your first opening.")
        return

    for item in jobs:
        job = item["job"]
        ranked = (
            rank_candidates_for_job(candidates, candidate_records, item["id"])
            if candidates else []
        )
        best_score = ranked[0]["total_score"] if ranked else None
        with st.container(border=True):
            heading_col, score_col = st.columns([3, 1])
            with heading_col:
                status_class = "active" if item["active"] else "inactive"
                status_label = "Active" if item["active"] else "Inactive"
                st.markdown(
                    f'<div class="job-title-row"><h3>{html.escape(job.title)}</h3>'
                    f'<span class="status-badge {status_class}">{status_label}</span></div>',
                    unsafe_allow_html=True,
                )
            with score_col:
                st.metric(
                    "Best candidate match",
                    f"{best_score:.2f} / 100" if best_score is not None else "N/A",
                )

            st.markdown(
                f'<div class="job-description">{html.escape(job.description)}</div>',
                unsafe_allow_html=True,
            )
            if job.required_skills:
                st.markdown(
                    "**Required skills**  "
                    + " ".join(
                        f'<span class="skill-chip">{html.escape(skill)}</span>'
                        for skill in job.required_skills
                    ),
                    unsafe_allow_html=True,
                )
            else:
                st.caption("Required skills: Not specified")

            st.caption(
                f"{len(candidates)} candidates evaluated · "
                f"Minimum experience: {job.min_experience_years:g} years"
            )
            view_col, edit_col, status_col, delete_col = st.columns(4)
            with view_col:
                if st.button(
                    "View Details",
                    key=f"view_{item['id']}",
                    width="stretch",
                ):
                    st.session_state.selected_job_id = item["id"]
                    set_page("job_details")
                    st.rerun()
            with edit_col:
                if st.button(
                    "Edit Job",
                    key=f"edit_{item['id']}",
                    width="stretch",
                ):
                    st.session_state.editing_job_id = item["id"]
                    set_page("job_form")
                    st.rerun()
            with status_col:
                if st.button(
                    "Deactivate" if item["active"] else "Activate",
                    key=f"status_{item['id']}",
                    width="stretch",
                ):
                    item["active"] = not item["active"]
                    try:
                        save_jobs(jobs)
                    except OSError:
                        item["active"] = not item["active"]
                        st.error("Could not update the job status.")
                    else:
                        st.rerun()
            with delete_col:
                with st.container(key=f"delete_action_{item['id']}"):
                    if st.button(
                        "Delete Job",
                        key=f"delete_{item['id']}",
                        width="stretch",
                    ):
                        st.session_state.pending_delete_id = item["id"]
                        st.rerun()

            if st.session_state.pending_delete_id == item["id"]:
                st.warning(
                    f"Delete “{job.title}”? This cannot be undone."
                )
                confirm_col, cancel_col, _ = st.columns([1, 1, 4])
                with confirm_col:
                    with st.container(key=f"delete_confirm_{item['id']}"):
                        confirm = st.button(
                            "Confirm Delete",
                            type="secondary",
                            key=f"confirm_delete_{item['id']}",
                            width="stretch",
                        )
                with cancel_col:
                    cancel = st.button(
                        "Cancel",
                        key=f"cancel_delete_{item['id']}",
                        width="stretch",
                    )
                if confirm:
                    remaining = [
                        entry for entry in jobs if entry["id"] != item["id"]
                    ]
                    try:
                        save_jobs(remaining)
                    except OSError:
                        st.error("Could not delete the job. Check file permissions.")
                    else:
                        st.session_state.pending_delete_id = None
                        st.rerun()
                if cancel:
                    st.session_state.pending_delete_id = None
                    st.rerun()


def render_overview(
    jobs: list[dict],
    candidates: list,
    candidate_records: list[dict],
) -> None:
    st.markdown('<div class="eyebrow">RECRUITMENT WORKSPACE</div>', unsafe_allow_html=True)
    st.title("Overview")
    st.caption("Browse and filter job openings by their current status.")

    active_count = sum(item["active"] is True for item in jobs)
    inactive_count = sum(item["active"] is False for item in jobs)
    selected_status = st.radio(
        "Job posting status",
        options=("active", "inactive"),
        format_func=lambda status: (
            f"Active · {active_count}"
            if status == "active"
            else f"Inactive · {inactive_count}"
        ),
        horizontal=True,
        label_visibility="collapsed",
        key="overview_job_status",
    )
    visible_jobs = [
        item for item in jobs
        if item["active"] is (selected_status == "active")
    ]
    st.subheader(
        "Active job postings"
        if selected_status == "active"
        else "Inactive job postings"
    )
    if not visible_jobs:
        st.info(
            "There are no active job postings."
            if selected_status == "active"
            else "There are no inactive job postings."
        )
        return

    for item in visible_jobs:
        job = item["job"]
        ranked = (
            rank_candidates_for_job(candidates, candidate_records, item["id"])
            if candidates else []
        )
        best_score = ranked[0]["total_score"] if ranked else None
        skills = ", ".join(job.required_skills) or "No required skills listed"
        metadata = item.get("metadata", {})
        department = metadata.get("department") or "Not provided"
        location = metadata.get("location") or "Not provided"
        created_at = metadata.get("created_at") or "Date not recorded"
        card_href = "?" + urlencode({"job_id": item["id"]})
        st.markdown(
            f"""
            <a class="overview-job-card" href="{card_href}" target="_self">
              <div class="job-title-row">
                <h3>{html.escape(job.title)}</h3>
                <span class="status-badge {'active' if item['active'] else 'inactive'}">
                  {'Active' if item['active'] else 'Inactive'}
                </span>
              </div>
              <p>{html.escape(job.description)}</p>
              <div><strong>Department:</strong> {html.escape(str(department))}</div>
              <div><strong>Location:</strong> {html.escape(str(location))}</div>
              <div><strong>Created:</strong> {html.escape(str(created_at))}</div>
              <div><strong>Required skills:</strong> {html.escape(skills)}</div>
              <div><strong>Candidates evaluated:</strong> {len(candidates)}</div>
              <div><strong>Best match:</strong> {
                f"{best_score:.2f} / 100" if best_score is not None else "N/A"
              }</div>
              <span class="overview-job-action">Open job details →</span>
            </a>
            """,
            unsafe_allow_html=True,
        )


def render_candidate_pool(
    candidates: list,
    candidate_records: list[dict],
    jobs: list[dict],
    workflows: list[InterviewWorkflow],
) -> None:
    render_back_button("← Back to Overview", "Overview", "pool_back_overview")
    st.markdown('<div class="eyebrow">PEOPLE</div>', unsafe_allow_html=True)
    st.title("Candidate Pool")
    st.caption("Explore candidate profiles independently of a specific job.")
    if "candidate_pool_flash" in st.session_state:
        message, kind = st.session_state.pop("candidate_pool_flash")
        getattr(st, kind)(message)

    st.subheader("Add CV to Candidate Pool")
    st.caption(
        "Choose one or more PDF or TXT files (maximum 10 MB each), then analyze "
        "and add them. Original files are retained for download."
    )
    uploaded_files = st.file_uploader(
        "Choose PDF or TXT CV files",
        type=["pdf", "txt"],
        accept_multiple_files=True,
        key="candidate_cv_upload",
    )
    if st.button(
        "Analyze and add CVs",
        type="primary",
        key="process_candidate_cv",
        disabled=not uploaded_files,
    ):
        progress = st.progress(0, text="Preparing CV analysis...")
        successful = 0
        for file_index, uploaded_file in enumerate(uploaded_files, start=1):
            progress.progress(
                (file_index - 1) / len(uploaded_files),
                text=f"Analyzing CV {file_index} of {len(uploaded_files)}...",
            )
            try:
                if uploaded_file.size > 10 * 1024 * 1024:
                    raise ValueError("CV files must be 10 MB or smaller.")
                new_record = process_cv_upload(
                    uploaded_file.name,
                    uploaded_file.getvalue(),
                    candidate_records,
                )
            except (ValueError, UnicodeDecodeError, PdfReadError) as error:
                st.error(f"{uploaded_file.name}: {error}")
            except ValidationError:
                st.error(
                    f"{uploaded_file.name}: extracted profile did not match "
                    "the required candidate format."
                )
            except OSError:
                st.error(
                    f"{uploaded_file.name}: could not save the candidate or CV."
                )
            except Exception as error:
                detail = (
                    str(error)
                    if isinstance(error, GeminiRequestError)
                    else f"service error ({type(error).__name__})"
                )
                st.error(
                    f"{uploaded_file.name}: CV analysis failed "
                    f"({detail}); no candidate was added."
                )
            else:
                candidate_records.append(new_record)
                candidates.append(new_record["profile"])
                successful += 1
                st.success(
                    f"{uploaded_file.name}: added "
                    f"{new_record['profile'].full_name} (Uploaded CV)."
                )
        progress.progress(1.0, text="CV batch processing complete.")
        if successful:
            try:
                refresh_current_matching_scores(candidate_records, jobs)
            except RuntimeError:
                st.error(
                    "Candidates were saved, but their matching scores could not "
                    "be refreshed. Scores will remain marked unavailable."
                )
        if successful:
            st.caption(
                f"{successful} CV(s) were added; failed files remain listed above."
            )

    name_query = st.text_input("Search by candidate name", key="pool_name_search")
    all_skills = sorted({
        skill
        for candidate in candidates
        for skill in candidate.skills
    }, key=str.casefold)
    selected_skills = st.multiselect(
        "Filter by skills",
        options=all_skills,
        key="pool_skill_filter",
    )
    max_experience = max(
        (candidate.experience_years for candidate in candidates),
        default=0.0,
    )
    experience_range = st.slider(
        "Experience range (years)",
        min_value=0.0,
        max_value=float(max_experience or 1.0),
        value=(0.0, float(max_experience or 1.0)),
        step=0.5,
        key="pool_experience_filter",
    )

    job_options = {"No job context": None}
    job_options.update({
        f"{item['job'].title} · {item['id'][:6]} "
        f"({'Active' if item['active'] else 'Inactive'})":
        item["id"]
        for item in jobs
    })
    context_label = st.selectbox(
        "Optional job context for match scores",
        options=list(job_options),
        key="pool_job_context",
    )
    score_by_index = {}
    rank_by_index = {}
    if job_options[context_label] is not None:
        context_job = job_by_id(jobs, job_options[context_label])
        ranked = rank_candidates_for_job(
            candidates,
            candidate_records,
            context_job["id"],
        )
        rank_indexes = map_ranked_candidate_indexes(
            candidates, context_job["job"], ranked
        )
        for rank, (candidate_index, item) in enumerate(
            zip(rank_indexes, ranked), start=1
        ):
            if candidate_index is not None:
                score_by_index[candidate_index] = item["total_score"]
                rank_by_index[candidate_index] = rank

    filtered_candidates = [
        (candidate_index, candidate)
        for candidate_index, candidate in enumerate(candidates)
        if candidate_name_matches(name_query, candidate.full_name)
        and all(skill in candidate.skills for skill in selected_skills)
        and experience_range[0]
        <= candidate.experience_years
        <= experience_range[1]
    ]
    st.caption(f"{len(filtered_candidates)} of {len(candidates)} profiles")
    if job_options[context_label] is None:
        st.caption("No job selected: candidate scores are not shown.")
    else:
        st.caption(f"Scores below are specific to {context_label}.")

    for candidate_index, candidate in filtered_candidates:
        candidate_id = candidate_records[candidate_index]["candidate_id"]
        with st.container(border=True):
            heading_col, score_col = st.columns([3, 1])
            heading_col.markdown(f"### {html.escape(candidate.full_name)}")
            source = candidate_records[candidate_index].get("source")
            heading_col.caption(
                f"{candidate.experience_years:g} years experience"
                + (f" · {html.escape(candidate.education)}" if candidate.education else "")
                + (" · Uploaded CV" if source == "uploaded_cv" else " · Synthetic sample")
            )
            if candidate_index in score_by_index:
                score_col.metric(
                    "Job match",
                    f"{score_by_index[candidate_index]:.2f} / 100",
                    f"Rank #{rank_by_index[candidate_index]}",
                )
            if st.button(
                f"View {candidate.full_name} profile",
                key=f"pool_profile_{candidate_index}",
                width="stretch",
            ):
                open_candidate_profile(
                    candidate_index,
                    "Candidate Pool",
                    job_options[context_label],
                )
                st.rerun()
            if st.button(
                "Delete Candidate",
                key=f"delete_candidate_{candidate_id}",
            ):
                st.session_state.pending_candidate_delete_id = candidate_id
                st.rerun()
            st.markdown("**Skills**")
            st.write(", ".join(candidate.skills) or "Not listed")
            with st.expander("Profile details"):
                st.markdown("**Summary**")
                st.write(candidate.summary or "No summary provided.")
                st.markdown("**Projects**")
                st.write(", ".join(candidate.projects) or "No projects listed.")
            if st.session_state.get("pending_candidate_delete_id") == candidate_id:
                st.warning(
                    f"Delete {candidate.full_name} (ID: {candidate_id})? "
                    "Bu adayı silmek istediğinize emin misiniz? Bu işlem geri alınamaz."
                )
                confirm_col, cancel_col = st.columns(2)
                with confirm_col:
                    confirm = st.button(
                        "Confirm Delete",
                        key=f"confirm_delete_candidate_{candidate_id}",
                        type="primary",
                    )
                with cancel_col:
                    cancel = st.button(
                        "Cancel",
                        key=f"cancel_delete_candidate_{candidate_id}",
                    )
                if cancel:
                    st.session_state.pending_candidate_delete_id = None
                    st.rerun()
                if confirm:
                    try:
                        delete_candidate_by_id(
                            candidate_id,
                            candidate_records,
                            workflows,
                        )
                    except LookupError as error:
                        st.error(str(error))
                    except (OSError, RuntimeError):
                        st.error(
                            "Candidate could not be deleted because its records "
                            "or original CV could not be safely updated."
                        )
                    else:
                        st.session_state.pending_candidate_delete_id = None
                        st.session_state.candidate_pool_flash = (
                            f"{candidate.full_name} was deleted.",
                            "success",
                        )
                        st.rerun()


def make_candidate_invite_url(token: str, base_url: str) -> str:
    parts = urlsplit(base_url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["candidate_token"] = token
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(query), "")
    )


def current_app_base_url() -> str:
    configured = os.getenv("APP_BASE_URL", "").strip()
    if configured:
        return configured
    try:
        return st.context.url
    except Exception:
        return "http://localhost:8501/"


def render_candidate_interview_portal(
    token: str,
    jobs: list[dict],
    workflows: list[InterviewWorkflow],
) -> None:
    workflow = workflow_for_invite_token(workflows, token)
    st.title("Technical Interview")
    if workflow is None:
        st.error("This interview link is invalid or has been replaced.")
        return
    if workflow.status == "submitted" or workflow.submitted_at is not None:
        st.success("Your answers have already been submitted. Thank you.")
        return
    if invitation_is_expired(workflow):
        st.error("This interview link has expired. Please contact the recruiter.")
        return

    job_record = job_by_id(jobs, workflow.job_id)
    if job_record is None:
        st.error("The job associated with this interview is no longer available.")
        return
    st.subheader(job_record["job"].title)
    st.write(f"Hello {workflow.candidate_name}, please answer all 10 questions.")
    if workflow.invite_deadline:
        st.caption(f"Submission deadline: {workflow.invite_deadline.isoformat()}")

    with st.form(f"candidate_interview_{workflow.job_id}_{workflow.candidate_id}"):
        answers = []
        for index, question in enumerate(workflow.questions.questions):
            st.markdown(f"**{index + 1}. {question.question}**")
            st.caption(
                f"Related skill: {question.related_skill} · "
                f"Context: {question.reason}"
            )
            answers.append(
                st.text_area(
                    "Your answer",
                    key=f"candidate_answer_{workflow.job_id}_{workflow.candidate_id}_{index}",
                )
            )
        submit = st.form_submit_button("Save & Submit", type="primary")

    if submit:
        try:
            submitted = submit_candidate_answers(workflow, answers)
            workflows = upsert_workflow(workflows, submitted)
            save_workflows(INTERVIEWS_FILE, workflows)
        except ValueError as error:
            st.error(str(error))
        except OSError:
            st.error("Your answers could not be saved. Please try submitting again.")
        else:
            st.success("Your answers have been submitted successfully.")
            st.rerun()


def render_interview_process(
    jobs: list[dict],
    candidates: list,
    candidate_records: list[dict],
    workflows: list[InterviewWorkflow],
) -> list[InterviewWorkflow]:
    render_back_button("← Back to Overview", "Overview", "interviews_back_overview")
    st.markdown('<div class="eyebrow">SHORTLIST INTERVIEWS</div>', unsafe_allow_html=True)
    st.title("Interview Process")
    st.caption(
        "Generate candidate-specific questions, send secure invitations, "
        "and evaluate submitted answers."
    )

    active_jobs = [item for item in jobs if item["active"]]
    if not active_jobs:
        st.info("Create or activate a job posting before starting interviews.")
        return workflows
    job_labels = {
        f"{item['job'].title} · {item['id'][:6]}": item["id"]
        for item in active_jobs
    }
    job_label = st.selectbox("Select job", list(job_labels), key="interview_job")
    job_record = job_by_id(jobs, job_labels[job_label])
    ranked = rank_candidates_for_job(
        candidates,
        candidate_records,
        job_record["id"],
    )
    rank_indexes = map_ranked_candidate_indexes(candidates, job_record["job"], ranked)
    shortlist = [
        (rank, item, candidate_index)
        for rank, (item, candidate_index) in enumerate(
            zip(ranked[:5], rank_indexes[:5]), start=1
        )
        if candidate_index is not None
    ]
    if not shortlist:
        st.info("No candidates are available for this job's interview shortlist.")
        return workflows

    options = {
        f"#{rank} · {item['full_name']} · {item['total_score']:.2f}":
        candidate_index
        for rank, item, candidate_index in shortlist
    }
    selected_label = st.selectbox(
        "Select shortlisted candidate",
        list(options),
        key=f"interview_candidate_{job_record['id']}",
    )
    index = options[selected_label]
    candidate = candidates[index]
    candidate_id = candidate_records[index]["candidate_id"]
    workflow = workflow_for(workflows, job_record["id"], candidate_id)

    def generate_workflow() -> InterviewWorkflow:
        question_set = generate_interview_questions(
            candidate,
            job_record["job"],
        )
        score = matching_score(candidate_id, job_record["id"])
        return InterviewWorkflow(
            job_id=job_record["id"],
            candidate_id=candidate_id,
            candidate_name=candidate.full_name,
            questions=question_set,
            job_fingerprint=job_fingerprint(job_record["job"]),
            job_match_score=score["total_score"],
            score_breakdown=score["score_breakdown"],
            evidence=score["evidence"],
        )

    def save_generated_workflow() -> bool:
        nonlocal workflows
        try:
            generated = generate_workflow()
            workflows = upsert_workflow(workflows, generated)
            save_workflows(INTERVIEWS_FILE, workflows)
        except (ValueError, ValidationError) as error:
            st.error(str(error))
            return False
        except OSError:
            st.error("Could not save interview questions.")
            return False
        except Exception as error:
            detail = (
                str(error)
                if isinstance(error, GeminiRequestError)
                else f"service error ({type(error).__name__})"
            )
            st.error(
                f"Question generation failed ({detail}). No questions were saved."
            )
            return False
        return True

    if workflow is None:
        st.info("Questions have not been generated for this candidate and job.")
        if st.button(
            "Generate 10 interview questions",
            type="primary",
            key=f"generate_{job_record['id']}_{candidate_id}",
        ):
            if save_generated_workflow():
                st.success("10 interview questions generated and saved.")
                st.rerun()
        return workflows

    if workflow.candidate_id != candidate_id or workflow.job_id != job_record["id"]:
        st.error("Interview record identity does not match the selected candidate and job.")
        return workflows

    if workflow.job_fingerprint != job_fingerprint(job_record["job"]):
        st.warning(
            "This job's requirements changed after these questions were generated. "
            "The old interview and evaluation cannot be used for the updated job."
        )
        if st.button(
            "Regenerate questions for updated job",
            type="primary",
            key=f"regenerate_{job_record['id']}_{candidate_id}",
        ):
            if save_generated_workflow():
                st.success("Updated interview questions generated and saved.")
                st.rerun()
        return workflows

    st.markdown(f"**Candidate:** {workflow.candidate_name}")
    current_match_score = matching_score(candidate_id, job_record["id"])
    if current_match_score:
        st.markdown(
            f"**Job match score:** {current_match_score['total_score']:.2f} / 100"
        )
    else:
        st.warning("Current job match score is unavailable.")
    st.markdown(f"**Interview status:** {workflow.status.replace('_', ' ').title()}")
    with st.expander("Generated interview questions"):
        for question_index, question in enumerate(
            workflow.questions.questions, start=1
        ):
            st.markdown(f"**{question_index}. {question.question}**")
            st.caption(
                f"Related skill: {question.related_skill} · "
                f"Why asked: {question.reason}"
            )

    if workflow.status != "submitted" and workflow.status != "evaluated":
        if not candidate.email:
            st.warning(
                "This candidate profile has no email address. "
                "You can create a personal link to share manually."
            )
        smtp_settings, smtp_missing = smtp_settings_from_env()
        if smtp_settings is None:
            st.warning(
                "SMTP email delivery is not configured. You can still create a "
                "candidate link to copy and share manually. Missing settings: "
                + ", ".join(smtp_missing)
            )

        deadline = st.date_input(
            "Answer deadline",
            value=date.today() + timedelta(days=7),
            key=f"deadline_{workflow.job_id}_{workflow.candidate_id}",
            min_value=date.today(),
        )
        invite_key = f"invite_token_{workflow.job_id}_{workflow.candidate_id}"
        existing_invite = bool(workflow.invite_token_hash)
        button_label = (
            "Replace invitation and send again"
            if existing_invite
            else "Create invitation and send"
        )
        if st.button(
            button_label,
            type="primary",
            key=f"invite_{workflow.job_id}_{workflow.candidate_id}",
        ):
            try:
                updated, token = issue_invitation(workflow, deadline)
                workflows = upsert_workflow(workflows, updated)
                save_workflows(INTERVIEWS_FILE, workflows)
            except ValueError as error:
                st.error(str(error))
                return workflows
            except OSError:
                st.error("Could not save the invitation securely.")
                return workflows

            st.session_state[invite_key] = token
            invite_url = make_candidate_invite_url(
                token,
                current_app_base_url(),
            )
            if smtp_settings is None or not candidate.email:
                st.info(
                    "Invitation link created but no email was sent. "
                    + ("Candidate email is missing. " if not candidate.email else "")
                    + "Copy and share this link manually:"
                )
            else:
                try:
                    send_interview_invitation(
                        candidate.email,
                        candidate.full_name,
                        job_record["job"].title,
                        invite_url,
                        deadline.isoformat(),
                    )
                except Exception as error:
                    st.error(
                        "Email was not confirmed as sent "
                        f"({type(error).__name__}). The invitation remains saved; "
                        "the link remains available below and can be copied or resent."
                    )
                else:
                    try:
                        sent_workflow = mark_invitation_sent(updated)
                        workflows = upsert_workflow(workflows, sent_workflow)
                        save_workflows(INTERVIEWS_FILE, workflows)
                    except OSError:
                        st.warning(
                            "Email sent, but its sent status could not be saved."
                        )
                    else:
                        st.success("Interview invitation email sent.")

        current_token = st.session_state.get(invite_key)
        if current_token:
            saved_workflow = workflow_for_invite_token(workflows, current_token)
            if saved_workflow and saved_workflow.candidate_id == candidate_id:
                st.caption("Current personal invitation link (copy to share):")
                st.code(
                    make_candidate_invite_url(
                        current_token,
                        current_app_base_url(),
                    ),
                    language=None,
                )
    elif workflow.status == "submitted":
        st.success(
            "Candidate submitted answers on "
            + (
                workflow.submitted_at.strftime("%Y-%m-%d %H:%M UTC")
                if workflow.submitted_at
                else "a saved submission"
            )
        )
        with st.expander("Candidate submitted answers", expanded=True):
            for index, (question, answer) in enumerate(
                zip(workflow.questions.questions, workflow.answers),
                start=1,
            ):
                st.markdown(f"**{index}. {question.question}**")
                st.write(answer)
        evaluate_key = f"evaluate_{workflow.job_id}_{workflow.candidate_id}"
        if st.button(
            "Evaluate Answers",
            type="primary",
            key=evaluate_key,
            disabled=workflow.submitted_at is None or not workflow.answers,
        ):
            try:
                evaluation = evaluate_interview_answers(
                    candidate,
                    job_record["job"],
                    workflow.questions,
                    workflow.answers,
                )
                updated = workflow.model_copy(
                    update={"evaluation": evaluation, "status": "evaluated"}
                )
                workflows = upsert_workflow(workflows, updated)
                save_workflows(INTERVIEWS_FILE, workflows)
            except (ValueError, ValidationError) as error:
                st.error(
                    f"Evaluation could not be completed: {error} "
                    "Submitted answers remain saved; you can retry."
                )
                return workflows
            except OSError:
                st.error(
                    "Evaluation ran but its result could not be saved. "
                    "Submitted answers remain saved; retry evaluation."
                )
                return workflows
            except Exception as error:
                detail = (
                    str(error)
                    if isinstance(error, GeminiRequestError)
                    else f"service error ({type(error).__name__})"
                )
                st.error(
                    f"Gemini evaluation failed ({detail}). Submitted answers are "
                    "preserved; retry when the service is available."
                )
                return workflows
            st.success("Submitted answers evaluated and results saved.")
            st.rerun()
    else:
        st.info("Waiting for the candidate to submit answers.")

    if workflow.evaluation:
        st.subheader("Saved rubric evaluation")
        st.metric(
            "Interview score",
            f"{evaluation_score(workflow.evaluation):.2f} / 100",
        )
        st.write(workflow.evaluation.overall_explanation)
        st.markdown("**Strengths**")
        st.write(", ".join(workflow.evaluation.strengths) or "None listed")
        st.markdown("**Development areas**")
        st.write(", ".join(workflow.evaluation.weaknesses) or "None listed")
        for result in workflow.evaluation.question_results:
            with st.expander(
                f"Question {result.question_index} · {result.score} / 4"
            ):
                st.write(result.explanation)
                st.markdown("**Evidence of strengths**")
                st.write(", ".join(result.strengths) or "None listed")
                st.markdown("**Gaps noted**")
                st.write(", ".join(result.gaps) or "None listed")
    elif workflow.status == "submitted":
        st.info(
            "Evaluation uses the same anchored 0–4 rubric for every answer: "
            + " ".join(
                f"{score}: {description}"
                for score, description in RUBRIC.items()
            )
        )
    return workflows


def render_evaluation_recommendations(
    jobs: list[dict],
    candidates: list,
    candidate_records: list[dict],
    workflows: list[InterviewWorkflow],
) -> None:
    render_back_button("← Back to Overview", "Overview", "evaluation_back_overview")
    st.markdown('<div class="eyebrow">EVIDENCE-BASED REVIEW</div>', unsafe_allow_html=True)
    st.title("Evaluation & Recommendations")
    st.caption("Rubric results support review; HR retains the final hiring decision.")

    if not jobs:
        st.info("Add a job posting before reviewing recommendations.")
        return
    job_labels = {
        f"{item['job'].title} · {item['id'][:6]}": item["id"]
        for item in jobs
    }
    selected_label = st.selectbox(
        "Select job",
        list(job_labels),
        key="recommendation_job",
    )
    job_id = job_labels[selected_label]
    job_record = job_by_id(jobs, job_id)
    ranked = rank_candidates_for_job(
        candidates,
        candidate_records,
        job_record["id"],
    )
    rank_indexes = map_ranked_candidate_indexes(candidates, job_record["job"], ranked)
    current_shortlist_ids = {
        candidate_records[index]["candidate_id"]
        for index in rank_indexes[:5]
        if index is not None
    }
    current_fingerprint = job_fingerprint(job_record["job"])
    job_workflows = [
        workflow
        for workflow in workflows
        if workflow.job_id == job_id
        and workflow.candidate_id in current_shortlist_ids
        and workflow.job_fingerprint == current_fingerprint
    ]
    excluded_count = sum(
        1
        for workflow in workflows
        if workflow.job_id == job_id and workflow not in job_workflows
    )
    if excluded_count:
        st.info(
            f"{excluded_count} saved interview record(s) are excluded because "
            "they are outside the current top-five shortlist or use outdated job criteria."
        )
    evaluated = [
        workflow for workflow in job_workflows
        if workflow.evaluation is not None
    ]
    current_evaluated = []
    for workflow in evaluated:
        current_score = matching_score(workflow.candidate_id, job_id)
        if current_score is None:
            st.warning(
                f"Current job match score is unavailable for "
                f"{workflow.candidate_name}; it is excluded from recommendations."
            )
            continue
        current_evaluated.append(
            workflow.model_copy(
                update={
                    "job_match_score": current_score["total_score"],
                    "score_breakdown": current_score["score_breakdown"],
                    "evidence": current_score["evidence"],
                }
            )
        )
    evaluated = current_evaluated

    st.subheader("Rubric evaluations")
    if not evaluated:
        st.info(
            "No completed evaluations for this job. Generate questions, enter "
            "answers, and run the rubric evaluation in Interview Process."
        )
        return

    ordered = sorted(
        evaluated,
        key=lambda workflow: (
            -evaluation_score(workflow.evaluation),
            -workflow.job_match_score,
            workflow.candidate_id,
        ),
    )
    for rank, workflow in enumerate(ordered, start=1):
        evaluation = workflow.evaluation
        with st.container(border=True):
            st.markdown(f"### #{rank} · {workflow.candidate_name}")
            score_col, match_col = st.columns(2)
            score_col.metric(
                "Rubric score",
                f"{evaluation_score(evaluation):.2f} / 100",
            )
            match_col.metric(
                "Job match score",
                f"{workflow.job_match_score:.2f} / 100",
            )
            st.write(evaluation.overall_explanation)
            st.markdown("**Strengths**")
            st.write(", ".join(evaluation.strengths) or "None listed")
            st.markdown("**Weaknesses / development areas**")
            st.write(", ".join(evaluation.weaknesses) or "None listed")
            with st.expander("Question-level evidence"):
                for result in evaluation.question_results:
                    st.markdown(
                        f"**Q{result.question_index} — {result.score}/4:** "
                        f"{result.explanation}"
                    )
                    st.caption(
                        "Strengths: "
                        + (", ".join(result.strengths) or "None")
                        + " · Gaps: "
                        + (", ".join(result.gaps) or "None")
                    )

    recommendations = recommend_top_candidates(evaluated, limit=2)
    st.subheader("Top 2 recommendations")
    if len(recommendations) < 2:
        st.info(
            f"{len(recommendations)} candidate(s) have completed evaluations; "
            "at least two are required for a top-2 comparison."
        )
    for recommendation in recommendations:
        with st.container(border=True):
            st.markdown(
                f"### Recommendation #{recommendation['rank']} · "
                f"{recommendation['candidate_name']}"
            )
            evaluation_col, job_col = st.columns(2)
            evaluation_col.metric(
                "Rubric score",
                f"{recommendation['evaluation_score']:.2f} / 100",
            )
            job_col.metric(
                "Job match score",
                f"{recommendation['job_match_score']:.2f} / 100",
            )
            st.write(recommendation["reason"])
            st.markdown("**Strengths**")
            st.write(", ".join(recommendation["strengths"]) or "None listed")
            st.markdown("**Weaknesses / development areas**")
            st.write(", ".join(recommendation["weaknesses"]) or "None listed")
            with st.expander("Supporting answer evidence"):
                for result in recommendation["supporting_evidence"]:
                    st.markdown(
                        f"**Question {result.question_index} — {result.score}/4**"
                    )
                    st.write(result.explanation)
                    st.caption(
                        "Strengths: "
                        + (", ".join(result.strengths) or "None")
                        + " · Gaps: "
                        + (", ".join(result.gaps) or "None")
                    )


def render_development_page(page: str) -> None:
    render_back_button("← Back to Overview", "Overview", "development_back_overview")
    st.markdown('<div class="eyebrow">WORKSPACE</div>', unsafe_allow_html=True)
    st.title(page)
    st.info(
        "Settings are under development. There are no configurable "
        "workspace settings yet."
    )


def main() -> None:
    st.set_page_config(
        page_title="TalentDesk · Recruitment",
        page_icon="👥",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(
        """
        <style>
        :root {
          color-scheme: light;
          --background: #FAF8FC;
          --surface: #FFFFFF;
          --primary: #B9A7D8;
          --secondary: #E9E1F3;
          --accent: #DCCBEA;
          --text: #393344;
          --muted: #756D80;
          --success: #DCEFE2;
          --error: #F7E0E5;
          --line: #E8E1EF;
        }
        .stApp { background: var(--background); color: var(--text); }
        [data-testid="stHeader"] {
          background: var(--background); border: 0 !important; box-shadow: none !important;
        }
        [data-testid="stHeader"]::before,
        [data-testid="stDecoration"] { display: none !important; }
        .block-container { max-width: 1420px; padding: 2.5rem 3rem 3.5rem; }
        .stApp, .stApp p, .stApp li, .stApp label, .stApp [data-testid="stMarkdownContainer"] {
          color: var(--text); font-size: 1.02rem;
        }
        h1, h2, h3 { color: var(--text); letter-spacing: -.025em; }
        h1 { font-size: 2.45rem; font-weight: 740; letter-spacing: -.035em; margin-bottom: .45rem; }
        h2 { font-size: 1.78rem; margin-top: 1.8rem; }
        h3 { font-size: 1.42rem; }
        [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"] {
          margin-bottom: .2rem;
        }
        [data-testid="stCaptionContainer"] {
          color: var(--muted); font-size: .98rem; line-height: 1.6;
        }
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stMarkdownContainer"] li {
          font-size: 1.02rem; line-height: 1.65;
        }
        input, textarea, [data-baseweb="select"] {
          font-size: 1rem !important;
        }
        [data-testid="stSidebar"] {
          background: #F1EBF7;
          border-right: 1px solid #E5DCEC;
        }
        [data-testid="stSidebar"] > div:first-child {
          background: #F1EBF7;
        }
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] h2 {
          color: #443B50; font-size: 1.3rem;
        }
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
        [data-testid="stSidebar"] [data-testid="stCaptionContainer"] {
          color: #4B4356 !important;
        }
        [data-testid="stSidebar"] [data-testid="stCaptionContainer"] {
          color: #6C6377 !important;
        }
        [data-testid="stSidebar"] [role="radiogroup"] label {
          border-radius: 10px; padding: .62rem .75rem; margin: .18rem 0;
          min-height: 2.85rem; color: #4B4356 !important;
          font-size: 1.03rem !important; font-weight: 650;
        }
        [data-testid="stSidebar"] [role="radiogroup"] label p,
        [data-testid="stSidebar"] [role="radiogroup"] label span,
        [data-testid="stSidebar"] [role="radiogroup"] label div {
          color: inherit !important; font-size: inherit !important;
        }
        [data-testid="stSidebar"] [role="radiogroup"] label:hover {
          background: #E9E1F3; color: #393344 !important;
        }
        [data-testid="stSidebar"] [role="radiogroup"] label:active {
          background: #DCCBEA; color: #393344 !important;
        }
        [data-testid="stSidebar"] [role="radiogroup"] label:has(input:focus-visible) {
          outline: 3px solid #AA91CB; outline-offset: 2px;
        }
        [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
          background: #DCCBEA; color: #393344 !important; font-weight: 750;
        }
        [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) p,
        [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) span,
        [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) div {
          color: #393344 !important;
        }
        [class*="st-key-overview_job_status"] [role="radiogroup"] {
          display: flex; width: fit-content; max-width: 100%;
          gap: .35rem; padding: .3rem; border: 1px solid #E5DCEC;
          border-radius: 12px; background: #F1EBF7;
        }
        [class*="st-key-overview_job_status"] [role="radiogroup"] label {
          min-height: 2.6rem; padding: .55rem 1rem; margin: 0;
          border-radius: 9px; color: #51465D !important;
          font-size: 1rem !important; font-weight: 650;
        }
        [class*="st-key-overview_job_status"] [role="radiogroup"] label:has(input:checked) {
          background: #DCCBEA; color: #393344 !important;
          box-shadow: 0 1px 2px rgba(57, 51, 68, .08);
        }
        [class*="st-key-overview_job_status"] [role="radiogroup"] label:has(input:checked) p,
        [class*="st-key-overview_job_status"] [role="radiogroup"] label:has(input:checked) span,
        [class*="st-key-overview_job_status"] [role="radiogroup"] label:has(input:checked) div {
          color: #393344 !important;
        }
        [data-testid="stSidebar"] button[kind="header"],
        [data-testid="collapsedControl"] button {
          color: #51465D !important; background: #E9E1F3 !important;
          border: 1px solid #D7C9E4 !important; border-radius: 9px !important;
          min-width: 2.4rem; min-height: 2.4rem;
        }
        [data-testid="stSidebar"] button[kind="header"]:hover,
        [data-testid="collapsedControl"] button:hover {
          color: #393344 !important; background: #DCCBEA !important;
        }
        .eyebrow {
          color: #76618F; font-size: .86rem; font-weight: 750;
          letter-spacing: .13em; text-transform: uppercase;
        }
        .job-description {
          color: #514A5D; font-size: 1.03rem; line-height: 1.65; min-height: 2.8rem;
          margin: .35rem 0 .85rem;
        }
        .skill-chip {
          display: inline-block; background: var(--secondary); color: #51465D;
          padding: .28rem .62rem; border-radius: 999px;
          margin: .12rem .16rem .12rem 0; font-size: .9rem;
          font-weight: 600;
        }
        .job-title-row { display: flex; align-items: center; gap: .8rem; }
        .job-title-row h3 { margin: 0; }
        .status-badge {
          display: inline-block; border-radius: 999px; padding: .24rem .65rem;
          font-size: .9rem; font-weight: 700;
        }
        .status-badge.active { background: var(--success); color: #345B43; }
        .status-badge.inactive { background: #F0EDF3; color: #5D5665; }
        .shortlist-card, .candidate-score-card {
          background: var(--surface);
          border: 1px solid var(--line);
          border-radius: 15px; padding: 1.35rem; height: 100%;
        }
        .shortlist-card { background: #F8F4FB; }
        .candidate-score-card.shortlisted {
          border-color: #DCCBEA; background: #F8F4FB;
        }
        .shortlist-rank, .candidate-rank {
          color: #76618F; font-size: .9rem; font-weight: 800;
          letter-spacing: .09em;
        }
        .shortlist-name, .candidate-name {
          color: var(--text); font-size: 1.35rem; font-weight: 750; margin: .65rem 0;
        }
        .shortlist-score, .score-number {
          color: #5B4B70; font-size: 2.25rem; line-height: 1.15;
          font-weight: 800; font-variant-numeric: tabular-nums;
        }
        .shortlist-score span, .score-number span {
          color: var(--muted); font-size: 1rem; font-weight: 650;
        }
        .profile-score {
          color: #5B4B70; font-size: 2.7rem; font-weight: 800;
          font-variant-numeric: tabular-nums;
        }
        .profile-score span { color: var(--muted); font-size: 1.1rem; font-weight: 650; }
        div[data-testid="stVerticalBlockBorderWrapper"] {
          border-color: var(--line); border-radius: 15px; background: var(--surface);
          box-shadow: 0 1px 4px rgba(57, 51, 68, .035);
          padding: .35rem;
        }
        [data-testid="stMetric"] {
          background: var(--surface);
          border: 1px solid var(--line);
          border-radius: 13px; padding: 1rem 1.1rem;
        }
        [data-testid="stMetricValue"] { color: #51465D; font-weight: 750; }
        [data-testid="stMetricValue"] div { font-size: 1.65rem; }
        [data-testid="stMetricLabel"] { color: #625A6B !important; font-size: .98rem; }
        [data-testid="stDataFrame"], [data-testid="stTable"] { font-size: 1rem; }
        [data-testid="stProgressBar"] > div > div {
          background: #AA91CB;
        }
        [data-testid="stButton"] > button,
        [data-testid="stFormSubmitButton"] > button {
          min-height: 2.8rem; border-radius: 10px; font-size: 1rem;
          font-weight: 750; line-height: 1.25;
          opacity: 1 !important; transition: background-color .12s ease,
          border-color .12s ease;
        }
        [data-testid="stButton"] > button p,
        [data-testid="stFormSubmitButton"] > button p,
        [data-testid="stDownloadButton"] > button p {
          color: inherit !important; font-size: 1rem !important; font-weight: 750;
        }
        [data-testid="stBaseButton-primary"] {
          color: #393344 !important; background: var(--primary) !important;
          border: 1px solid #AA96CC !important;
        }
        [data-testid="stBaseButton-primary"]:hover {
          color: #393344 !important; background: #AA96CC !important;
          border-color: #927BAB !important;
        }
        [data-testid="stBaseButton-primary"]:active {
          color: #393344 !important; background: #9C88BE !important;
        }
        [data-testid="stBaseButton-secondary"] {
          color: #51465D !important; background: #fff !important;
          border: 1px solid #D9CFE2 !important;
        }
        [data-testid="stBaseButton-secondary"]:hover {
          color: #393344 !important; background: var(--secondary) !important;
          border-color: #B9A7D8 !important;
        }
        [data-testid="stBaseButton-secondary"]:active {
          color: #393344 !important; background: var(--accent) !important;
        }
        [data-testid="stBaseButton-primary"]:focus-visible,
        [data-testid="stBaseButton-secondary"]:focus-visible {
          outline: 3px solid #927BAB !important; outline-offset: 2px;
          box-shadow: none !important;
        }
        [data-testid="stFileUploader"] section {
          background: #F8F4FB; border: 1px dashed #B9A7D8;
          border-radius: 13px; padding: 1.15rem;
        }
        [data-testid="stFileUploader"] button {
          color: #51465D !important; border-color: #AA96CC !important;
          font-weight: 700 !important;
        }
        [data-testid="stAlert"] {
          border-radius: 12px; border: 1px solid var(--line);
        }
        [data-testid="stAlert"][kind="success"] {
          background: var(--success); border-color: #C4E1CD;
        }
        [data-testid="stAlert"][kind="error"] {
          background: var(--error); border-color: #EBCAD1;
        }
        [class*="st-key-delete_action"] [data-testid="stBaseButton-secondary"],
        [class*="st-key-delete_confirm"] [data-testid="stBaseButton-secondary"] {
          color: #7B3F4C !important; background: #FFF9FA !important;
          border-color: #E5BAC4 !important;
        }
        [class*="st-key-delete_action"] [data-testid="stBaseButton-secondary"]:hover,
        [class*="st-key-delete_confirm"] [data-testid="stBaseButton-secondary"]:hover {
          color: #5B303A !important; background: var(--error) !important;
          border-color: #DDAAB5 !important;
        }
        [class*="st-key-delete_action"] [data-testid="stBaseButton-secondary"]:active,
        [class*="st-key-delete_confirm"] [data-testid="stBaseButton-secondary"]:active {
          color: #5B303A !important; background: #EFCFD5 !important;
        }
        .overview-job-card {
          display: block; padding: 1.5rem 1.65rem; margin: 1rem 0;
          border: 1px solid var(--line); border-radius: 16px;
          background: #FFFFFF;
          color: var(--text) !important; text-decoration: none !important;
          box-shadow: 0 1px 5px rgba(57, 51, 68, .04);
        }
        .overview-job-card:hover {
          border-color: #B9A7D8; background: #FCFAFE;
        }
        .overview-job-card:focus-visible {
          outline: 3px solid #927BAB; outline-offset: 3px;
        }
        .overview-job-card p { color: #625A6B; }
        .overview-job-action { display: block; margin-top: 1rem; color: #655579; font-weight: 750; }
        [data-testid="stHorizontalBlock"] { gap: 1.25rem; }
        @media (max-width: 900px) {
          .block-container { padding: 1.5rem 1.35rem 2.5rem; }
          .job-title-row { align-items: flex-start; flex-direction: column; }
          h1 { font-size: 2rem; }
          .shortlist-name, .candidate-name { font-size: 1.18rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.session_state.setdefault("navigation_selection", "Overview")
    st.session_state.setdefault("page_view", "Overview")
    st.session_state.setdefault("selected_job_id", None)
    st.session_state.setdefault("editing_job_id", None)
    st.session_state.setdefault("pending_delete_id", None)
    st.session_state.setdefault("profile_candidate_index", None)

    candidate_token = st.query_params.get("candidate_token")
    job_query_id = st.query_params.get("job_id")

    try:
        jobs = load_jobs()
    except FileNotFoundError:
        st.error("Job data file was not found. Expected data/jobs.json.")
        st.stop()
    except (json.JSONDecodeError, ValidationError, ValueError):
        st.error("Job data is invalid. Check the records in data/jobs.json.")
        st.stop()
    except OSError:
        st.error("Job data could not be read.")
        st.stop()

    try:
        candidates = load_candidates(str(CANDIDATES_FILE))
        candidate_records = load_candidate_records(CANDIDATES_FILE)
        if len(candidates) != len(candidate_records):
            raise ValueError("Candidate records and profiles are out of sync.")
    except FileNotFoundError:
        st.error("Candidate data file was not found. Check data/candidates.json.")
        st.stop()
    except (json.JSONDecodeError, ValidationError, ValueError):
        st.error("Candidate data does not match the candidate profile format.")
        st.stop()
    except OSError:
        st.error("Candidate data file could not be read.")
        st.stop()

    try:
        workflows = load_workflows(INTERVIEWS_FILE)
    except FileNotFoundError:
        workflows = []
    except (json.JSONDecodeError, ValidationError, ValueError):
        st.error("Interview workflow data is invalid. Check data/interviews.json.")
        st.stop()
    except OSError:
        st.error("Interview workflow data could not be read.")
        st.stop()

    if candidate_token:
        render_candidate_interview_portal(candidate_token, jobs, workflows)
        return

    try:
        refresh_current_matching_scores(candidate_records, jobs)
    except RuntimeError as error:
        st.error(f"{error} Verify the matching score data file and permissions.")
        st.stop()

    if (
        job_query_id
        and job_by_id(jobs, job_query_id)
        and (
            st.session_state.selected_job_id != job_query_id
            or st.session_state.page_view not in {"job_details", "candidate_profile"}
        )
    ):
        st.session_state.selected_job_id = job_query_id
        st.session_state.page_view = "job_details"
        st.session_state.navigation_selection = "Job Listings"

    with st.sidebar:
        st.markdown("## TalentDesk")
        st.caption("Recruitment workspace")
        st.divider()
        st.radio(
            "Main navigation",
            NAVIGATION,
            key="navigation_selection",
            label_visibility="collapsed",
            on_change=on_navigation_change,
        )
        st.divider()
        st.caption("AI Recruitment Assistant · MVP")

    page = st.session_state.page_view
    if page == "Overview":
        render_overview(jobs, candidates, candidate_records)
    elif page == "Job Listings":
        render_job_listings(jobs, candidates, candidate_records)
    elif page == "job_details":
        render_job_details(jobs, candidates, candidate_records, workflows)
    elif page == "job_form":
        render_job_form(jobs)
    elif page == "candidate_profile":
        render_candidate_profile(candidates, candidate_records, jobs)
    elif page == "Candidate Pool":
        render_candidate_pool(candidates, candidate_records, jobs, workflows)
    elif page == "Interview Process":
        render_interview_process(
            jobs, candidates, candidate_records, workflows
        )
    elif page == "Evaluation & Recommendations":
        render_evaluation_recommendations(
            jobs, candidates, candidate_records, workflows
        )
    else:
        render_development_page(page)


if __name__ == "__main__":
    main()

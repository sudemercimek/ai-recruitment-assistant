import json
from io import BytesIO
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from pypdf import PdfWriter
from pydantic import ValidationError
from pypdf.errors import PdfReadError

from app.models.candidate import CandidateProfile
from app.models.job import JobDescription
from app.services import evaluation_service, interview_service, profile_extractor
from app.services import gemini_config
from app.services.email_service import send_interview_invitation, smtp_settings_from_env
from app.services.invitation_service import (
    invitation_is_expired,
    issue_invitation,
    submit_candidate_answers,
)
from app.services.candidate_loader import load_candidates
from app.services.candidate_scoring import rank_candidates
from app.services.candidate_store import (
    load_candidate_records,
    save_candidate_records,
    save_original_cv,
)
from app.services.document import extract_text_from_file
from app.services.matching_store import refresh_matching_scores
from app.services.evaluation_service import (
    InterviewEvaluation,
    QuestionEvaluation,
    evaluation_score,
    recommend_top_candidates,
)
from app.services.interview_service import InterviewQuestion, InterviewQuestionSet
from app.services.text_normalization import normalize_for_matching
from app.services.workflow_store import (
    InterviewWorkflow,
    load_workflows,
    job_fingerprint,
    save_workflows,
    upsert_workflow,
    workflow_for,
    workflow_for_invite_token,
)
from data.sample_job import junior_ai_engineer_job
import streamlit_app


def _mock_gemini(monkeypatch, service, response_text):
    client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **_kwargs: SimpleNamespace(text=response_text)
        )
    )
    monkeypatch.setattr(service, "create_gemini_client", lambda: client)


def _question_set(name="Avery Candidate"):
    return InterviewQuestionSet(
        candidate_name=name,
        questions=[
            InterviewQuestion(
                question=f"Question {index}",
                related_skill="Python",
                reason="Required by the selected job.",
            )
            for index in range(1, 11)
        ],
    )


def _evaluation_payload(name="Avery Candidate", score=3):
    return {
        "candidate_name": name,
        "question_results": [
            {
                "question_index": index,
                "score": score,
                "explanation": "The answer demonstrates relevant reasoning.",
                "strengths": ["Explains the approach"],
                "gaps": [],
            }
            for index in range(1, 11)
        ],
        "overall_explanation": "Consistent, relevant answers.",
        "strengths": ["Clear reasoning"],
        "weaknesses": ["Could add more implementation detail"],
    }


def test_document_service_accepts_txt_and_rejects_empty_or_unsupported():
    assert extract_text_from_file(b"\xef\xbb\xbfCandidate CV", "txt") == "Candidate CV"
    with pytest.raises(ValueError, match="empty"):
        extract_text_from_file(b"", "txt")
    with pytest.raises(ValueError, match="Unsupported"):
        extract_text_from_file(b"document", "docx")
    with pytest.raises(PdfReadError):
        extract_text_from_file(b"not a PDF", "pdf")

    pdf_buffer = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.write(pdf_buffer)
    assert extract_text_from_file(pdf_buffer.getvalue(), "pdf") == ""

    encrypted_buffer = BytesIO()
    encrypted_writer = PdfWriter()
    encrypted_writer.add_blank_page(width=72, height=72)
    encrypted_writer.encrypt(user_password="")
    encrypted_writer.write(encrypted_buffer)
    with pytest.raises(ValueError, match="Encrypted"):
        extract_text_from_file(encrypted_buffer.getvalue(), "pdf")


def test_candidate_and_original_cv_persistence_is_associated(tmp_path):
    project_root = tmp_path / "project"
    data_file = project_root / "data" / "candidates.json"
    profile = CandidateProfile(full_name="Avery Candidate", skills=["Python"])
    cv_content = b"%PDF-1.7 original candidate CV"

    relative_path = save_original_cv(
        cv_content,
        ".PDF",
        "candidate-123",
        project_root / "data" / "cvs",
        project_root,
    )
    save_candidate_records(
        data_file,
        [{
            "candidate_id": "candidate-123",
            "profile": profile,
            "cv_path": relative_path,
            "source": "uploaded_cv",
            "extra_fields": {"phone": "not-a-real-phone"},
        }],
    )

    loaded = load_candidate_records(data_file)
    assert loaded[0]["candidate_id"] == "candidate-123"
    assert loaded[0]["profile"] == profile
    assert loaded[0]["extra_fields"] == {"phone": "not-a-real-phone"}
    assert (project_root / loaded[0]["cv_path"]).read_bytes() == cv_content

    with pytest.raises(ValueError, match="inside the project"):
        save_original_cv(
            b"unsafe",
            ".txt",
            "candidate-123",
            tmp_path / "outside",
            project_root,
        )


def test_saving_uploaded_candidate_does_not_add_metadata_to_legacy_synthetic(
    tmp_path,
):
    data_file = tmp_path / "candidates.json"
    original = CandidateProfile(full_name="Synthetic Example", skills=["Python"])
    data_file.write_text(
        json.dumps([original.model_dump()]),
        encoding="utf-8",
    )
    records = load_candidate_records(data_file)
    records.append({
        "candidate_id": "uploaded-id",
        "profile": CandidateProfile(full_name="Uploaded Example"),
        "source": "uploaded_cv",
        "cv_path": "data/cvs/uploaded-id.txt",
        "persist_metadata": True,
    })
    save_candidate_records(data_file, records)

    saved = json.loads(data_file.read_text(encoding="utf-8"))
    assert saved[0] == original.model_dump()
    assert saved[1]["candidate_id"] == "uploaded-id"
    assert saved[1]["source"] == "uploaded_cv"


def test_cv_upload_adds_validated_profile_and_downloads_matching_file(
    tmp_path, monkeypatch
):
    project_root = tmp_path / "project"
    data_file = project_root / "data" / "candidates.json"
    cv_dir = project_root / "data" / "cvs"
    cv_content = b"%PDF-1.7 original CV bytes"
    profile = CandidateProfile(
        full_name="Avery Candidate",
        email="avery@example.test",
        skills=["Python", "FastAPI"],
        experience_years=2,
    )
    monkeypatch.setattr(streamlit_app, "PROJECT_ROOT", project_root)
    monkeypatch.setattr(streamlit_app, "CANDIDATES_FILE", data_file)
    monkeypatch.setattr(streamlit_app, "CV_DIRECTORY", cv_dir)
    monkeypatch.setattr(
        streamlit_app,
        "extract_text_from_file",
        lambda _content, _extension: "verified CV text",
    )
    monkeypatch.setattr(
        streamlit_app,
        "extract_candidate_profile",
        lambda _text: profile,
    )

    created = streamlit_app.process_cv_upload("candidate.pdf", cv_content, [])
    stored = load_candidate_records(data_file)
    assert len(stored) == 1
    assert created["candidate_id"] == stored[0]["candidate_id"]
    assert stored[0]["profile"] == profile
    assert stored[0]["content_sha256"]

    with pytest.raises(ValueError, match="already been added"):
        streamlit_app.process_cv_upload(
            "duplicate.pdf",
            cv_content,
            stored,
        )

    second = streamlit_app.process_cv_upload(
        "second.txt",
        b"another original CV",
        stored,
    )
    stored.append(second)
    assert len(stored) == 2
    assert stored[0]["candidate_id"] != stored[1]["candidate_id"]

    monkeypatch.setattr(streamlit_app, "CANDIDATES_FILE", data_file)
    downloaded = streamlit_app.original_cv_path(0, profile)
    assert downloaded is not None
    assert downloaded.read_bytes() == cv_content

    with pytest.raises(ValueError, match="Only PDF and TXT"):
        streamlit_app.process_cv_upload("candidate.docx", b"text", stored)
    with pytest.raises(ValueError, match="empty"):
        streamlit_app.process_cv_upload("candidate.txt", b"", stored)

    no_cv_profile = CandidateProfile(full_name="Morgan Candidate")
    save_candidate_records(
        data_file,
        [
            *stored,
            {
                "candidate_id": "candidate-without-cv",
                "profile": no_cv_profile,
            },
        ],
    )
    assert streamlit_app.original_cv_path(1, no_cv_profile) is None


def test_candidate_deletion_is_scoped_to_id_and_cleans_related_records(
    tmp_path, monkeypatch
):
    project_root = tmp_path / "project"
    candidate_file = project_root / "data" / "candidates.json"
    workflow_file = project_root / "data" / "interviews.json"
    cv_dir = project_root / "data" / "cvs"
    cv_dir.mkdir(parents=True)
    monkeypatch.setattr(streamlit_app, "PROJECT_ROOT", project_root)
    monkeypatch.setattr(streamlit_app, "CANDIDATES_FILE", candidate_file)
    monkeypatch.setattr(streamlit_app, "INTERVIEWS_FILE", workflow_file)
    monkeypatch.setattr(streamlit_app, "CV_DIRECTORY", cv_dir)

    same_name_a = CandidateProfile(full_name="Same Name", skills=["Python"])
    same_name_b = CandidateProfile(full_name="Same Name", skills=["SQL"])
    cv_a = b"%PDF-1.7 candidate A"
    cv_b = b"candidate B original text CV"
    cv_path = save_original_cv(
        cv_a, ".pdf", "candidate-a", cv_dir, project_root
    )
    cv_path_b = save_original_cv(
        cv_b, ".txt", "candidate-b", cv_dir, project_root
    )
    records = [
        {
            "candidate_id": "candidate-a",
            "profile": same_name_a,
            "source": "uploaded_cv",
            "cv_path": cv_path,
            "persist_metadata": True,
        },
        {
            "candidate_id": "candidate-b",
            "profile": same_name_b,
            "source": "uploaded_cv",
            "cv_path": cv_path_b,
            "persist_metadata": True,
        },
    ]
    save_candidate_records(candidate_file, records)
    workflow_a = _workflow_for_invitation("candidate-a")
    workflow_a = workflow_a.model_copy(
        update={"answers": ["A answer"] * 10, "status": "submitted"}
    )
    workflow_b = _workflow_for_invitation("candidate-b")
    workflow_b = workflow_b.model_copy(
        update={"answers": ["B answer"] * 10, "status": "submitted"}
    )
    workflows = [workflow_a, workflow_b]
    save_workflows(workflow_file, workflows)

    streamlit_app.delete_candidate_by_id("candidate-a", records, workflows)

    remaining = load_candidate_records(candidate_file)
    saved_workflows = load_workflows(workflow_file)
    assert len(remaining) == 1
    assert remaining[0]["candidate_id"] == "candidate-b"
    assert remaining[0]["profile"] == same_name_b
    assert remaining[0]["persist_metadata"] is True
    assert not (project_root / cv_path).exists()
    assert (project_root / cv_path_b).read_bytes() == cv_b
    assert [workflow.candidate_id for workflow in saved_workflows] == [
        "candidate-b"
    ]
    assert saved_workflows[0].answers == ["B answer"] * 10
    with pytest.raises(LookupError, match="no longer exists"):
        streamlit_app.delete_candidate_by_id(
            "candidate-a",
            remaining,
            saved_workflows,
        )


def test_candidate_delete_cancel_keeps_candidate_data_unchanged():
    from streamlit.testing.v1 import AppTest

    before = streamlit_app.CANDIDATES_FILE.read_bytes()
    records = load_candidate_records(streamlit_app.CANDIDATES_FILE)
    app = AppTest.from_file(
        str(streamlit_app.PROJECT_ROOT / "streamlit_app.py")
    ).run()
    app.radio(key="navigation_selection").set_value("Candidate Pool").run()
    candidate_id = records[0]["candidate_id"]
    app.button(key=f"delete_candidate_{candidate_id}").click().run()
    assert any("Bu adayı silmek istediğinize emin misiniz" in (
        item.value or ""
    ) for item in app.warning)
    assert any(candidate_id in (item.value or "") for item in app.warning)
    app.button(key=f"cancel_delete_candidate_{candidate_id}").click().run()
    assert not app.exception
    assert streamlit_app.CANDIDATES_FILE.read_bytes() == before


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Sude Mercimek", "sude mercimek"),
        ("SUDE MERCİMEK", "Sude Mercimek"),
        ("I", "ı"),
        ("İ", "i"),
        ("I", "i"),
        ("İ", "ı"),
    ],
)
def test_turkish_case_insensitive_candidate_matching(left, right):
    assert normalize_for_matching(left) == normalize_for_matching(right)
    assert streamlit_app.candidate_name_matches(left, right)


def test_candidate_search_preserves_display_name_and_distinct_identities():
    first = CandidateProfile(full_name="Sude Mercimek")
    second = CandidateProfile(full_name="SUDE MERCİMEK")

    assert streamlit_app.candidate_name_matches("sude mercimek", first.full_name)
    assert streamlit_app.candidate_name_matches("sude mercimek", second.full_name)
    assert first.full_name == "Sude Mercimek"
    assert second.full_name == "SUDE MERCİMEK"
    assert "candidate-a" != "candidate-b"


def test_scoring_matches_candidate_skills_inside_job_criteria():
    candidate = CandidateProfile(
        full_name="Backend Candidate",
        skills=["Python", "REST APIs", "FastAPI", "SQL"],
        experience_years=0,
    )
    job = JobDescription(
        title="Junior Python Backend Developer",
        description="",
        required_skills=[
            "Basic-to-intermediate Python programming skills.",
            "Understanding of REST APIs, HTTP methods, and status codes.",
            "Familiarity with FastAPI, Flask, or Django.",
            "Basic SQL and relational database knowledge.",
        ],
    )
    score = streamlit_app.score_candidate(candidate, job)

    assert score["total_score"] == 60.0
    assert score["score_breakdown"] == {
        "required_skills": 60.0,
        "experience": 0.0,
        "preferred_skills": 0.0,
    }
    assert len(score["evidence"]["matched_required_skills"]) == 4


def test_matching_score_store_handles_new_candidates_and_jobs(tmp_path):
    cache_file = tmp_path / "matching_scores.json"
    candidate_a = {
        "candidate_id": "candidate-a",
        "profile": CandidateProfile(
            full_name="Backend Candidate",
            skills=["Python"],
        ),
    }
    candidate_b = {
        "candidate_id": "candidate-b",
        "profile": CandidateProfile(
            full_name="Unrelated Candidate",
            skills=["Go"],
        ),
    }
    job_a = {
        "id": "job-a",
        "active": True,
        "job": JobDescription(
            title="Python role",
            description="",
            required_skills=["Python programming"],
        ),
    }
    job_b = {
        "id": "job-b",
        "active": True,
        "job": JobDescription(
            title="Go role",
            description="",
            required_skills=["Go development"],
        ),
    }

    scores = refresh_matching_scores([], [job_a], cache_file)
    assert scores == {}
    scores = refresh_matching_scores([candidate_a], [job_a], cache_file)
    score_a = scores[("candidate-a", "job-a")]["total_score"]
    assert score_a == 60.0

    cv_first_cache = tmp_path / "cv-first-scores.json"
    assert refresh_matching_scores([candidate_a], [], cv_first_cache) == {}
    cv_first_scores = refresh_matching_scores(
        [candidate_a],
        [job_a],
        cv_first_cache,
    )
    assert cv_first_scores[("candidate-a", "job-a")]["total_score"] == score_a

    cached_bytes = cache_file.read_bytes()
    repeated = refresh_matching_scores([candidate_a], [job_a], cache_file)
    assert repeated == scores
    assert cache_file.read_bytes() == cached_bytes

    scores = refresh_matching_scores(
        [candidate_a],
        [job_a, job_b],
        cache_file,
    )
    assert set(scores) == {
        ("candidate-a", "job-a"),
        ("candidate-a", "job-b"),
    }

    scores = refresh_matching_scores(
        [candidate_a, candidate_b],
        [job_a, job_b],
        cache_file,
    )
    assert set(scores) == {
        ("candidate-a", "job-a"),
        ("candidate-a", "job-b"),
        ("candidate-b", "job-a"),
        ("candidate-b", "job-b"),
    }
    assert scores[("candidate-a", "job-a")]["total_score"] == score_a
    assert scores[("candidate-b", "job-a")]["total_score"] < score_a
    assert scores[("candidate-b", "job-b")]["total_score"] > 0
    candidate_b_score = scores[("candidate-b", "job-a")]["total_score"]

    updated_candidate = {
        **candidate_a,
        "profile": candidate_a["profile"].model_copy(
            update={"skills": ["Go"]}
        ),
    }
    updated = refresh_matching_scores(
        [updated_candidate, candidate_b],
        [job_a, job_b],
        cache_file,
    )
    assert updated[("candidate-a", "job-a")]["total_score"] < score_a
    assert updated[("candidate-b", "job-a")]["total_score"] == candidate_b_score
    updated_job = {
        **job_a,
        "job": job_a["job"].model_copy(
            update={"required_skills": ["Python", "SQL"]}
        ),
    }
    job_updated_scores = refresh_matching_scores(
        [candidate_a, candidate_b],
        [updated_job, job_b],
        cache_file,
    )
    assert job_updated_scores[("candidate-a", "job-a")]["total_score"] < score_a


def test_arif_profile_scores_against_junior_python_backend_job():
    job_record = next(
        item
        for item in streamlit_app.load_jobs()
        if item["job"].title == "Junior Python Backend Developer"
    )
    candidate = CandidateProfile(
        full_name="Arif Ölmez",
        skills=[
            "Python",
            "FastAPI",
            "REST APIs",
            "Pydantic",
            "SQLAlchemy",
            "PostgreSQL",
            "Git",
            "Docker",
            "pytest",
            "Postman",
            "Linux",
            "SQL",
        ],
        experience_years=0,
        projects=["Task Management REST API", "Inventory Tracking Service"],
    )
    relevant_score = streamlit_app.score_candidate(candidate, job_record["job"])
    unrelated_score = streamlit_app.score_candidate(
        CandidateProfile(
            full_name="Unrelated Profile",
            skills=["Graphic Design"],
            experience_years=0,
        ),
        job_record["job"],
    )

    assert relevant_score["total_score"] > 0
    assert relevant_score["total_score"] > unrelated_score["total_score"]
    assert relevant_score["score_breakdown"]["required_skills"] > 0
    assert relevant_score["score_breakdown"]["preferred_skills"] > 0


def test_interview_and_evaluation_name_checks_ignore_turkish_case(
    monkeypatch,
):
    candidate = CandidateProfile(full_name="Sude Mercimek", skills=["Python"])
    job = junior_ai_engineer_job
    generated = _question_set("SUDE MERCİMEK")
    _mock_gemini(monkeypatch, interview_service, generated.model_dump_json())
    assert interview_service.generate_interview_questions(candidate, job) == generated

    evaluation_data = _evaluation_payload("sude mercimek")
    _mock_gemini(
        monkeypatch,
        evaluation_service,
        json.dumps(evaluation_data),
    )
    result = evaluation_service.evaluate_interview_answers(
        candidate,
        job,
        generated,
        ["A relevant answer"] * 10,
    )
    assert result.candidate_name == "sude mercimek"
    assert candidate.full_name == "Sude Mercimek"


def test_profile_extraction_validates_mocked_gemini_response(monkeypatch):
    profile = CandidateProfile(
        full_name="Avery Candidate",
        skills=["Python"],
        summary="Built Python services.",
    )
    _mock_gemini(monkeypatch, profile_extractor, profile.model_dump_json())

    assert profile_extractor.extract_candidate_profile("CV states Python") == profile
    with pytest.raises(ValueError, match="empty"):
        profile_extractor.extract_candidate_profile(" ")


def test_gemini_config_loads_project_dotenv_without_revealing_value(monkeypatch):
    seen = {}

    def fake_load_dotenv(*, dotenv_path, override):
        seen["path"] = dotenv_path
        seen["override"] = override
        monkeypatch.setenv("GEMINI_API_KEY", "test-only-placeholder")
        return True

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(gemini_config, "load_dotenv", fake_load_dotenv)

    configured_key = gemini_config.get_gemini_api_key()
    assert configured_key == "test-only-placeholder"
    assert seen == {
        "path": gemini_config.PROJECT_ROOT / ".env",
        "override": False,
    }


def test_gemini_config_has_clear_missing_key_message(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(gemini_config, "load_dotenv", lambda **_kwargs: False)

    with pytest.raises(ValueError, match="project-root .env file"):
        gemini_config.get_gemini_api_key()


def test_gemini_runtime_errors_are_reported_without_provider_payloads():
    class BrokenModels:
        def generate_content(self, **_kwargs):
            raise RuntimeError("sensitive provider payload")

    client = SimpleNamespace(models=BrokenModels())
    with pytest.raises(gemini_config.GeminiRequestError) as error:
        gemini_config.generate_gemini_content(client, contents="test")
    assert "network access" in str(error.value)
    assert "sensitive provider payload" not in str(error.value)


def test_question_generation_validates_ten_questions_and_candidate_identity(
    monkeypatch,
):
    candidate = CandidateProfile(full_name="Avery Candidate", skills=["Python"])
    questions = _question_set()
    _mock_gemini(monkeypatch, interview_service, questions.model_dump_json())

    generated = interview_service.generate_interview_questions(
        candidate, junior_ai_engineer_job
    )
    assert len(generated.questions) == 10

    mismatched = _question_set("Different Candidate")
    _mock_gemini(monkeypatch, interview_service, mismatched.model_dump_json())
    with pytest.raises(ValueError, match="do not match"):
        interview_service.generate_interview_questions(
            candidate, junior_ai_engineer_job
        )

    invalid = {
        "candidate_name": candidate.full_name,
        "questions": [questions.questions[0].model_dump()],
    }
    _mock_gemini(monkeypatch, interview_service, json.dumps(invalid))
    with pytest.raises(ValidationError):
        interview_service.generate_interview_questions(
            candidate, junior_ai_engineer_job
        )


def test_evaluation_validates_answers_and_returns_rubric_results(monkeypatch):
    candidate = CandidateProfile(full_name="Avery Candidate", skills=["Python"])
    questions = _question_set()
    answers = [f"Answer {index}" for index in range(1, 11)]
    response = _evaluation_payload()
    _mock_gemini(monkeypatch, evaluation_service, json.dumps(response))

    evaluation = evaluation_service.evaluate_interview_answers(
        candidate, junior_ai_engineer_job, questions, answers
    )
    assert evaluation.question_results[0].score == 3
    assert evaluation_score(evaluation) == 75

    with pytest.raises(ValueError, match="non-empty answer"):
        evaluation_service.evaluate_interview_answers(
            candidate, junior_ai_engineer_job, questions, [""] * 10
        )
    mismatched_questions = _question_set("Different Candidate")
    with pytest.raises(ValueError, match="do not belong"):
        evaluation_service.evaluate_interview_answers(
            candidate, junior_ai_engineer_job, mismatched_questions, answers
        )

    response["question_results"][0]["question_index"] = 2
    _mock_gemini(monkeypatch, evaluation_service, json.dumps(response))
    with pytest.raises(ValidationError):
        evaluation_service.evaluate_interview_answers(
            candidate, junior_ai_engineer_job, questions, answers
        )


def test_workflow_persistence_isolated_by_job_and_candidate(tmp_path):
    question_set = _question_set()
    workflow = InterviewWorkflow(
        job_id="job-a",
        candidate_id="candidate-a",
        candidate_name="Avery Candidate",
        questions=question_set,
        answers=[""] * 10,
        job_match_score=82,
        score_breakdown={"required_skills": 50},
        evidence={"matched_required_skills": ["Python"]},
    )
    file_path = tmp_path / "interviews.json"
    save_workflows(file_path, [workflow])
    loaded = load_workflows(file_path)

    assert workflow_for(loaded, "job-a", "candidate-a") == workflow
    assert workflow_for(loaded, "job-b", "candidate-a") is None
    assert workflow_for(loaded, "job-a", "candidate-b") is None

    updated = workflow.model_copy(update={"answers": ["saved"] * 10})
    replaced = upsert_workflow(loaded, updated)
    assert len(replaced) == 1
    assert replaced[0].answers == ["saved"] * 10


def _workflow_for_invitation(candidate_id="candidate-a", job_id="job-a"):
    return InterviewWorkflow(
        job_id=job_id,
        candidate_id=candidate_id,
        candidate_name="Avery Candidate",
        questions=_question_set(),
        job_match_score=82,
        score_breakdown={"required_skills": 50},
        evidence={"matched_required_skills": ["Python"]},
    )


def test_invitation_tokens_are_hashed_scoped_single_use_and_persistent(tmp_path):
    workflow = _workflow_for_invitation()
    invited, token = issue_invitation(workflow, date.today() + timedelta(days=1))
    assert invited.invite_token_hash != token
    assert workflow_for_invite_token([invited], token) == invited
    assert workflow_for_invite_token(
        [_workflow_for_invitation("different-candidate")], token
    ) is None
    assert workflow_for_invite_token([invited], "wrong-token") is None

    with pytest.raises(ValueError, match="answer every question"):
        submit_candidate_answers(invited, [""] * 10)

    submitted = submit_candidate_answers(
        invited,
        [f"Answer {index}" for index in range(10)],
    )
    assert submitted.status == "submitted"
    assert submitted.submitted_at is not None
    with pytest.raises(ValueError, match="already been submitted"):
        submit_candidate_answers(submitted, ["changed"] * 10)
    with pytest.raises(ValueError, match="cannot be replaced"):
        issue_invitation(submitted, date.today() + timedelta(days=1))

    file_path = tmp_path / "interviews.json"
    save_workflows(file_path, [invited, submitted])
    persisted_json = file_path.read_text(encoding="utf-8")
    assert token not in persisted_json
    assert invited.invite_token_hash in persisted_json
    assert load_workflows(file_path)[1].answers == submitted.answers


def test_invitation_expiry_is_checked():
    invited, _ = issue_invitation(
        _workflow_for_invitation(),
        date.today() + timedelta(days=1),
    )
    invited = invited.model_copy(
        update={"invite_deadline": date.today() - timedelta(days=1)}
    )
    assert invitation_is_expired(invited)
    with pytest.raises(ValueError, match="expired"):
        submit_candidate_answers(invited, ["answer"] * 10)


def test_email_service_reports_missing_smtp_without_crashing(monkeypatch):
    for name in (
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_FROM",
        "SMTP_USERNAME",
        "SMTP_PASSWORD",
        "APP_BASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)

    settings, missing = smtp_settings_from_env()
    assert settings is None
    assert "SMTP_HOST" in missing
    with pytest.raises(ValueError, match="Email delivery is not configured"):
        send_interview_invitation(
            "candidate@example.test",
            "Avery Candidate",
            "Python Engineer",
            "https://example.test/?candidate_token=token",
            date.today().isoformat(),
        )


def test_email_service_sends_using_environment_settings(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_FROM", "hr@example.test")
    monkeypatch.setenv("SMTP_USERNAME", "hr-user")
    monkeypatch.setenv("SMTP_PASSWORD", "test-only-password")
    monkeypatch.setenv("APP_BASE_URL", "https://recruit.example.test/")
    monkeypatch.delenv("SMTP_USE_SSL", raising=False)
    monkeypatch.delenv("SMTP_USE_STARTTLS", raising=False)
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent["connection"] = (host, port, timeout)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def starttls(self, context):
            sent["starttls"] = context is not None

        def login(self, username, password):
            sent["login"] = (username, password)

        def send_message(self, message):
            sent["message"] = message

    monkeypatch.setattr("app.services.email_service.smtplib.SMTP", FakeSMTP)
    send_interview_invitation(
        "candidate@example.test",
        "Avery Candidate",
        "Python Engineer",
        "https://recruit.example.test/?candidate_token=test-token",
        "2026-12-10",
    )
    assert sent["connection"][:2] == ("smtp.example.test", 587)
    assert sent["starttls"] is True
    assert sent["login"][0] == "hr-user"
    assert "Python Engineer" in sent["message"]["Subject"]
    assert "2026-12-10" in sent["message"].get_content()


def test_candidate_portal_only_exposes_token_owner_and_persists_submission(tmp_path):
    candidate_a = _workflow_for_invitation("candidate-a")
    candidate_b = _workflow_for_invitation("candidate-b")
    candidate_b = candidate_b.model_copy(
        update={
            "candidate_name": "Blair Candidate",
            "questions": _question_set("Blair Candidate"),
        }
    )
    invited_a, token_a = issue_invitation(
        candidate_a,
        date.today() + timedelta(days=1),
    )
    invited_b, _token_b = issue_invitation(
        candidate_b,
        date.today() + timedelta(days=1),
    )
    workflows = [invited_a, invited_b]
    data_file = tmp_path / "interviews.json"
    save_workflows(data_file, workflows)

    script = f"""
import streamlit_app
from pathlib import Path
from app.services.workflow_store import load_workflows
streamlit_app.INTERVIEWS_FILE = Path({str(data_file)!r})
jobs = [{{"id": "job-a", "job": __import__("app.models.job", fromlist=["JobDescription"]).JobDescription(title="Python Engineer", description=""), "active": True}}]
workflows = load_workflows(streamlit_app.INTERVIEWS_FILE)
streamlit_app.render_candidate_interview_portal({token_a!r}, jobs, workflows)
"""
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_string(script).run()
    assert not app.exception
    assert len(app.text_area) == 10
    assert any("Avery Candidate" in (item.value or "") for item in app.markdown)
    assert not any("Blair Candidate" in (item.value or "") for item in app.markdown)

    for answer_box in app.text_area:
        answer_box.set_value("My submitted answer")
    app.button[0].click().run()
    assert not app.exception
    assert any("submitted successfully" in (item.value or "").lower() for item in app.success)
    saved = load_workflows(data_file)
    assert workflow_for_invite_token(saved, token_a).status == "submitted"
    assert workflow_for_invite_token(saved, token_a).answers == [
        "My submitted answer"
    ] * 10


def test_main_candidate_token_route_hides_hr_navigation():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(
        str(streamlit_app.PROJECT_ROOT / "streamlit_app.py")
    )
    app.query_params["candidate_token"] = "invalid-test-token"
    app.run()
    assert not app.exception
    assert any("invalid or has been replaced" in (item.value or "") for item in app.error)
    assert len(app.radio) == 0


def test_overview_job_card_deep_link_opens_job_details():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(
        str(streamlit_app.PROJECT_ROOT / "streamlit_app.py")
    ).run()
    assert not app.exception
    active_cards = [
        item.value for item in app.markdown
        if item.value and 'class="overview-job-card"' in item.value
    ]
    assert active_cards
    assert all('target="_self"' in card for card in active_cards)
    app.query_params["job_id"] = "junior-ai-engineer"
    app.run()
    assert not app.exception
    assert any("Junior AI Engineer" in (item.value or "") for item in app.title)
    assert any(
        "Interview invitations and evaluations" in (item.value or "")
        for item in app.subheader
    )
    second_job_id = next(
        item["id"]
        for item in streamlit_app.load_jobs()
        if item["id"] != "junior-ai-engineer"
    )
    app.query_params["job_id"] = second_job_id
    app.run()
    assert not app.exception
    second_job = next(
        item for item in streamlit_app.load_jobs()
        if item["id"] == second_job_id
    )
    assert any(item.value == second_job["job"].title for item in app.title)


def test_overview_filters_jobs_by_active_status_without_navigation():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(
        str(streamlit_app.PROJECT_ROOT / "streamlit_app.py")
    ).run()
    assert not app.exception
    status_filter = app.radio(key="overview_job_status")
    assert status_filter.value == "active"
    assert not any(
        button.label in {"Open Candidate Pool", "Add CV to Candidate Pool"}
        for button in app.button
    )
    active_titles = [
        item["job"].title
        for item in streamlit_app.load_jobs()
        if item["active"] is True
    ]
    inactive_titles = [
        item["job"].title
        for item in streamlit_app.load_jobs()
        if item["active"] is False
    ]
    active_cards = [
        item.value for item in app.markdown
        if item.value and 'class="overview-job-card"' in item.value
    ]
    assert len(active_cards) == len(active_titles)
    for title in active_titles:
        assert any(title in card for card in active_cards)

    status_filter.set_value("inactive").run()
    assert not app.exception
    assert app.radio(key="overview_job_status").value == "inactive"
    inactive_cards = [
        item.value for item in app.markdown
        if item.value and 'class="overview-job-card"' in item.value
    ]
    assert len(inactive_cards) == len(inactive_titles)
    for title in inactive_titles:
        assert any(title in card for card in inactive_cards)
    assert app.session_state["page_view"] == "Overview"


def test_job_profile_and_back_navigation_preserve_intended_pages():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(
        str(streamlit_app.PROJECT_ROOT / "streamlit_app.py")
    ).run()
    app.query_params["job_id"] = "junior-ai-engineer"
    app.run()
    assert not app.exception

    candidates = load_candidates(str(streamlit_app.CANDIDATES_FILE))
    candidate_name = candidates[0].full_name
    profile_button = next(
        button
        for button in app.button
        if button.label == f"View {candidate_name} profile"
    )
    profile_button.click().run()
    assert not app.exception
    assert any(item.value == candidate_name for item in app.title)

    app.button(key="candidate_profile_back").click().run()
    assert not app.exception
    assert any(item.value == "Junior AI Engineer" for item in app.title)
    assert app.radio(key="navigation_selection").value == "Job Listings"

    app.button(key="back_to_jobs").click().run()
    assert not app.exception
    assert any(item.value == "Job Listings" for item in app.title)
    assert "job_id" not in app.query_params


def test_synthetic_candidate_profile_has_no_cv_download():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(
        str(streamlit_app.PROJECT_ROOT / "streamlit_app.py")
    ).run()
    app.radio(key="navigation_selection").set_value("Candidate Pool").run()
    assert app.get("file_uploader")
    assert any(
        button.label == "Analyze and add CVs"
        for button in app.button
    )
    candidate_name = load_candidates(
        str(streamlit_app.CANDIDATES_FILE)
    )[0].full_name
    app.button(key="pool_profile_0").click().run()

    assert not app.exception
    assert any(item.value == candidate_name for item in app.title)
    assert any(
        "CV mevcut değil" in (item.value or "")
        for item in app.info
    )
    assert not app.get("download_button")


def test_job_fingerprint_changes_when_requirements_change():
    original = JobDescription(
        title="Python Engineer",
        description="Build services.",
        required_skills=["Python"],
    )
    updated = original.model_copy(update={"required_skills": ["Python", "FastAPI"]})
    assert job_fingerprint(original) == job_fingerprint(original)
    assert job_fingerprint(original) != job_fingerprint(updated)


def test_job_specific_ranking_and_top_two_recommendations():
    candidates = [
        CandidateProfile(full_name="Python Candidate", skills=["Python"]),
        CandidateProfile(full_name="Java Candidate", skills=["Java"]),
    ]
    python_job = JobDescription(
        title="Python Engineer",
        description="",
        required_skills=["Python"],
    )
    java_job = JobDescription(
        title="Java Engineer",
        description="",
        required_skills=["Java"],
    )
    assert rank_candidates(candidates, python_job)[0]["full_name"] == "Python Candidate"
    assert rank_candidates(candidates, java_job)[0]["full_name"] == "Java Candidate"

    evaluated = []
    for candidate_id, name, score, match_score in [
        ("c1", "Avery Candidate", 4, 90),
        ("c2", "Blair Candidate", 3, 99),
        ("c3", "Casey Candidate", 2, 95),
    ]:
        results = [
            QuestionEvaluation(
                question_index=index,
                score=score,
                explanation="Evidence-based assessment.",
            )
            for index in range(1, 11)
        ]
        evaluated.append(
            InterviewWorkflow(
                job_id="job-a",
                candidate_id=candidate_id,
                candidate_name=name,
                questions=_question_set(name),
                evaluation=InterviewEvaluation(
                    candidate_name=name,
                    question_results=results,
                    overall_explanation="Consistent responses.",
                ),
                job_match_score=match_score,
                score_breakdown={},
                evidence={},
            )
        )

    recommendations = recommend_top_candidates(evaluated, limit=2)
    assert [item["candidate_id"] for item in recommendations] == ["c1", "c2"]
    assert len(recommendations[0]["supporting_evidence"]) == 10


def test_mocked_end_to_end_shortlist_to_top_two(tmp_path, monkeypatch):
    candidates = load_candidates(str(streamlit_app.CANDIDATES_FILE))
    records = load_candidate_records(streamlit_app.CANDIDATES_FILE)
    ranked = rank_candidates(candidates, junior_ai_engineer_job)
    candidate_indexes = streamlit_app.map_ranked_candidate_indexes(
        candidates, junior_ai_engineer_job, ranked
    )
    shortlist = [
        (ranked[index], candidate_index)
        for index, candidate_index in enumerate(candidate_indexes[:5])
        if candidate_index is not None
    ]
    assert len(candidates) == 20
    assert len(shortlist) == 5

    workflows = []
    answers = [f"Candidate response {index}" for index in range(10)]
    for rank, (ranked_candidate, candidate_index) in enumerate(shortlist):
        candidate = candidates[candidate_index]
        question_set = _question_set(candidate.full_name)
        _mock_gemini(
            monkeypatch,
            interview_service,
            question_set.model_dump_json(),
        )
        generated = interview_service.generate_interview_questions(
            candidate, junior_ai_engineer_job
        )
        assert len(generated.questions) == 10

        payload = _evaluation_payload(
            candidate.full_name,
            score=4 - rank,
        )
        _mock_gemini(monkeypatch, evaluation_service, json.dumps(payload))
        evaluation = evaluation_service.evaluate_interview_answers(
            candidate,
            junior_ai_engineer_job,
            generated,
            answers,
        )
        score = streamlit_app.score_candidate(
            candidate, junior_ai_engineer_job
        )
        workflows.append(
            InterviewWorkflow(
                job_id="sample-job",
                candidate_id=records[candidate_index]["candidate_id"],
                candidate_name=candidate.full_name,
                questions=generated,
                job_fingerprint=job_fingerprint(junior_ai_engineer_job),
                answers=answers,
                evaluation=evaluation,
                job_match_score=score["total_score"],
                score_breakdown=score["score_breakdown"],
                evidence=score["evidence"],
            )
        )

    persisted_path = tmp_path / "interviews.json"
    save_workflows(persisted_path, workflows)
    persisted = load_workflows(persisted_path)
    recommendations = recommend_top_candidates(persisted, limit=2)

    assert len(persisted) == 5
    assert all(len(item.questions.questions) == 10 for item in persisted)
    assert all(len(item.evaluation.question_results) == 10 for item in persisted)
    assert len(recommendations) == 2
    assert recommendations[0]["candidate_name"] == shortlist[0][0]["full_name"]


def test_streamlit_workflow_pages_start_without_api_calls():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(
        str(streamlit_app.PROJECT_ROOT / "streamlit_app.py")
    ).run()
    assert not app.exception
    app.radio(key="navigation_selection").set_value("Interview Process").run()
    assert not app.exception
    assert any("Interview Process" in (item.value or "") for item in app.title)
    app.radio(key="navigation_selection").set_value(
        "Evaluation & Recommendations"
    ).run()
    assert not app.exception
    assert any(
        "Evaluation & Recommendations" in (item.value or "")
        for item in app.title
    )

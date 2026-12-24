import asyncio

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import repository
from app.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_health_is_public_without_api_key(monkeypatch):
    monkeypatch.delenv("API_KEY", raising=False)
    assert client.get("/health").status_code == 200


def test_api_endpoints_reject_missing_or_invalid_api_key(monkeypatch):
    monkeypatch.setenv("API_KEY", "test-api-key")
    assert client.get("/").status_code == 401
    assert client.get("/jobs").status_code == 401
    assert client.get("/jobs", headers={"X-API-Key": "wrong"}).status_code == 401


def test_api_rejects_requests_when_key_is_not_configured(monkeypatch):
    monkeypatch.delenv("API_KEY", raising=False)
    assert client.get("/jobs").status_code == 503


def test_api_documentation_routes_are_disabled():
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


def test_upload_txt_cv(monkeypatch):
    monkeypatch.setenv("API_KEY", "test-api-key")
    response = client.post(
        "/upload-cv",
        headers={"X-API-Key": "test-api-key"},
        files={"file": ("cv.txt", b"Python developer")},
    )
    assert response.status_code == 200
    assert response.json()["extracted_text"] == "Python developer"


def test_upload_wrong_type_is_rejected(monkeypatch):
    monkeypatch.setenv("API_KEY", "test-api-key")
    response = client.post(
        "/upload-cv",
        headers={"X-API-Key": "test-api-key"},
        files={"file": ("cv.exe", b"data")},
    )
    assert response.status_code == 400


def test_upload_rejects_oversized_file_before_full_read(monkeypatch):
    import app.main as main

    monkeypatch.setenv("API_KEY", "test-api-key")
    monkeypatch.setattr(main, "MAX_CV_BYTES", 4)
    response = client.post(
        "/upload-cv",
        headers={"X-API-Key": "test-api-key"},
        files={"file": ("cv.txt", b"12345")},
    )
    assert response.status_code == 413


def test_upload_endpoint_reads_only_limit_plus_one_bytes(monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "MAX_CV_BYTES", 4)

    class OversizedUpload:
        filename = "cv.txt"
        read_limit = None

        async def read(self, size=-1):
            self.read_limit = size
            return b"x" * size

    uploaded_file = OversizedUpload()
    with pytest.raises(HTTPException) as error:
        asyncio.run(main.upload_cv(uploaded_file))

    assert uploaded_file.read_limit == 5
    assert error.value.status_code == 413


def test_upload_rejects_file_content_that_does_not_match_extension(monkeypatch):
    monkeypatch.setenv("API_KEY", "test-api-key")
    response = client.post(
        "/upload-cv",
        headers={"X-API-Key": "test-api-key"},
        files={"file": ("cv.txt", b"%PDF-1.7")},
    )
    assert response.status_code == 400


def test_ranking_endpoint(monkeypatch):
    monkeypatch.setenv("API_KEY", "test-api-key")
    repository.load_sample_data()
    response = client.get(
        "/jobs/sample-job-ai/ranking", headers={"X-API-Key": "test-api-key"}
    )
    assert response.status_code == 200
    scores = [item["score"]["total"] for item in response.json()]
    assert scores == sorted(scores, reverse=True)


def test_ranking_unknown_job_returns_404(monkeypatch):
    monkeypatch.setenv("API_KEY", "test-api-key")
    assert client.get(
        "/jobs/nope/ranking", headers={"X-API-Key": "test-api-key"}
    ).status_code == 404

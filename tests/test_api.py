from fastapi.testclient import TestClient

from app import repository
from app.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_upload_txt_cv():
    response = client.post("/upload-cv", files={"file": ("cv.txt", b"Python developer")})
    assert response.status_code == 200
    assert response.json()["extracted_text"] == "Python developer"


def test_upload_wrong_type_is_rejected():
    response = client.post("/upload-cv", files={"file": ("cv.exe", b"data")})
    assert response.status_code == 400


def test_ranking_endpoint():
    repository.load_sample_data()
    response = client.get("/jobs/sample-job-ai/ranking")
    assert response.status_code == 200
    scores = [item["score"]["total"] for item in response.json()]
    assert scores == sorted(scores, reverse=True)


def test_ranking_unknown_job_returns_404():
    assert client.get("/jobs/nope/ranking").status_code == 404

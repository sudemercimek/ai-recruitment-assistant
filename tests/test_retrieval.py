from app.retrieval import find_evidence, split_into_chunks

CV = """Education
BSc Software Engineering

Projects
Built a REST API with FastAPI and PostgreSQL for a task app.
Trained a churn model with scikit-learn.
"""


def test_chunks_are_not_empty():
    assert all(chunk.strip() for chunk in split_into_chunks(CV))


def test_finds_related_line():
    evidence = find_evidence(CV, ["REST API", "scikit-learn"])
    assert "FastAPI" in evidence["REST API"]
    assert "churn" in evidence["scikit-learn"]


def test_unrelated_skill_has_no_evidence():
    assert "Kubernetes" not in find_evidence(CV, ["Kubernetes"])


def test_empty_text_returns_nothing():
    assert find_evidence("", ["Python"]) == {}

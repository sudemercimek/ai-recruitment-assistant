# Junior AI Engineer Project Guide

This project is a modular monolith: one codebase with clear application areas, exposed
through a Streamlit interface and a FastAPI API. It is a learning and demo project, not
an already deployed production service.

## Technologies and their roles

| Technology | What it does here |
|---|---|
| Python | Implements the application and its business rules. |
| Streamlit | Provides the HR screens and the candidate interview portal. |
| FastAPI | Exposes a small REST API for health checks, CV upload, jobs, and ranking. |
| Pydantic | Validates application data and structured Gemini responses. |
| Gemini API | Extracts CV profiles, creates interview questions, and evaluates answers. |
| SQLAlchemy | Maps Python persistence models to PostgreSQL tables and handles database sessions. |
| PostgreSQL | Stores users, jobs, candidates, interviews, invitations, and sessions. |
| Alembic | Applies versioned database schema changes without recreating the database manually. |
| scikit-learn | Finds CV text related to required skills with TF-IDF and cosine similarity. |
| pypdf | Extracts text from supported PDF files; scanned-image OCR is not included. |
| pytest | Runs automated tests with a fake Gemini implementation. |
| Ruff | Checks Python code for common style and correctness issues. |
| Docker Compose | Starts PostgreSQL, runs migrations, and starts the app and API locally. |
| GitHub Actions | Runs linting, tests, PostgreSQL migrations, and a Docker image build on changes. |

## Main request flow

1. A CV is checked and read by `app.cv_reader`.
2. `app.privacy` removes common identifying details locally before text is sent to Gemini.
3. `app.extractor` asks Gemini for a validated profile. Original CV text stays in the app.
4. `app.scoring` ranks candidates with Python rules; it does not call Gemini.
5. `app.retrieval` uses TF-IDF to find relevant CV excerpts for interview questions.
6. `app.interview` creates questions and manages invitation and answer flows.
7. `app.evaluation` sends sanitized questions and answers for rubric-based grading.
8. `app.repository` and `app.database` store and load data using SQLAlchemy sessions.

## Local commands

```bash
python -m pip install -r requirements-dev.txt
python -m ruff check .
python -m pytest -q
alembic upgrade head
docker compose up --build
```

For a Python run outside Docker, configure `DATABASE_URL` to point to a local PostgreSQL
database. In Compose, use the `db` hostname from `.env.example`. The first Admin account
is created interactively with `python -m app.bootstrap_admin`.

## Important limitations

CV redaction uses patterns and name heuristics; it is not guaranteed anonymization. Review
the sanitized text before using real personal data. This project has no OCR for scanned
PDFs, no production backup/restore procedure, and no external production deployment.

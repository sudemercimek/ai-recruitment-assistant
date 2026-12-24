# AI Recruitment Assistant

A small decision-support tool for HR teams, built as an AI Engineering portfolio project (MVP).
It reads CVs with an LLM, ranks candidates with simple rules, creates interview questions,
and grades the answers with a fixed rubric. **People make the final decision, not the AI.**

> Status: MVP for learning and demos. It is **not** ready for real recruitment data
> (see [Limitations](#limitations)).

## What it does

1. **Jobs**: create jobs with required and preferred skills.
2. **Candidates**: upload a PDF/TXT CV. Gemini extracts a profile, a human reviews and saves it.
3. **Ranking**: candidates get a score by fixed rules (no AI). The top 5 are shortlisted.
4. **Interviews**: Gemini writes 10 questions for each shortlisted candidate.
   HR creates a one-time invitation link.
5. **Candidate portal**: the candidate opens the link and answers the questions.
6. **Evaluation**: Gemini grades each answer from 0 to 4 with a rubric.
   The top 2 candidates are shown to HR with the reasons.

## How the score works

| Part | Points | How |
|---|---|---|
| Required skills | 60 | share of required skills the candidate has |
| Experience | 25 | years / 2 (maximum 2 years, or the job minimum if higher) |
| Preferred skills | 15 | share of preferred skills the candidate has |

Skills are compared after small clean-ups (lowercase, plural "s", aliases like `ML` = `Machine Learning`).
`API` does **not** match `REST API`. The result shows matched and missing skills, so HR can see why.

## Where the AI is used (and where it is not)

| Task | Method |
|---|---|
| CV to structured profile | Gemini, JSON schema + Pydantic validation |
| Candidate ranking | Plain Python rules (no AI) |
| CV evidence for each skill | TF-IDF keyword search (scikit-learn) |
| Interview questions | Gemini, with locally sanitized CV excerpts and professional profile fields |
| Answer grading | Gemini, with locally sanitized answers and a fixed 0-4 rubric |

The keyword search is a simple retrieval step. There are no embeddings and no vector database yet.

## Tech stack

Python 3.12 · Streamlit (HR interface and candidate portal) · FastAPI (REST API) ·
Google Gemini API (`google-genai`) · Pydantic v2 · PostgreSQL · SQLAlchemy · Alembic ·
scikit-learn (TF-IDF) · pypdf · pytest · Ruff · Docker · GitHub Actions

## Quick start

For a local Python run, use Python 3.12 and PostgreSQL 16. Docker Compose can run the
application and PostgreSQL together. A [Gemini API key](https://aistudio.google.com/apikey)
is needed only for AI features.

```bash
git clone https://github.com/sudemercimek/ai-recruitment-assistant.git
cd ai-recruitment-assistant

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

cp .env.example .env               # replace placeholders; never commit .env
alembic upgrade head
python -m app.bootstrap_admin      # prompts for the initial Admin credentials
streamlit run streamlit_app.py --server.address=0.0.0.0
```

For a local Python run, create a PostgreSQL database and user, then set `DATABASE_URL`
in `.env` to a host-reachable PostgreSQL URL, for example
`postgresql+psycopg://ai_recruitment:YOUR_PASSWORD@localhost:5432/ai_recruitment`.
The `.env.example` URL uses the Compose service hostname `db` and is intended for Docker.
Open http://localhost:8501 and click **Load sample data** on the Dashboard
(20 synthetic candidates and 2 jobs). Ranking works without an API key.
CV extraction, questions and grading need the key.

HR login uses username and password. The initial Admin is created once through the
interactive bootstrap command; it does not accept a password as a command-line argument.
The Admin can create HR users in the **HR Users** page. Passwords are stored as Argon2id
hashes. Login sessions are stored server-side as token hashes, expire after eight hours,
and are revoked on logout or account deactivation.

### REST API (optional)

```bash
uvicorn app.main:app --reload --port 8000
```

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | public health check |
| POST | `/upload-cv` | extract text from a PDF or TXT CV (`X-API-Key` required) |
| GET | `/jobs` | list jobs (`X-API-Key` required) |
| GET | `/jobs/{job_id}/ranking` | rank candidates (`X-API-Key` required) |

Create a strong random API key and put it in the untracked `.env` file:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Copy the generated value to `API_KEY` in `.env`; do not commit or share it. Send it as
the `X-API-Key` header. This key is independent of HR user passwords and sessions.
Without a configured key, protected API requests fail closed. Interactive API docs
(`/docs`, `/redoc`, and `/openapi.json`) are disabled.

### Docker

Docker Engine and the Docker Compose plugin are required. The Compose file defines
PostgreSQL, a one-shot migration service, the Streamlit app, and the FastAPI service.
The app and API wait for PostgreSQL migrations to finish, and their health checks use
their HTTP health endpoints. The image runs as a non-root user and copies only the
application files it needs; `.env` and key files are excluded from the build context.

```bash
cp .env.example .env               # replace the password placeholder and set your keys
docker compose up --build
```

Compose starts PostgreSQL, applies Alembic migrations, then starts Streamlit and FastAPI.
Streamlit: http://localhost:8501 · API: http://localhost:8000. PostgreSQL data is kept
in the named `postgres_data` volume. After startup, create the initial Admin account:

```bash
docker compose exec app python -m app.bootstrap_admin
```

Stop the services with `docker compose down`. This keeps the named database volume.
Do not remove the volume when you need to preserve the database.

### Deploy (Render)

1. Push the project to GitHub (never commit `.env`).
2. In Render choose **New > Blueprint** and select the repository (`render.yaml`).
3. Enter `GEMINI_API_KEY`, `ADMIN_USERNAME` and `ADMIN_PASSWORD` (12+ characters).
4. The container applies migrations, creates the Admin and starts the app.
   Invitation links use Render's public URL automatically.
5. After the first login, remove `ADMIN_PASSWORD` from the environment settings.

Other Docker hosts work too: set `DATABASE_URL`, `GEMINI_API_KEY`, `APP_BASE_URL`
and, for the first start, the two `ADMIN_*` variables. The app listens on `PORT`
(default 8501). Free database plans can expire, so check the plan limits.
The REST API is optional and is not part of this Render setup.

## Configuration

| Variable | Meaning |
|---|---|
| `GEMINI_API_KEY` | your Gemini key (required for AI features) |
| `GEMINI_MODEL` | model name (default `gemini-3.5-flash-lite`) |
| `APP_BASE_URL` | public URL used in invitation links |
| `API_KEY` | random key for non-health FastAPI endpoints; generate it with the command above |
| `DATABASE_URL` | SQLAlchemy URL for PostgreSQL, e.g. `postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE` |

## Candidate invitation links

HR creates a link such as `http://localhost:8501/?token=...`. It is valid for 48 hours;
only the SHA-256 hash is saved, and HR can revoke it or create a replacement. Candidates
answer one question at a time, and drafts are saved as they go. The token is revoked after
final submission, so answers cannot be edited or submitted again. Treat the invitation
URL as a secret and do not include it in logs or public messages. Links are shared by hand
(no email sending). A link on `localhost` only works on your own computer; set
`APP_BASE_URL` to a public address for real candidates.

## Tests

```bash
python -m pytest -q
```

The tests cover scoring, CV reading, retrieval, the database, the interview flow, the API,
and the Streamlit pages. Gemini is replaced by a fake, so no internet or key is needed.
Real Gemini calls are not part of automated tests.

GitHub Actions runs Ruff, applies Alembic migrations twice against a PostgreSQL service,
runs pytest against that PostgreSQL service, validates the Compose configuration, and
builds the Docker image. CI does not use a real Gemini key.

## Architecture

The project is a modular monolith: Streamlit and FastAPI are separate entry points, while
candidate, interview, evaluation, and persistence code stays in the shared `app` package.
SQLAlchemy repositories store application data in PostgreSQL. Alembic owns schema changes.
CV text is sanitized locally before retrieval or Gemini prompts. Ranking is rule-based;
Gemini is used for profile extraction, question generation, and grading.

## Project structure

```
app/
  config.py         settings and constants
  models.py         Pydantic models
  database.py       shared SQLAlchemy engine and session scope
  orm_models.py     SQLAlchemy persistence models and relationships
  repository.py      save / load candidates, jobs, interviews
  auth.py            password hashing and HR session handling
  hr_service.py      HR application operations and authorization
  user_management.py Admin/HR user management
  cv_reader.py      PDF/TXT text extraction
  gemini.py         one wrapper for all Gemini calls
  extractor.py      CV -> profile
  scoring.py        rule-based ranking
  retrieval.py      TF-IDF search in the CV text
  interview.py      questions, invitation links, answers
  evaluation.py     grading and recommendations
  main.py           FastAPI app
migrations/         Alembic environment and schema revisions
start.sh            migrations, first Admin, web app
render.yaml         Render deployment settings
ui/                 one file per Streamlit page
tests/              pytest tests
data/sample_data.json   synthetic demo data
streamlit_app.py    entry point
docs/learning-guide.md  short guide to the project technologies
```

## Responsible AI

- The AI does not make hiring decisions. Scores and grades are shown with reasons for a human to check.
- Ranking uses job-related skills and experience only.
- Before Gemini calls, the app locally removes common direct identifiers (such as contact
  details, dates of birth, and candidate names when detected) and applies simple pattern
  checks for school and company names. Candidate names and emails are excluded from
  question-generation prompts. Only sanitized CV text/profile fields, relevant sanitized
  CV excerpts, or sanitized interview answers are sent to Gemini; original CVs and answers
  remain unchanged in the application database.
- This is heuristic redaction, not guaranteed anonymization. It can miss identifying
  details, especially names, addresses, or organizations written in unusual ways. Use
  synthetic or explicitly consented CVs, and review the sanitized-data behavior before
  real use.
- CV and answer text is treated as untrusted prompt input; the model is told to ignore
  instructions inside it.
- LLM output can be wrong. It is checked against a schema, but not for truth.

## Limitations

- No production PostgreSQL backup/restore procedure yet.
- No audit log or production security review. Do not use real recruitment data yet.
- No OCR for scanned PDFs.
- Skill matching is rule-based, so unusual skill names may be missed.
- The keyword search finds words, not meaning.
- Grades come from one LLM call and are not calibrated against human graders.
- Invitation links are shared by hand.
- No login rate limiting. Use strong passwords.
- It can be started locally with Docker Compose, but has not been deployed to an external
  production environment.

## Roadmap

- Embeddings and a vector database for better CV search
- A small test set to measure the quality of the LLM grades
- Audit logging and a PostgreSQL backup/restore procedure
- Login rate limiting

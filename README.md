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
| Interview questions | Gemini, with the CV lines found by the keyword search |
| Answer grading | Gemini, fixed 0-4 rubric |

The keyword search is a simple retrieval step. There are no embeddings and no vector database yet.

## Tech stack

Python 3.12 · Streamlit (HR interface and candidate portal) · FastAPI (REST API) ·
Google Gemini API (`google-genai`) · Pydantic v2 · SQLite · scikit-learn (TF-IDF) ·
pypdf · pytest · Docker · GitHub Actions

## Quick start

You need Python 3.10+ and a [Gemini API key](https://aistudio.google.com/apikey).

```bash
git clone https://github.com/sudemercimek/ai-recruitment-assistant.git
cd ai-recruitment-assistant

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

cp .env.example .env               # then put your GEMINI_API_KEY in .env
streamlit run streamlit_app.py
```

Open http://localhost:8501 and click **Load sample data** on the Dashboard
(20 synthetic candidates and 2 jobs). Ranking works without an API key.
CV extraction, questions and grading need the key.

### REST API (optional)

```bash
uvicorn app.main:app --reload --port 8000
```

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | health check |
| POST | `/upload-cv` | extract text from a PDF or TXT CV |
| GET | `/jobs` | list jobs |
| GET | `/jobs/{job_id}/ranking` | rank all candidates for a job |

Interactive docs: http://localhost:8000/docs

### Docker

```bash
cp .env.example .env               # add your key
docker compose up --build
```

Streamlit: http://localhost:8501 · API: http://localhost:8000. The database is stored in `./data`.

## Configuration

| Variable | Meaning |
|---|---|
| `GEMINI_API_KEY` | your Gemini key (required for AI features) |
| `GEMINI_MODEL` | model name (default `gemini-3.5-flash-lite`) |
| `APP_PASSWORD` | password for the HR pages (empty = demo mode, no login) |
| `APP_BASE_URL` | public URL used in invitation links |
| `DATABASE_PATH` | SQLite file (default `data/app.db`) |

## Candidate invitation links

HR creates a link such as `http://localhost:8501/?token=...`. Only the SHA-256 hash of the token is saved,
so the link is shown **once**. It stops working after the deadline or after the answers are submitted.
Links are shared by hand (no email sending). A link on `localhost` only works on your own computer;
set `APP_BASE_URL` to a public address for real candidates.

## Tests

```bash
python -m pytest -q
```

The tests cover scoring, CV reading, retrieval, the database, the interview flow, the API,
and the Streamlit pages. Gemini is replaced by a fake, so no internet or key is needed.
Real Gemini calls should be tried by hand.

## Project structure

```
app/
  config.py         settings and constants
  models.py         Pydantic models
  database.py       SQLite connection and tables
  repository.py     save / load candidates, jobs, interviews
  cv_reader.py      PDF/TXT text extraction
  gemini.py         one wrapper for all Gemini calls
  extractor.py      CV -> profile
  scoring.py        rule-based ranking
  retrieval.py      TF-IDF search in the CV text
  interview.py      questions, invitation links, answers
  evaluation.py     grading and recommendations
  main.py           FastAPI app
ui/                 one file per Streamlit page
tests/              pytest tests
data/sample_data.json   synthetic demo data
streamlit_app.py    entry point
```

## Responsible AI

- The AI does not make hiring decisions. Scores and grades are shown with reasons for a human to check.
- Ranking uses job-related skills and experience only.
- Candidate emails are not sent to the LLM. CV and answer text is treated as untrusted input in the prompts
  (the model is told to ignore instructions inside it).
- CV text is sent to Google Gemini. Use synthetic or consented data.
- LLM output can be wrong. It is checked against a schema, but not for truth.

## Limitations

- SQLite file on one machine. No backups, no multi-user safety.
- One shared HR password, no roles, no audit log. Not production security.
- No OCR for scanned PDFs.
- Skill matching is rule-based, so unusual skill names may be missed.
- The keyword search finds words, not meaning.
- Grades come from one LLM call and are not calibrated against human graders.
- Invitation links are shared by hand.
- Not deployed anywhere yet.

## Roadmap

- PostgreSQL instead of SQLite
- Embeddings and a vector database for better CV search
- A small test set to measure the quality of the LLM grades
- User accounts with roles, audit log
- Deployment (Streamlit Community Cloud or Render)

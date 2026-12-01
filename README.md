# AI Recruitment Assistant

An AI-powered recruitment assistant built as a portfolio MVP. It helps HR teams organize candidate profiles, evaluate job requirements, manage technical interviews, and review candidate recommendations.

The application combines deterministic candidate matching with AI-assisted profile extraction, interview question generation, and answer evaluation.

**This project is a decision-support tool, not an autonomous hiring system. Final hiring decisions always remain with human HR professionals.**

## Project Overview

Recruitment teams often need to review large numbers of CVs, compare candidates against job requirements, and coordinate technical interviews.

AI Recruitment Assistant demonstrates how these steps can be supported through a structured workflow:

- Extract structured candidate information from CVs.
- Compare candidate profiles with job requirements.
- Identify the most relevant candidates.
- Generate personalized technical interview questions.
- Collect candidate answers through individual invitation links.
- Evaluate answers using a consistent scoring rubric.
- Present evidence-based recommendations for HR review.

## Key Features

### Job Management
- Create, edit, activate, deactivate, and delete job postings.
- Define required and preferred skills.
- Manage active job openings through the HR interface.

### CV Processing and Candidate Management
- Upload PDF and TXT CV files (up to 10 MB per file).
- Extract text from uploaded documents.
- Use Google Gemini to extract structured candidate profiles.
- Validate extracted information with Pydantic.
- Load candidate profiles from JSON files.
- Search, filter, view, and delete candidate profiles.
- Store uploaded CV files locally.

### Candidate Matching and Ranking
Candidates are ranked using a deterministic scoring mechanism:

| Matching criterion | Weight |
|---|---:|
| Required skills | 60% |
| Relevant experience | 25% |
| Preferred skills | 15% |

- Rank candidates against active job requirements.
- Display matching scores and supporting skill evidence.
- Store calculated scores in a local JSON cache.
- Refresh scores when relevant candidate or job information changes.
- Generate a shortlist of up to five candidates.

### AI-Assisted Technical Interviews
- Generate exactly ten job-specific technical questions using Google Gemini.
- Create individual candidate invitation links.
- Provide a separate candidate portal for answering questions.
- Collect and persist candidate responses.
- Use time-limited, single-use invitation tokens stored as hashes.

### Answer Evaluation and Recommendations
- Evaluate submitted answers using Google Gemini.
- Apply a consistent scoring rubric from 0 to 4.
- Display evaluation results and supporting evidence.
- Rank evaluated candidates and present up to two recommendations.

AI-generated results should always be reviewed by a human before being used in recruitment decisions.

## Workflow

The application follows this recruitment workflow:

<pre>
Candidate Pool
      |
      v
CV Upload & Profile Extraction
      |
      v
Job Requirement Matching
      |
      v
Top 5 Candidate Shortlist
      |
      v
10 Personalized Technical Questions
      |
      v
Candidate Invitation Link
      |
      v
Candidate Answer Submission
      |
      v
AI-Assisted Answer Evaluation
      |
      v
Top 2 Recommendations
      |
      v
Final HR Review
</pre>

The number of candidates depends on the candidate records loaded into the application. The shortlist and recommendation stages support fewer candidates when fewer eligible records or completed evaluations are available.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core application development |
| Streamlit | HR workspace and candidate portal |
| FastAPI | Separate HTTP API |
| Google Gemini API | CV extraction, question generation, and answer evaluation |
| Pydantic v2 | Data models and validation |
| pypdf | PDF text extraction |
| JSON | Local data persistence |
| pytest | Automated testing |
| Git & GitHub | Version control |

**Storage:** The current MVP uses local JSON files and local CV storage. It does not use a relational database.

## Project Structure

```text
ai-recruitment-assistant/
│
├── app/
│   ├── api/
│   ├── models/
│   ├── services/
│   └── main.py
│
├── data/
│   ├── candidates.json
│   ├── jobs.json
│   ├── interviews.json
│   ├── matching_scores.json
│   └── cvs/
│
├── tests/
│
├── streamlit_app.py
├── requirements.txt
└── README.md
```

Some data files and directories are created or updated at runtime.

## Getting Started

### Prerequisites

- Python 3.10 or later
- A Google Gemini API key for AI-powered features

### 1. Clone the Repository

```bash
git clone https://github.com/sudemercimek/ai-recruitment-assistant.git
cd ai-recruitment-assistant
```

### 2. Create a Virtual Environment

**Windows PowerShell:**

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Dependencies

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install pytest
```

### 4. Configure Environment Variables

Create a `.env` file in the project root and add your Gemini API key:

```env
GEMINI_API_KEY=your_gemini_api_key
```

Never commit API keys, credentials, or other sensitive information to GitHub.

### 5. Run the Streamlit Application

```bash
python -m streamlit run streamlit_app.py --server.port 8501
```

Open the application in your browser:

```text
http://localhost:8501
```

## FastAPI Service

The project also includes a separate FastAPI service.

Start the API:

```bash
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### Available Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | Service information |
| GET | `/health` | Health check |
| POST | `/upload-cv` | Extract text from an uploaded PDF or TXT CV |

The CV upload endpoint extracts and returns document text. The main candidate and interview workflow is handled by the Streamlit application.

## Candidate Invitations

HR users can generate individual candidate invitation links and share them manually.

Candidates can use these links to access their interview portal and submit answers to the generated technical questions.

The application supports optional SMTP configuration, but automated email delivery is not configured by default in this MVP.

For local testing, invitation links may only be accessible from the machine running the application. External candidates require the application to be accessible through a reachable URL.

## Running Tests

Run the automated test suite:

```bash
python -m pytest -q
```

The tests cover application logic, workflows, and Streamlit behavior. External Gemini and SMTP interactions are mocked where applicable.

A successful automated test run does not guarantee that external API services or email delivery are configured correctly. Those integrations require separate manual testing.

## Responsible AI and Data Privacy

This project is designed with a human-in-the-loop approach.

- The application does not make autonomous hiring decisions.
- Candidate matching is based on job-related skills and reported experience.
- Demographic or irrelevant personal characteristics should not be used as evaluation criteria.
- AI-generated profiles, questions, and evaluations may contain inaccurate information.
- HR professionals must review AI-generated outputs and supporting evidence.
- Synthetic candidate profiles and CVs should be used for demonstrations and testing.
- Candidate CVs, personal information, answers, and invitation links must be treated as sensitive data.
- CV text and relevant candidate information are sent to Google Gemini for AI-powered processing.

The current MVP uses local file storage and does not provide production-grade authentication, authorization, audit logging, or data retention controls.

## Current Limitations

This project is an MVP and is not intended for production recruitment environments.

Current limitations include:

- Local JSON-based persistence instead of a database.
- Local CV file storage.
- No production authentication or authorization system.
- No OCR support for scanned PDF documents.
- Optional SMTP email delivery requires additional configuration.
- AI-generated results require human review.
- The FastAPI service is separate from the main Streamlit workflow.
- Deployment, scalability, and production security have not yet been implemented.

## Future Improvements

Planned improvements for future versions:

- Docker and Docker Compose integration.
- PostgreSQL database integration.
- Improved backend architecture and database management.
- Authentication and role-based access control.
- Retrieval-Augmented Generation (RAG) for CV and job-description analysis.
- Improved LLM evaluation and monitoring.
- Automated testing and CI/CD pipelines.
- Cloud deployment and production infrastructure.
- Enhanced data privacy, audit logging, and retention policies.

---

**Built as a practical AI Engineering portfolio project.**
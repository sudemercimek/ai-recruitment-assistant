# Changes

## Deploy-ready update

**Bugs fixed**
- CV work periods such as `01.2021 - 03.2023` were removed as phone numbers.
- A URL in a profile crashed interview question generation.
- Turkish personal details (name, birth date, ID number, university) reached Gemini.
- The review form suggested "Candidate" as the name.
- The "Next" button stayed disabled until the candidate clicked outside the answer box.
- After submitting, the candidate could see "This link is not valid".
- `.streamlit/config.toml` was not copied into the Docker image.
- `postgres://` database URLs from hosting services did not work.

**Added**
- HR score and notes, stored apart from the AI evaluation (migration `0004_hr_review`).
- Evidence quote for each AI question score.
- Enable HR accounts and reset their passwords.
- Every candidate can be scored and sorted against a job on the Candidates page.
- `start.sh`, `render.yaml`, first Admin from environment variables.

**Removed**
- The old SQLite import script, placeholder panels and a disabled "Send" button.

## Design and local URL update

- Calmer theme, simpler sidebar and dashboard, status badges, narrow candidate page.
- Docker now prints `http://localhost:8501` instead of the container's internal IP.

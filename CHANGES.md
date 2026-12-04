# What changed compared with the first version

**Fixed**
- Candidate model had no id, so ids lived in side files. Now `Candidate` has an `id`.
- The LLM schema included fields it should not fill. Now the LLM returns `ExtractedProfile` only.
- Skill matching gave false matches (`API` matched `REST API`). Now it compares whole normalized skills with a small alias list.
- Prompts printed Python dicts. Now they use JSON.
- Prompts had no limits on CV and answer size. Now CV text and answers are limited.
- Sample data had a broken job (sentences of a job post saved as skills). Replaced with 2 clean jobs.
- Two test files were scripts with `main()` that pytest ignored. Replaced with real tests.
- Unused import, missing `pytest` in requirements, unpinned dependencies.

**Simplified**
- One `models.py`, one `repository.py`. The 2,400-line `streamlit_app.py` is split into one small file per page.
- JSON files, score cache and the fingerprint logic removed. Scores are cheap, so they are calculated on demand.
- SMTP email sending removed (links are shared by hand).

**Added**
- SQLite database, Dockerfile, docker-compose, GitHub Actions CI.
- Optional HR password, answer length limit, API endpoints for jobs and ranking.
- TF-IDF keyword search whose results go into the question prompt.
- 45 tests, including Streamlit page tests and a fake Gemini.

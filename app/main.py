"""A small REST API. The HR interface itself is the Streamlit app."""
import hmac

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile

from app import repository
from app.cv_reader import read_cv
from app.config import MAX_CV_BYTES, api_key
from app.scoring import rank_candidates

app = FastAPI(
    title="AI Recruitment Assistant API",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


def require_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")):
    configured_key = api_key()
    if not configured_key:
        raise HTTPException(status_code=503, detail="API authentication is not configured.")
    if not x_api_key or not hmac.compare_digest(x_api_key, configured_key):
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")


@app.get("/", dependencies=[Depends(require_api_key)])
def root():
    return {"message": "AI Recruitment Assistant API is running"}


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/upload-cv", dependencies=[Depends(require_api_key)])
async def upload_cv(file: UploadFile = File(...)):
    """Extract the text of a PDF or TXT CV."""
    content = await file.read(MAX_CV_BYTES + 1)
    if len(content) > MAX_CV_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 10 MB.")
    try:
        text = read_cv(file.filename or "", content)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {
        "filename": file.filename,
        "file_size": len(content),
        "character_count": len(text),
        "extracted_text": text,
    }


@app.get("/jobs", dependencies=[Depends(require_api_key)])
def list_jobs():
    return repository.list_jobs()


@app.get("/jobs/{job_id}/ranking", dependencies=[Depends(require_api_key)])
def job_ranking(job_id: str):
    """Rank all candidates for a job (no AI used, scores come from the rules)."""
    job = repository.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    ranked = rank_candidates(repository.list_candidates(), job)
    return [
        {
            "rank": position,
            "candidate_id": candidate.id,
            "full_name": candidate.full_name,
            "score": result.model_dump(),
        }
        for position, (candidate, result) in enumerate(ranked, start=1)
    ]

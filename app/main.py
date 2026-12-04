"""A small REST API. The HR interface itself is the Streamlit app."""
from fastapi import FastAPI, File, HTTPException, UploadFile

from app import repository
from app.cv_reader import read_cv
from app.scoring import rank_candidates

app = FastAPI(title="AI Recruitment Assistant API")


@app.get("/")
def root():
    return {"message": "AI Recruitment Assistant API is running"}


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/upload-cv")
async def upload_cv(file: UploadFile = File(...)):
    """Extract the text of a PDF or TXT CV."""
    content = await file.read()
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


@app.get("/jobs")
def list_jobs():
    return repository.list_jobs()


@app.get("/jobs/{job_id}/ranking")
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

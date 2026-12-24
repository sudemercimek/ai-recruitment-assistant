"""Candidate matching. This part does NOT use an LLM, so every score can be
explained: required skills 60, experience 25, preferred skills 15."""
import re
import unicodedata

from pydantic import BaseModel

from app.config import (
    EXPERIENCE_TARGET_YEARS,
    EXPERIENCE_WEIGHT,
    PREFERRED_WEIGHT,
    REQUIRED_WEIGHT,
)
from app.models import Candidate, Job

# Different ways to write the same skill. Both sides are normalized first.
ALIASES = {
    "ml": "machine learning",
    "sklearn": "scikit learn",
    "genai": "generative ai",
    "gen ai": "generative ai",
    "large language model": "llm",
    "restful api": "rest api",
    "rest": "rest api",
    "postgres": "postgresql",
    "js": "javascript",
}


class MatchResult(BaseModel):
    total: float
    required_points: float
    experience_points: float
    preferred_points: float
    matched_required: list[str]
    missing_required: list[str]
    matched_preferred: list[str]
    missing_preferred: list[str]


def _singular(word: str) -> str:
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def normalize(text: str) -> str:
    """Lowercase, remove punctuation and plural 's'. Handles Turkish dotted I."""
    text = unicodedata.normalize("NFKC", text).casefold()
    text = text.replace("\u0307", "").replace("ı", "i")
    text = re.sub(r"[^\w+#]+", " ", text)
    text = " ".join(_singular(word) for word in text.split())
    return ALIASES.get(text, text)


def skill_keys(skill: str) -> set[str]:
    """'Git/GitHub' -> {'git github', 'git', 'github'}; 'A or B' works too."""
    parts = re.split(r"\s*[/|,]\s*|\s+or\s+", skill)
    return {normalize(skill)} | {normalize(part) for part in parts if part.strip()}


def _split(skills: list[str], candidate_keys: set[str]):
    matched = [s for s in skills if skill_keys(s) & candidate_keys]
    missing = [s for s in skills if s not in matched]
    return matched, missing


def score_candidate(candidate: Candidate, job: Job) -> MatchResult:
    candidate_keys = set()
    for skill in candidate.skills:
        candidate_keys.update(skill_keys(skill))

    matched_req, missing_req = _split(job.required_skills, candidate_keys)
    matched_pref, missing_pref = _split(job.preferred_skills, candidate_keys)

    required = REQUIRED_WEIGHT * len(matched_req) / len(job.required_skills)
    preferred = (
        PREFERRED_WEIGHT * len(matched_pref) / len(job.preferred_skills)
        if job.preferred_skills
        else 0.0
    )
    target = max(EXPERIENCE_TARGET_YEARS, job.min_experience_years)
    experience = EXPERIENCE_WEIGHT * min(candidate.experience_years / target, 1.0)

    return MatchResult(
        total=round(required + experience + preferred, 1),
        required_points=round(required, 1),
        experience_points=round(experience, 1),
        preferred_points=round(preferred, 1),
        matched_required=matched_req,
        missing_required=missing_req,
        matched_preferred=matched_pref,
        missing_preferred=missing_pref,
    )


def rank_candidates(candidates: list[Candidate], job: Job) -> list[tuple[Candidate, MatchResult]]:
    """Best first. Ties are sorted by name so the order is always the same."""
    ranked = [(c, score_candidate(c, job)) for c in candidates]
    return sorted(ranked, key=lambda item: (-item[1].total, item[0].full_name))

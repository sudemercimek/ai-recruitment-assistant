
import re

from app.models.candidate import CandidateProfile
from app.models.job import JobDescription
from app.services.text_normalization import normalize_for_matching


# Scoring weights
REQUIRED_SKILLS_WEIGHT = 60
EXPERIENCE_WEIGHT = 25
PREFERRED_SKILLS_WEIGHT = 15

MAX_EXPERIENCE_YEARS = 2


def match_skills(
    required_skills: list[str],
    candidate_skills: list[str]
) -> list[str]:
    def tokens(value: str) -> tuple[str, ...]:
        normalized = normalize_for_matching(value)
        parts = re.findall(r"[^\W_]+", normalized, flags=re.UNICODE)
        return tuple(
            part[:-3] + "y"
            if part.endswith("ies") and len(part) > 4
            else part[:-1]
            if part.endswith("s") and not part.endswith("ss") and len(part) > 3
            else part
            for part in parts
        )

    def phrase_matches(phrase: tuple[str, ...], criterion: tuple[str, ...]) -> bool:
        if not phrase:
            return False
        phrase_length = len(phrase)
        return any(
            criterion[index:index + phrase_length] == phrase
            for index in range(len(criterion) - phrase_length + 1)
        )

    candidate_skill_tokens = [tokens(skill) for skill in candidate_skills]
    return [
        criterion
        for criterion in required_skills
        if any(
            phrase_matches(skill_tokens, tokens(criterion))
            or phrase_matches(tokens(criterion), skill_tokens)
            for skill_tokens in candidate_skill_tokens
        )
    ]


def calculate_skill_score(
    matched_skills: list[str],
    total_skills: int,
    weight: int
) -> float:
    if total_skills == 0:
        return 0.0

    return (len(matched_skills) / total_skills) * weight


def calculate_experience_score(
    experience_years: float
) -> float:
    experience_years = max(experience_years, 0.0)

    if experience_years >= MAX_EXPERIENCE_YEARS:
        return float(EXPERIENCE_WEIGHT)

    return (
        experience_years / MAX_EXPERIENCE_YEARS
    ) * EXPERIENCE_WEIGHT


def score_candidate(
    candidate: CandidateProfile,
    job: JobDescription
) -> dict:

    # Required skills
    matched_required = match_skills(
        job.required_skills,
        candidate.skills
    )

    required_score = calculate_skill_score(
        matched_required,
        len(job.required_skills),
        REQUIRED_SKILLS_WEIGHT
    )

    # Preferred skills
    matched_preferred = match_skills(
        job.preferred_skills,
        candidate.skills
    )

    preferred_score = calculate_skill_score(
        matched_preferred,
        len(job.preferred_skills),
        PREFERRED_SKILLS_WEIGHT
    )

    # Experience
    experience_score = calculate_experience_score(
        candidate.experience_years
    )

    # Total score
    total_score = (
        required_score
        + experience_score
        + preferred_score
    )

    return {
        "full_name": candidate.full_name,
        "total_score": round(total_score, 2),

        "score_breakdown": {
            "required_skills": round(required_score, 2),
            "experience": round(experience_score, 2),
            "preferred_skills": round(preferred_score, 2)
        },

        "evidence": {
            "matched_required_skills": matched_required,
            "not_listed_required_skills": [
                skill for skill in job.required_skills
                if normalize_for_matching(skill)
                not in {
                    normalize_for_matching(item)
                    for item in matched_required
                }
            ],
            "matched_preferred_skills": matched_preferred,
            "not_listed_preferred_skills": [
                skill for skill in job.preferred_skills
                if normalize_for_matching(skill)
                not in {
                    normalize_for_matching(item)
                    for item in matched_preferred
                }
            ],
            "reported_experience_years": candidate.experience_years
        }
    }

def rank_candidates(
    candidates: list[CandidateProfile],
    job: JobDescription
) -> list[dict]:

    scored_candidates = [
        score_candidate(candidate, job)
        for candidate in candidates
    ]

    ranked_candidates = sorted(
        scored_candidates,
        key=lambda candidate: candidate["total_score"],
        reverse=True
    )

    return ranked_candidates
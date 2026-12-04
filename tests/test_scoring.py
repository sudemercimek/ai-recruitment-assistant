from app.config import EXPERIENCE_WEIGHT, PREFERRED_WEIGHT, REQUIRED_WEIGHT
from app.models import Candidate, Job
from app.scoring import normalize, rank_candidates, score_candidate


def test_weights_add_up_to_100():
    assert REQUIRED_WEIGHT + EXPERIENCE_WEIGHT + PREFERRED_WEIGHT == 100


def test_perfect_candidate_gets_100(job, strong_candidate):
    result = score_candidate(strong_candidate, job)
    assert result.total == 100
    assert result.missing_required == []


def test_plural_alias_and_alternatives_match(job, strong_candidate):
    result = score_candidate(strong_candidate, job)
    assert "REST API" in result.matched_required  # "REST APIs"
    assert "LLM / Generative AI" in result.matched_required  # "LLMs"
    assert "Git/GitHub" in result.matched_preferred  # "Git"


def test_short_word_api_does_not_match_rest_api(job, weak_candidate):
    result = score_candidate(weak_candidate, job)
    assert "REST API" in result.missing_required
    assert result.total == 0


def test_experience_is_capped():
    job = Job(title="Any", required_skills=["Python"])
    junior = Candidate(full_name="A", skills=["Python"], experience_years=2)
    senior = Candidate(full_name="B", skills=["Python"], experience_years=10)
    assert score_candidate(junior, job).total == score_candidate(senior, job).total


def test_job_without_preferred_skills_gives_zero_preferred():
    job = Job(title="Any", required_skills=["Python"])
    candidate = Candidate(full_name="A", skills=["Python"], experience_years=0)
    assert score_candidate(candidate, job).preferred_points == 0


def test_candidate_without_skills_does_not_crash(job):
    assert score_candidate(Candidate(full_name="Empty"), job).total == 0


def test_ranking_is_sorted_and_stable(job, strong_candidate, weak_candidate):
    ranked = rank_candidates([weak_candidate, strong_candidate], job)
    assert [c.full_name for c, _ in ranked] == ["Ada Strong", "Bob Weak"]


def test_normalize_handles_turkish_i():
    assert normalize("İstatistik") == normalize("istatistik")
    assert normalize("Scikit-learn") == normalize("sklearn")

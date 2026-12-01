from pathlib import Path

from app.services.candidate_loader import load_candidates
from app.services.candidate_scoring import rank_candidates
from data.sample_job import junior_ai_engineer_job


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CANDIDATES_FILE = PROJECT_ROOT / "data" / "candidates.json"


def test_loads_twenty_synthetic_candidates():
    candidates = load_candidates(str(CANDIDATES_FILE))

    assert len(candidates) == 20


def test_ranks_all_candidates_with_scores_and_evidence():
    candidates = load_candidates(str(CANDIDATES_FILE))

    ranked_candidates = rank_candidates(candidates, junior_ai_engineer_job)

    assert len(ranked_candidates) == 20
    assert all("total_score" in candidate for candidate in ranked_candidates)
    assert all("score_breakdown" in candidate for candidate in ranked_candidates)
    assert all("evidence" in candidate for candidate in ranked_candidates)
    assert [
        candidate["total_score"] for candidate in ranked_candidates
    ] == sorted(
        (candidate["total_score"] for candidate in ranked_candidates),
        reverse=True,
    )


def test_shortlist_contains_top_five_ranked_candidates():
    candidates = load_candidates(str(CANDIDATES_FILE))
    ranked_candidates = rank_candidates(candidates, junior_ai_engineer_job)

    shortlist = ranked_candidates[:5]

    assert len(shortlist) == 5
    assert all(
        candidate["total_score"] >= ranked_candidates[5]["total_score"]
        for candidate in shortlist
    )

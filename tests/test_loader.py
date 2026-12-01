from pathlib import Path

from app.models.candidate import CandidateProfile
from app.services.candidate_loader import load_candidates


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CANDIDATES_FILE = PROJECT_ROOT / "data" / "candidates.json"


def test_loads_candidate_profiles_from_json():
    candidates = load_candidates(str(CANDIDATES_FILE))

    assert len(candidates) == 20
    assert all(isinstance(candidate, CandidateProfile) for candidate in candidates)

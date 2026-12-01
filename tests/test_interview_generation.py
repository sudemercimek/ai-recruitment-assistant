
from app.services.candidate_loader import load_candidates
from app.services.candidate_scoring import rank_candidates
from app.services.interview_service import generate_interview_questions
from data.sample_job import junior_ai_engineer_job


def main():
    candidates = load_candidates("data/candidates.json")

    ranked_candidates = rank_candidates(
        candidates,
        junior_ai_engineer_job
    )

    shortlist = ranked_candidates[:5]

    for rank, ranked_candidate in enumerate(shortlist, start=1):
        candidate = next(
            item for item in candidates
            if item.full_name == ranked_candidate["full_name"]
        )

        print(f"\n{'=' * 60}")
        print(f"Candidate {rank}: {candidate.full_name}")
        print(f"CV Score: {ranked_candidate['total_score']}")
        print("=" * 60)

        question_set = generate_interview_questions(
            candidate,
            junior_ai_engineer_job
        )

        for index, question in enumerate(question_set.questions, start=1):
            print(f"\n{index}. {question.question}")
            print(f"Skill: {question.related_skill}")
            print(f"Reason: {question.reason}")

        print(f"\nTotal questions: {len(question_set.questions)}")


if __name__ == "__main__":
    main()

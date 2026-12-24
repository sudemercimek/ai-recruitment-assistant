from app import repository
from app.models import Interview, InterviewQuestion


def make_interview(job, candidate):
    questions = [InterviewQuestion(question=f"Q{i}", related_skill="Python", reason="r") for i in range(10)]
    return Interview(job_id=job.id, candidate_id=candidate.id, questions=questions)


def test_save_and_load_candidate(strong_candidate):
    repository.save_candidate(strong_candidate)
    loaded = repository.get_candidate(strong_candidate.id)
    assert loaded.full_name == "Ada Strong"
    assert len(repository.list_candidates()) == 1


def test_active_jobs_filter(job):
    repository.save_job(job)
    job.active = False
    repository.save_job(job)
    assert repository.list_jobs(active_only=True) == []
    assert len(repository.list_jobs()) == 1


def test_deleting_candidate_deletes_interviews(job, strong_candidate):
    repository.save_job(job)
    repository.save_candidate(strong_candidate)
    repository.save_interview(make_interview(job, strong_candidate))
    repository.delete_candidate(strong_candidate.id)
    assert repository.list_interviews() == []


def test_one_interview_per_job_and_candidate(job, strong_candidate):
    repository.save_job(job)
    repository.save_candidate(strong_candidate)
    first = repository.save_interview(make_interview(job, strong_candidate))
    second = repository.save_interview(make_interview(job, strong_candidate))
    assert len(repository.list_interviews()) == 1
    assert second.id == first.id


def test_sample_data_loads_once_without_duplicates():
    repository.load_sample_data()
    repository.load_sample_data()
    assert len(repository.list_candidates()) == 20
    assert len(repository.list_jobs()) == 2

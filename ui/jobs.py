import streamlit as st
from pydantic import ValidationError

from app import repository
from app.models import Job, new_id
from ui.helpers import split_lines


def job_form(key: str, job: Job | None = None) -> Job | None:
    """Show the job form. Returns a Job after a valid submit, otherwise None."""
    with st.form(key):
        title = st.text_input("Title", value=job.title if job else "")
        description = st.text_area("Description", value=job.description if job else "")
        required = st.text_area(
            "Required skills (one per line or comma separated)",
            value="\n".join(job.required_skills) if job else "",
        )
        preferred = st.text_area(
            "Preferred skills",
            value="\n".join(job.preferred_skills) if job else "",
        )
        years = st.number_input(
            "Minimum experience (years)",
            min_value=0.0, step=0.5,
            value=job.min_experience_years if job else 0.0,
        )
        submitted = st.form_submit_button("Save job", type="primary")

    if not submitted:
        return None
    try:
        return Job(
            id=job.id if job else new_id(),
            active=job.active if job else True,
            title=title.strip(),
            description=description.strip(),
            required_skills=split_lines(required),
            preferred_skills=split_lines(preferred),
            min_experience_years=years,
        )
    except ValidationError:
        st.error("Title and at least one required skill are needed.")
        return None


def render() -> None:
    st.title("Jobs")
    list_tab, add_tab = st.tabs(["Job list", "Add job"])

    with list_tab:
        jobs = repository.list_jobs()
        if not jobs:
            st.info("No jobs yet. Add one in the next tab.")
        for job in jobs:
            status = "Active" if job.active else "Inactive"
            with st.expander(f"{job.title}  ·  {status}"):
                st.write(job.description or "No description.")
                st.markdown("**Required:** " + ", ".join(job.required_skills))
                st.markdown("**Preferred:** " + (", ".join(job.preferred_skills) or "-"))
                st.markdown(f"**Minimum experience:** {job.min_experience_years} years")

                left, right = st.columns(2)
                if left.button("Deactivate" if job.active else "Activate", key=f"toggle_{job.id}"):
                    job.active = not job.active
                    repository.save_job(job)
                    st.rerun()
                with right.popover("Delete job"):
                    st.write("This also deletes the interviews of this job.")
                    if st.button("Yes, delete", key=f"delete_{job.id}"):
                        repository.delete_job(job.id)
                        st.rerun()

                st.divider()
                st.markdown("**Edit job**")
                updated = job_form(f"edit_{job.id}", job)
                if updated:
                    repository.save_job(updated)
                    st.rerun()

    with add_tab:
        new_job = job_form("add_job")
        if new_job:
            repository.save_job(new_job)
            st.success(f"Saved: {new_job.title}")

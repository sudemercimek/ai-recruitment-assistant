"""All data models in one place (Pydantic v2)."""
from datetime import date, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, model_validator

from app.config import QUESTION_COUNT


def new_id() -> str:
    return uuid4().hex


class ExtractedProfile(BaseModel):
    """The structure we ask the LLM to return from a CV."""

    full_name: str = Field(min_length=1)
    email: str | None = None
    skills: list[str] = Field(default_factory=list)
    experience_years: float = Field(default=0.0, ge=0, le=50)
    education: str | None = None
    projects: list[str] = Field(default_factory=list)
    summary: str = ""


class Candidate(ExtractedProfile):
    """A saved candidate. The extra fields are never sent to the LLM schema."""

    id: str = Field(default_factory=new_id)
    source: Literal["synthetic", "uploaded"] = "uploaded"
    cv_text: str = ""


class Job(BaseModel):
    id: str = Field(default_factory=new_id)
    title: str = Field(min_length=1)
    description: str = ""
    required_skills: list[str] = Field(min_length=1)
    preferred_skills: list[str] = Field(default_factory=list)
    min_experience_years: float = Field(default=0.0, ge=0)
    active: bool = True


class InterviewQuestion(BaseModel):
    question: str = Field(min_length=1)
    related_skill: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class QuestionSet(BaseModel):
    """What the LLM returns when we ask for interview questions."""

    questions: list[InterviewQuestion] = Field(
        min_length=QUESTION_COUNT, max_length=QUESTION_COUNT
    )


class QuestionScore(BaseModel):
    question_number: int = Field(ge=1, le=QUESTION_COUNT)
    score: int = Field(ge=0, le=4)
    explanation: str = Field(min_length=1)
    evidence: str = Field(default="", description="Short quote from the answer")


class Evaluation(BaseModel):
    """What the LLM returns when we ask it to grade the answers."""

    question_scores: list[QuestionScore] = Field(
        min_length=QUESTION_COUNT, max_length=QUESTION_COUNT
    )
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    overall_comment: str = ""

    @model_validator(mode="after")
    def each_question_scored_once(self):
        numbers = sorted(item.question_number for item in self.question_scores)
        if numbers != list(range(1, QUESTION_COUNT + 1)):
            raise ValueError("Every question must be scored exactly once.")
        return self

    @property
    def percent(self) -> float:
        total = sum(item.score for item in self.question_scores)
        return round(total / (QUESTION_COUNT * 4) * 100, 1)


class Interview(BaseModel):
    id: str = Field(default_factory=new_id)
    job_id: str
    candidate_id: str
    questions: list[InterviewQuestion]
    status: Literal["questions_generated", "invited", "submitted", "evaluated"] = (
        "questions_generated"
    )
    token_hash: str | None = None  # we never store the real token
    deadline: date | None = None
    expires_at: datetime | None = None
    invitation_revoked_at: datetime | None = None
    draft_answers: list[str] = Field(default_factory=list)
    answers: list[str] = Field(default_factory=list)
    submitted_at: datetime | None = None
    match_score: float = 0.0
    evaluation: Evaluation | None = None
    # Entered by HR, kept separate from the AI evaluation.
    hr_score: int | None = Field(default=None, ge=0, le=100)
    hr_notes: str = ""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.core.config import (
    MAX_REQUIREMENTS,
    MAX_RESUME_IMPROVEMENTS,
    MAX_RESUME_TEXT_LENGTH
)
from app.schemas.matching import MatchResult, Requirement
from app.schemas.resume import StructuredResume


# ---------- Schemas Gemini must follow ----------

class ExtractedRequirements(BaseModel):
    requirements: list[Requirement] = Field(
        min_length=1,
        max_length=MAX_REQUIREMENTS
    )


class ImprovementDraft(BaseModel):
    original: str = Field(
        description="An existing resume line, copied exactly"
    )
    suggested: str = Field(
        description="The reworded line, tailored to the job"
    )
    reason: str = Field(
        description="Why this change helps for this job"
    )


class FeedbackDraft(BaseModel):
    summary: str
    strengths: list[str]
    gaps: list[str]
    recommendations: list[str]
    resume_improvements: list[ImprovementDraft] = Field(
        max_length=MAX_RESUME_IMPROVEMENTS
    )


# ---------- Validated output returned by the application ----------

class ResumeImprovement(ImprovementDraft):
    # Numbers in `suggested` that are not in `original`.
    # They are AI estimates and must be shown with a warning.
    estimated_numbers: list[str] = Field(default_factory=list)


class Feedback(BaseModel):
    summary: str
    strengths: list[str]
    gaps: list[str]
    recommendations: list[str]
    resume_improvements: list[ResumeImprovement]


class AnalysisResult(BaseModel):
    match: MatchResult
    feedback: Feedback
    # The resume with every improvement in `feedback` already applied.
    # It is shown as a preview and sent back by the client to
    # /generate-resume on approval: the server keeps nothing.
    tailored_resume: StructuredResume


# ---------- Tailored resume generation ----------

class TailorRequest(BaseModel):
    resume: StructuredResume
    file_format: Literal["pdf", "docx"]

    @model_validator(mode="after")
    def limit_size(self):
        if len(self.resume.model_dump_json()) > MAX_RESUME_TEXT_LENGTH:
            raise ValueError("The resume is too long")
        return self

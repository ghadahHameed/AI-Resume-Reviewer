import pytest
from pydantic import ValidationError

from app.schemas.inputs import (
    ResumeInput,
    JobInput,
    AnalysisInput
)


def test_valid_analysis_input():
    resume = ResumeInput(
        file_type="pdf",
        content=b"sample resume"
    )

    job = JobInput(
        job_type="text",
        content="Hiring an AI Engineer"
    )

    result = AnalysisInput(
        resume=resume,
        job=job
    )

    assert result.resume.file_type == "pdf"
    assert result.job.job_type == "text"


def test_invalid_resume_type():
    with pytest.raises(ValidationError):
        ResumeInput(
            file_type="png",
            content=b"sample resume"
        )


def test_invalid_job_type():
    with pytest.raises(ValidationError):
        JobInput(
            job_type="video",
            content=b"sample video"
        )
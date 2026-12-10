import pytest

from app.core.validators import (
    validate_file_type,
    validate_file_size,
    validate_not_empty,
    validate_url,
    validate_job,
    validate_analysis_input
)

from app.core.exceptions import (
    UnsupportedFileTypeError,
    FileSizeError,
    EmptyInputError,
    InvalidURLError,
    InvalidContentError
)

from app.schemas.inputs import (
    ResumeInput,
    JobInput,
    AnalysisInput
)


def test_valid_file_type():
    validate_file_type("pdf", {"pdf", "docx"})


def test_invalid_file_type():
    with pytest.raises(UnsupportedFileTypeError):
        validate_file_type("png", {"pdf", "docx"})


def test_invalid_file_size():
    with pytest.raises(FileSizeError):
        validate_file_size(11, 10)


def test_empty_content():
    with pytest.raises(EmptyInputError):
        validate_not_empty("   ")


def test_valid_url():
    validate_url("https://example.com/jobs/123")


def test_invalid_url():
    with pytest.raises(InvalidURLError):
        validate_url("invalid-url")


def test_invalid_job_content():
    job = JobInput(
        job_type="pdf",
        content="This is not binary data"
    )

    with pytest.raises(InvalidContentError):
        validate_job(job)


def test_valid_analysis_input():
    data = AnalysisInput(
        resume=ResumeInput(
            file_type="pdf",
            content=b"Sample resume"
        ),
        job=JobInput(
            job_type="text",
            content="Hiring an AI Engineer"
        )
    )

    validate_analysis_input(data)
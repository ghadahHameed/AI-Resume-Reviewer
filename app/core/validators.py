from urllib.parse import urlparse

from app.core.config import (
    MAX_RESUME_SIZE,
    MAX_JOB_FILE_SIZE,
    ALLOWED_RESUME_EXTENSIONS
)

from app.core.exceptions import (
    UnsupportedFileTypeError,
    FileSizeError,
    EmptyInputError,
    InvalidContentError,
    InvalidURLError
)

from app.schemas.inputs import (
    AnalysisInput,
    ResumeInput,
    JobInput,
    JobType
)

def validate_file_type(
    file_type: str,
    allowed_types: set[str]
) -> None:

    if file_type.lower() not in allowed_types:
        raise UnsupportedFileTypeError(
            f"Unsupported file type: {file_type}"
        )


def validate_file_size(
    file_size: int,
    max_size: int
) -> None:

    if file_size > max_size:
        raise FileSizeError(
            "File exceeds the maximum allowed size"
        )


def validate_not_empty(
    content: bytes | str
) -> None:

    if not content.strip():
        raise EmptyInputError(
            "Input cannot be empty"
        )

def validate_resume(resume: ResumeInput) -> None:

    validate_file_type(
        resume.file_type.value,
        ALLOWED_RESUME_EXTENSIONS
    )

    validate_not_empty(resume.content)

    validate_file_size(
        len(resume.content),
        MAX_RESUME_SIZE
    )

def validate_url(url: str) -> None:

    try:
        parsed = urlparse(url)

        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
        ):
            raise InvalidURLError("Invalid URL")

    except ValueError as e:
        raise InvalidURLError("Invalid URL") from e

def validate_job(job: JobInput) -> None:

    validate_not_empty(job.content)

    if job.job_type in {
        JobType.PDF,
        JobType.DOCX,
        JobType.IMAGE
    }:

        if not isinstance(job.content, bytes):
            raise InvalidContentError(
                "Expected file content"
            )

        validate_file_size(
            len(job.content),
            MAX_JOB_FILE_SIZE
        )

    elif job.job_type in {
        JobType.TEXT,
        JobType.URL
    }:

        if not isinstance(job.content, str):
            raise InvalidContentError(
                "Expected text content"
            )

        if job.job_type == JobType.URL:
            validate_url(job.content)

def validate_analysis_input(data: AnalysisInput) -> None:
    validate_resume(data.resume)
    validate_job(data.job)
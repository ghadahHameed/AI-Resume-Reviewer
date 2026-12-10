from pathlib import Path

from fastapi import APIRouter, UploadFile, File, Form, Response
from starlette.concurrency import run_in_threadpool

from app.schemas.inputs import JobType, ResumeInput, JobInput, AnalysisInput
from app.schemas.outputs import AnalysisResult, TailorRequest
from app.services.resume_tailor import build_tailored_resume
from app.core.validators import validate_file_type, validate_analysis_input
from app.core.exceptions import FileSizeError, InvalidContentError
from app.orchestrator import run_analysis

from app.core.config import (
    MAX_RESUME_SIZE,
    MAX_JOB_FILE_SIZE,
    ALLOWED_RESUME_EXTENSIONS,
    ALLOWED_JOB_EXTENSIONS,
    EXTENSION_TO_JOB_TYPE
)


router = APIRouter()


def get_file_extension(filename: str) -> str:
    return Path(filename).suffix.lower().lstrip(".")


async def read_uploaded_file(
    file: UploadFile,
    max_size: int
) -> bytes:

    content = await file.read(max_size + 1)

    if len(content) > max_size:
        raise FileSizeError(
            "File exceeds the maximum allowed size"
        )

    return content


async def build_resume_input(
    resume_file: UploadFile
) -> ResumeInput:

    file_type = get_file_extension(
        resume_file.filename or ""
    )

    validate_file_type(
        file_type,
        ALLOWED_RESUME_EXTENSIONS
    )

    content = await read_uploaded_file(
        resume_file,
        MAX_RESUME_SIZE
    )

    return ResumeInput(
        file_type=file_type,
        content=content
    )


async def build_job_input(
    job_file: UploadFile | None,
    job_text: str | None,
    job_url: str | None
) -> JobInput:

    provided_sources = sum([
        job_file is not None,
        job_text is not None,
        job_url is not None
    ])

    if provided_sources != 1:
        raise InvalidContentError(
            "Provide exactly one job description source"
        )

    if job_file is not None:

        file_type = get_file_extension(
            job_file.filename or ""
        )

        validate_file_type(
            file_type,
            ALLOWED_JOB_EXTENSIONS
        )

        job_type = JobType(
            EXTENSION_TO_JOB_TYPE[file_type]
        )

        content = await read_uploaded_file(
            job_file,
            MAX_JOB_FILE_SIZE
        )

    elif job_text is not None:

        job_type = JobType.TEXT
        content = job_text

    else:

        job_type = JobType.URL
        content = job_url

    return JobInput(
        job_type=job_type,
        content=content
    )


# Application exceptions raised here are converted to HTTP responses
# by the handlers in app/api/errors.py.
@router.post("/analyze", response_model=AnalysisResult)
async def analyze(
    resume_file: UploadFile = File(...),
    job_file: UploadFile | None = File(None),
    job_text: str | None = Form(None),
    job_url: str | None = Form(None)
) -> AnalysisResult:

    resume = await build_resume_input(resume_file)

    job = await build_job_input(
        job_file,
        job_text,
        job_url
    )

    data = AnalysisInput(
        resume=resume,
        job=job
    )

    validate_analysis_input(data)

    # run_analysis is blocking (Gemini calls + embeddings), so it runs
    # in a worker thread to keep the server responsive.
    # Nothing is stored: the input only lives in memory for this request.
    return await run_in_threadpool(run_analysis, data)


@router.post(
    "/generate-resume",
    response_class=Response,
    responses={200: {"content": {
        "application/pdf": {},
        "application/vnd.openxmlformats-officedocument"
        ".wordprocessingml.document": {}
    }}}
)
async def generate_resume(request: TailorRequest) -> Response:

    # Called only after the user approves the suggested changes.
    # The file is built in memory and returned directly; nothing is stored.
    content, media_type, filename = await run_in_threadpool(
        build_tailored_resume,
        request
    )

    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )

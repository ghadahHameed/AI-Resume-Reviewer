from enum import Enum
from typing import Callable

from app.core.exceptions import (
    InvalidContentError,
    NoExtractableTextError,
    UnsupportedInputTypeError
)
from app.schemas.inputs import AnalysisInput
from app.schemas.processing import ProcessedData
from app.services.docx_parser import read_docx
from app.services.image_parser import read_image
from app.services.pdf_parser import read_pdf
from app.services.text_processor import clean_text, read_text
from app.services.url_parser import read_url


# Function registry: input type -> (parser, expected content type).
PARSERS: dict[str, tuple[Callable, type]] = {
    "pdf": (read_pdf, bytes),
    "docx": (read_docx, bytes),
    "image": (read_image, bytes),
    "url": (read_url, str),
    "text": (read_text, str),
}


def _normalize_input_type(input_type: str | Enum) -> str:
    # ResumeType/JobType are str Enums; use their value ("pdf"), not their name.
    if isinstance(input_type, Enum):
        input_type = input_type.value

    return str(input_type).lower()


def extract_text(
    input_type: str | Enum,
    content: bytes | str,
    source: str = "Input"
) -> str:

    key = _normalize_input_type(input_type)

    if key not in PARSERS:
        raise UnsupportedInputTypeError(
            f"{key.upper()} input is not supported yet. "
            "Please paste the job description as text instead."
        )

    parser, expected_type = PARSERS[key]

    if not isinstance(content, expected_type):
        raise InvalidContentError(
            f"{source} content has the wrong type for {key} input"
        )

    text = clean_text(parser(content))

    if not text:
        raise NoExtractableTextError(
            f"{source} contains no readable text"
        )

    return text


def process_inputs(data: AnalysisInput) -> ProcessedData:

    resume_text = extract_text(
        data.resume.file_type,
        data.resume.content,
        source="Resume"
    )

    job_text = extract_text(
        data.job.job_type,
        data.job.content,
        source="Job description"
    )

    return ProcessedData(
        resume_text=resume_text,
        job_text=job_text
    )

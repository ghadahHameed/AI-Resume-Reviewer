import io

import docx
import pymupdf
import pytest

from app.core.exceptions import (
    DocumentParsingError,
    InvalidContentError,
    InvalidURLError,
    NoExtractableTextError,
    UnsupportedInputTypeError
)
from app.schemas.inputs import (
    AnalysisInput,
    JobInput,
    JobType,
    ResumeInput,
    ResumeType
)
from app.schemas.processing import ProcessedData
from app.services.dispatcher import extract_text, process_inputs


def make_pdf(text: str) -> bytes:

    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((50, 50), text)
        return document.tobytes()


def test_extract_text_from_pdf():
    content = make_pdf("Skills: Python, SQL")

    result = extract_text("pdf", content)

    assert "Python" in result
    assert "SQL" in result


def test_extract_text_from_plain_text_is_cleaned():
    result = extract_text("text", "  Hiring   an\tAI Engineer  ")

    assert result == "Hiring an AI Engineer"


def test_extract_text_accepts_enum_types():
    content = make_pdf("Python developer")

    assert "Python" in extract_text(ResumeType.PDF, content)
    assert extract_text(JobType.TEXT, "Data Analyst") == "Data Analyst"


def test_extract_text_from_docx():
    document = docx.Document()
    document.add_paragraph("Skills:   Python")
    buffer = io.BytesIO()
    document.save(buffer)

    assert extract_text("docx", buffer.getvalue()) == "Skills: Python"


def test_extract_text_unsupported_type():
    with pytest.raises(UnsupportedInputTypeError):
        extract_text("video", b"some content")


def test_extract_text_url_blocks_internal_address():
    # Fails on the SSRF check, before any network request
    with pytest.raises(InvalidURLError):
        extract_text("url", "http://127.0.0.1/admin")


def test_extract_text_image_checks_file_type_first():
    # Fails on the magic-bytes check, before any Gemini call
    with pytest.raises(DocumentParsingError):
        extract_text("image", b"not really an image")


def test_extract_text_wrong_content_type():
    with pytest.raises(InvalidContentError):
        extract_text("pdf", "this is a string, not bytes")

    with pytest.raises(InvalidContentError):
        extract_text("text", b"these are bytes, not a string")


def test_extract_text_empty_after_cleaning():
    # Only invisible and control characters: not empty before cleaning.
    with pytest.raises(NoExtractableTextError):
        extract_text("text", "​﻿\x00")


def test_process_inputs_returns_processed_data():
    data = AnalysisInput(
        resume=ResumeInput(
            file_type="pdf",
            content=make_pdf("Skills: Python, Machine Learning")
        ),
        job=JobInput(
            job_type="text",
            content="Hiring a   Machine Learning Engineer"
        )
    )

    result = process_inputs(data)

    assert isinstance(result, ProcessedData)
    assert "Machine Learning" in result.resume_text
    assert result.job_text == "Hiring a Machine Learning Engineer"


def test_process_inputs_propagates_parser_errors():
    data = AnalysisInput(
        resume=ResumeInput(
            file_type="pdf",
            content=make_pdf("Python")
        ),
        job=JobInput(
            job_type="url",
            content="http://192.168.1.1/admin"
        )
    )

    with pytest.raises(InvalidURLError):
        process_inputs(data)

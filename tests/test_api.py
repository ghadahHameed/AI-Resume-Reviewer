import io

import docx
import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.api import routes
from app.core.config import MAX_RESUME_SIZE
from app.core.exceptions import (
    AIServiceError,
    DocumentParsingError,
    NoExtractableTextError,
    ProcessingError,
    UnsupportedInputTypeError
)
from app.main import app
from app.schemas.matching import MatchResult
from app.schemas.outputs import AnalysisResult, Feedback
from samples import english_resume


client = TestClient(app)


def make_pdf(text: str = "Skills: Python, SQL") -> bytes:

    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((50, 50), text)
        return document.tobytes()


def resume_file(content: bytes | None = None, name: str = "resume.pdf"):
    return {
        "resume_file": (name, content or make_pdf(), "application/pdf")
    }


CANNED_RESULT = AnalysisResult(
    tailored_resume=english_resume(),
    match=MatchResult(score=80, matches=[]),
    feedback=Feedback(
        summary="Good fit.",
        strengths=[],
        gaps=[],
        recommendations=[],
        resume_improvements=[]
    )
)


@pytest.fixture
def fake_analysis(monkeypatch):
    """Replace the real pipeline so API tests need no Gemini or model."""

    received = []

    def fake_run_analysis(data):
        received.append(data)
        return CANNED_RESULT

    monkeypatch.setattr(routes, "run_analysis", fake_run_analysis)

    return received


def raise_in_analysis(monkeypatch, error: Exception):

    def failing_run_analysis(data):
        raise error

    monkeypatch.setattr(routes, "run_analysis", failing_run_analysis)


# ---------- Health ----------

def test_health():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


# ---------- Success ----------

def test_analyze_returns_analysis_result(fake_analysis):
    response = client.post(
        "/analyze",
        files=resume_file(),
        data={"job_text": "Hiring a Python developer"}
    )

    assert response.status_code == 200

    body = response.json()

    assert body["match"]["score"] == 80
    assert body["feedback"]["summary"] == "Good fit."

    data = fake_analysis[0]

    assert data.resume.file_type == "pdf"
    assert data.job.job_type == "text"
    assert data.job.content == "Hiring a Python developer"


# ---------- Input errors (no pipeline involved) ----------

def test_unsupported_resume_type_returns_415(fake_analysis):
    response = client.post(
        "/analyze",
        files=resume_file(b"plain text", name="resume.txt"),
        data={"job_text": "Hiring"}
    )

    assert response.status_code == 415


def test_oversized_resume_returns_413(fake_analysis):
    response = client.post(
        "/analyze",
        files=resume_file(b"0" * (MAX_RESUME_SIZE + 1)),
        data={"job_text": "Hiring"}
    )

    assert response.status_code == 413


def test_multiple_job_sources_returns_400(fake_analysis):
    response = client.post(
        "/analyze",
        files=resume_file(),
        data={"job_text": "Hiring", "job_url": "https://example.com/job"}
    )

    assert response.status_code == 400


def test_no_job_source_returns_400(fake_analysis):
    response = client.post("/analyze", files=resume_file())

    assert response.status_code == 400


def test_invalid_url_returns_400(fake_analysis):
    response = client.post(
        "/analyze",
        files=resume_file(),
        data={"job_url": "not-a-url"}
    )

    assert response.status_code == 400
    assert fake_analysis == []


# ---------- Processing errors mapped by app/api/errors.py ----------

@pytest.mark.parametrize(
    "error, status_code",
    [
        (UnsupportedInputTypeError("not yet"), 501),
        (DocumentParsingError("bad pdf"), 422),
        (NoExtractableTextError("no text"), 422),
        (AIServiceError("gemini down"), 502),
        (ProcessingError("internal secret detail"), 500),
    ]
)
def test_processing_errors_are_mapped(monkeypatch, error, status_code):
    raise_in_analysis(monkeypatch, error)

    response = client.post(
        "/analyze",
        files=resume_file(),
        data={"job_text": "Hiring"}
    )

    assert response.status_code == status_code


def test_unexpected_processing_error_hides_details(monkeypatch):
    raise_in_analysis(monkeypatch, ProcessingError("internal secret detail"))

    response = client.post(
        "/analyze",
        files=resume_file(),
        data={"job_text": "Hiring"}
    )

    assert "secret" not in response.json()["detail"]


# ---------- Real pipeline, failing before any Gemini call ----------

def test_corrupted_pdf_returns_422():
    response = client.post(
        "/analyze",
        files=resume_file(b"%PDF- this is not really a pdf"),
        data={"job_text": "Hiring"}
    )

    assert response.status_code == 422


def test_internal_url_job_returns_400():
    # SSRF protection: the server refuses to fetch its own network
    response = client.post(
        "/analyze",
        files=resume_file(),
        data={"job_url": "http://127.0.0.1:80/admin"}
    )

    assert response.status_code == 400


def test_url_job_is_accepted(fake_analysis):
    response = client.post(
        "/analyze",
        files=resume_file(),
        data={"job_url": "https://jobs.example.com/123"}
    )

    assert response.status_code == 200
    assert fake_analysis[0].job.job_type == "url"


def test_fake_image_job_returns_422():
    # A text file renamed to .png fails the magic-bytes check
    response = client.post(
        "/analyze",
        files={
            **resume_file(),
            "job_file": ("job.png", b"fake image bytes", "image/png")
        }
    )

    assert response.status_code == 422


def test_image_job_is_accepted(fake_analysis):
    response = client.post(
        "/analyze",
        files={
            **resume_file(),
            "job_file": ("job.jpg", b"\xff\xd8\xff\xe0 image", "image/jpeg")
        }
    )

    assert response.status_code == 200
    assert fake_analysis[0].job.job_type == "image"


def test_corrupted_docx_resume_returns_422():
    response = client.post(
        "/analyze",
        files=resume_file(b"not a real docx", name="resume.docx"),
        data={"job_text": "Hiring"}
    )

    assert response.status_code == 422


# ---------- DOCX accepted ----------

def make_docx(text: str) -> bytes:
    document = docx.Document()
    document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_docx_resume_and_docx_job_are_accepted(fake_analysis):
    response = client.post(
        "/analyze",
        files={
            **resume_file(make_docx("Python developer"), name="resume.docx"),
            "job_file": ("job.docx", make_docx("Hiring Python"), "application/octet-stream")
        }
    )

    assert response.status_code == 200
    assert fake_analysis[0].resume.file_type == "docx"
    assert fake_analysis[0].job.job_type == "docx"


# ---------- /generate-resume ----------

def tailor_body(file_format: str = "pdf") -> dict:
    return {"resume": english_resume().model_dump(), "file_format": file_format}


def test_generate_resume_pdf():
    response = client.post("/generate-resume", json=tailor_body("pdf"))

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert "tailored_resume.pdf" in response.headers["content-disposition"]

    text = pymupdf.open(stream=response.content, filetype="pdf")[0].get_text()

    assert "Wrote SQL queries to clean and join customer data" in text


def test_generate_resume_docx():
    response = client.post("/generate-resume", json=tailor_body("docx"))

    assert response.status_code == 200
    assert "wordprocessingml" in response.headers["content-type"]

    document = docx.Document(io.BytesIO(response.content))

    assert document.paragraphs[0].text == "Sara Ahmed"


def long_resume() -> dict:
    body = tailor_body()
    body["resume"]["sections"][0]["text"] = "x" * 100_001
    return body


@pytest.mark.parametrize(
    "body",
    [
        {"file_format": "pdf"},                                  # no resume
        {"resume": {"sections": []}, "file_format": "pdf"},      # no name
        {**tailor_body(), "file_format": "exe"},
        long_resume(),
    ]
)
def test_generate_resume_invalid_request(body):
    assert client.post("/generate-resume", json=body).status_code == 422

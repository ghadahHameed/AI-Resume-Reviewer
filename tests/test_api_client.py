import json

import httpx
import pytest

from frontend.api_client import ApiClient, BackendError


def client_with(handler) -> ApiClient:
    return ApiClient(
        base_url="http://backend.test",
        transport=httpx.MockTransport(handler)
    )


# ---------- analyze ----------

def test_analyze_sends_resume_and_job_text():
    seen = {}

    def handler(request: httpx.Request):
        seen["path"] = request.url.path
        seen["body"] = request.read()
        return httpx.Response(200, json={"match": {"score": 80}})

    result = client_with(handler).analyze(
        "resume.pdf", b"%PDF-data", job_text="Hiring a data analyst"
    )

    assert result == {"match": {"score": 80}}
    assert seen["path"] == "/analyze"
    assert b'name="resume_file"; filename="resume.pdf"' in seen["body"]
    assert b'name="job_text"' in seen["body"]
    assert b"Hiring a data analyst" in seen["body"]
    assert b'name="job_url"' not in seen["body"]


def test_analyze_sends_job_file():
    seen = {}

    def handler(request):
        seen["body"] = request.read()
        return httpx.Response(200, json={})

    client_with(handler).analyze(
        "resume.docx", b"docx", job_file=("job.png", b"\x89PNG")
    )

    assert b'name="job_file"; filename="job.png"' in seen["body"]


def test_analyze_sends_job_url():
    seen = {}

    def handler(request):
        seen["body"] = request.read()
        return httpx.Response(200, json={})

    client_with(handler).analyze(
        "resume.pdf", b"pdf", job_url="https://jobs.example.com/1"
    )

    assert b"https://jobs.example.com/1" in seen["body"]


# ---------- generate_resume ----------

def test_generate_resume_returns_file_bytes():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["json"] = json.loads(request.read())
        return httpx.Response(200, content=b"%PDF-file")

    resume = {"name": "Sara", "sections": []}

    content = client_with(handler).generate_resume(resume, "pdf")

    assert content == b"%PDF-file"
    assert seen["path"] == "/generate-resume"
    assert seen["json"] == {"resume": resume, "file_format": "pdf"}


# ---------- Errors ----------

@pytest.mark.parametrize(
    "status, body, expected",
    [
        (400, {"detail": "Provide exactly one job description source"},
         "Provide exactly one job description source"),
        (422, {"detail": "PDF contains no extractable text"},
         "PDF contains no extractable text"),
        (422, {"detail": [{"loc": ["body"], "msg": "field required"}]},
         "The request could not be processed (422)."),
        (502, {"detail": "Gemini request failed (code 429)"},
         "The AI service is not available right now. Please try again later."),
        (413, {"detail": "File exceeds the maximum allowed size"},
         "The file is too large."),
    ]
)
def test_backend_errors_become_friendly_messages(status, body, expected):
    client = client_with(lambda request: httpx.Response(status, json=body))

    with pytest.raises(BackendError) as error:
        client.analyze("resume.pdf", b"pdf", job_text="x")

    assert str(error.value) == expected


def test_backend_not_running():

    def handler(request):
        raise httpx.ConnectError("connection refused")

    with pytest.raises(BackendError, match="Is the API server running"):
        client_with(handler).analyze("resume.pdf", b"pdf", job_text="x")


def test_backend_timeout():

    def handler(request):
        raise httpx.ReadTimeout("too slow")

    with pytest.raises(BackendError, match="took too long"):
        client_with(handler).analyze("resume.pdf", b"pdf", job_text="x")

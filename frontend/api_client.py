"""HTTP client used by the Streamlit app to talk to the FastAPI backend."""

import os

import httpx


DEFAULT_BACKEND_URL = "http://127.0.0.1:8000"

ANALYZE_TIMEOUT_SECONDS = 180
GENERATE_TIMEOUT_SECONDS = 60

# Messages shown instead of technical backend details
FRIENDLY_MESSAGES = {
    413: "The file is too large.",
    415: "This file type is not supported.",
    500: "Something went wrong during the analysis. Please try again.",
    502: "The AI service is not available right now. Please try again later.",
}


class BackendError(Exception):
    """A user-friendly error message from the backend."""


def get_backend_url() -> str:
    return os.getenv("BACKEND_URL", DEFAULT_BACKEND_URL).rstrip("/")


def error_message(response: httpx.Response) -> str:

    if response.status_code in FRIENDLY_MESSAGES:
        return FRIENDLY_MESSAGES[response.status_code]

    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = None

    # FastAPI request-validation errors are a list of technical details
    if not isinstance(detail, str) or not detail:
        return f"The request could not be processed ({response.status_code})."

    return detail


class ApiClient:

    def __init__(
        self,
        base_url: str | None = None,
        transport: httpx.BaseTransport | None = None
    ):
        self.base_url = base_url or get_backend_url()
        self.transport = transport   # lets tests replace the network

    def _post(self, path: str, timeout: float, **kwargs) -> httpx.Response:

        try:
            with httpx.Client(
                base_url=self.base_url,
                timeout=timeout,
                transport=self.transport
            ) as client:
                response = client.post(path, **kwargs)

        except httpx.TimeoutException as e:
            raise BackendError(
                "The request took too long. Please try again."
            ) from e

        except httpx.HTTPError as e:
            raise BackendError(
                "Could not reach the backend. Is the API server running?"
            ) from e

        if response.status_code != 200:
            raise BackendError(error_message(response))

        return response

    def analyze(
        self,
        resume_name: str,
        resume_bytes: bytes,
        *,
        job_text: str | None = None,
        job_url: str | None = None,
        job_file: tuple[str, bytes] | None = None
    ) -> dict:

        files = {"resume_file": (resume_name, resume_bytes)}
        data = {}

        if job_file is not None:
            files["job_file"] = job_file

        if job_text is not None:
            data["job_text"] = job_text

        if job_url is not None:
            data["job_url"] = job_url

        response = self._post(
            "/analyze",
            ANALYZE_TIMEOUT_SECONDS,
            files=files,
            data=data
        )

        return response.json()

    def generate_resume(self, resume: dict, file_format: str) -> bytes:

        response = self._post(
            "/generate-resume",
            GENERATE_TIMEOUT_SECONDS,
            json={"resume": resume, "file_format": file_format}
        )

        return response.content

import base64
import json
import os
from types import SimpleNamespace

import pymupdf
import pytest
from dotenv import load_dotenv

from app.core.exceptions import (
    AIServiceError,
    DocumentParsingError,
    NoExtractableTextError
)
from app.services import gemini_client
from app.services.image_parser import detect_image_type, read_image


PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"fake image data"
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"fake image data"


class FakeClient:

    def __init__(self, output_text: str):
        self.output_text = output_text
        self.calls = []
        self.interactions = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(output_text=self.output_text)


def reply(is_job: bool, text: str) -> str:
    return json.dumps({"is_job_description": is_job, "text": text})


# ---------- File type detection ----------

def test_detect_png():
    assert detect_image_type(PNG_BYTES) == "image/png"


def test_detect_jpeg():
    assert detect_image_type(JPEG_BYTES) == "image/jpeg"


@pytest.mark.parametrize(
    "content",
    [b"not an image", b"%PDF-1.7 fake", b""]
)
def test_detect_rejects_non_images(content):
    with pytest.raises(DocumentParsingError):
        detect_image_type(content)


def test_fake_image_never_reaches_gemini():
    client = FakeClient(reply(True, "Hiring"))

    with pytest.raises(DocumentParsingError):
        read_image(b"renamed text file", client=client)

    assert client.calls == []


# ---------- read_image ----------

def test_read_image_returns_transcribed_text():
    client = FakeClient(reply(True, "Data Analyst\nRequired: SQL"))

    assert read_image(PNG_BYTES, client=client) == "Data Analyst\nRequired: SQL"


def test_read_image_sends_image_with_correct_mime_type():
    client = FakeClient(reply(True, "Hiring"))

    read_image(JPEG_BYTES, client=client)

    text_part, image_part = client.calls[0]["input"]

    assert text_part["type"] == "text"
    assert image_part["type"] == "image"
    assert image_part["mime_type"] == "image/jpeg"
    assert base64.b64decode(image_part["data"]) == JPEG_BYTES
    assert client.calls[0]["store"] is False


@pytest.mark.parametrize(
    "output",
    [reply(False, ""), reply(True, "   ")]
)
def test_read_image_without_job_description(output):
    client = FakeClient(output)

    with pytest.raises(NoExtractableTextError):
        read_image(PNG_BYTES, client=client)


def test_read_image_invalid_gemini_reply():
    client = FakeClient("not json")

    with pytest.raises(AIServiceError):
        read_image(PNG_BYTES, client=client)


# ---------- Real Gemini API (live) ----------

load_dotenv()

needs_key = pytest.mark.skipif(
    not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
    reason="GEMINI_API_KEY is not set"
)


def render_png(text: str) -> bytes:
    # A real PNG screenshot of a synthetic job post
    with pymupdf.open() as document:
        page = document.new_page(width=400, height=200)
        page.insert_text((20, 40), text, fontsize=14)
        return page.get_pixmap(dpi=150).tobytes("png")


@pytest.mark.live
@needs_key
def test_live_read_image():
    gemini_client.get_client.cache_clear()

    content = render_png("Job: Data Analyst\nRequired: SQL and Python")

    result = read_image(content)

    assert "SQL" in result
    assert "Python" in result

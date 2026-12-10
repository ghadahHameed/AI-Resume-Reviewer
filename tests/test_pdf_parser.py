import pymupdf
import pytest

from app.services.pdf_parser import read_pdf

from app.core.exceptions import (
    DocumentParsingError,
    NoExtractableTextError
)


def test_read_pdf():

    with pymupdf.open() as document:

        page = document.new_page()

        page.insert_text(
            (50, 50),
            "Skills: Python, SQL, Machine Learning"
        )

        content = document.tobytes()

    result = read_pdf(content)

    assert isinstance(result, str)
    assert "Python" in result
    assert "SQL" in result
    assert "Machine Learning" in result


def test_corrupted_pdf():

    content = b"This is not a valid PDF"

    with pytest.raises(DocumentParsingError):
        read_pdf(content)


def test_pdf_without_text():

    with pymupdf.open() as document:

        document.new_page()

        content = document.tobytes()

    with pytest.raises(NoExtractableTextError):
        read_pdf(content)


def test_password_protected_pdf():

    # Dummy passwords used only to build a synthetic encrypted test PDF.
    with pymupdf.open() as document:

        page = document.new_page()

        page.insert_text(
            (50, 50),
            "Confidential text"
        )

        content = document.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="owner123",
            user_pw="password123"
        )

    with pytest.raises(DocumentParsingError):
        read_pdf(content)

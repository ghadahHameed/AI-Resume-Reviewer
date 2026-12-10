import pymupdf

from app.core.exceptions import (
    DocumentParsingError,
    NoExtractableTextError
)


def read_pdf(content: bytes) -> str:

    try:
        with pymupdf.open(
            stream=content,
            filetype="pdf"
        ) as document:

            if not document.is_pdf:
                raise DocumentParsingError(
                    "Invalid PDF format"
                )

            if document.needs_pass:
                raise DocumentParsingError(
                    "Password-protected PDF is not supported"
                )

            pages = []

            for page in document:
                pages.append(page.get_text())

            text = "\n".join(pages)

    except (pymupdf.FileDataError, RuntimeError) as e:
        raise DocumentParsingError(
            "Unable to process PDF document"
        ) from e

    if not text.strip():
        raise NoExtractableTextError(
            "PDF contains no extractable text"
        )

    return text
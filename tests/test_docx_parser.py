import io
import zipfile

import docx
import pytest

from app.core.config import MAX_DOCX_UNCOMPRESSED_SIZE
from app.core.exceptions import DocumentParsingError, NoExtractableTextError
from app.services.docx_parser import read_docx


def to_bytes(document) -> bytes:
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_read_docx_paragraphs():
    document = docx.Document()
    document.add_paragraph("Skills: Python, SQL, Machine Learning")

    result = read_docx(to_bytes(document))

    assert "Python" in result
    assert "Machine Learning" in result


def test_read_docx_table():
    document = docx.Document()
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Languages"
    table.cell(0, 1).text = "Python, SQL"
    table.cell(1, 0).text = "Tools"
    table.cell(1, 1).text = "Power BI"

    result = read_docx(to_bytes(document))

    assert "Languages | Python, SQL" in result
    assert "Tools | Power BI" in result


def test_read_docx_keeps_document_order():
    document = docx.Document()
    document.add_paragraph("Experience")
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "Data Analyst at XYZ"
    document.add_paragraph("Education")

    lines = read_docx(to_bytes(document)).split("\n")

    assert lines.index("Experience") < lines.index("Data Analyst at XYZ")
    assert lines.index("Data Analyst at XYZ") < lines.index("Education")


def test_read_docx_merged_cells_appear_once():
    document = docx.Document()
    table = document.add_table(rows=1, cols=3)
    table.cell(0, 0).merge(table.cell(0, 1))
    table.cell(0, 0).text = "Merged title"
    table.cell(0, 2).text = "Other"

    result = read_docx(to_bytes(document))

    assert result.count("Merged title") == 1
    assert "Merged title | Other" in result


def test_read_docx_nested_table():
    document = docx.Document()
    outer = document.add_table(rows=1, cols=1)
    inner = outer.cell(0, 0).add_table(rows=1, cols=1)
    inner.cell(0, 0).text = "Nested skill: Docker"

    assert "Nested skill: Docker" in read_docx(to_bytes(document))


def test_read_docx_header_and_footer():
    document = docx.Document()
    section = document.sections[0]
    section.header.paragraphs[0].text = "Jane Doe - Data Analyst"
    section.footer.paragraphs[0].text = "jane@example.com"
    document.add_paragraph("Experience")

    lines = read_docx(to_bytes(document)).split("\n")

    assert lines[0] == "Jane Doe - Data Analyst"
    assert lines[-1] == "jane@example.com"


def test_corrupted_docx():
    with pytest.raises(DocumentParsingError):
        read_docx(b"This is not a valid DOCX")


def test_zip_that_is_not_a_docx():
    buffer = io.BytesIO()

    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("notes.txt", "hello")

    with pytest.raises(DocumentParsingError):
        read_docx(buffer.getvalue())


def test_docx_without_text():
    with pytest.raises(NoExtractableTextError):
        read_docx(to_bytes(docx.Document()))


def test_zip_bomb_is_rejected():
    # Highly compressible data: small on disk, huge when expanded.
    buffer = io.BytesIO()

    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "word/document.xml",
            b"0" * (MAX_DOCX_UNCOMPRESSED_SIZE + 1)
        )

    content = buffer.getvalue()

    assert len(content) < 1024 * 1024   # under 1 MB on disk

    with pytest.raises(DocumentParsingError):
        read_docx(content)

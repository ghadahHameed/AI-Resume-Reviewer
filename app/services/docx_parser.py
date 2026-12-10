import io
import zipfile

import docx
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table
from docx.text.paragraph import Paragraph
from lxml.etree import XMLSyntaxError

from app.core.config import MAX_DOCX_UNCOMPRESSED_SIZE
from app.core.exceptions import DocumentParsingError, NoExtractableTextError


def check_archive_size(content: bytes) -> None:

    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            total_size = sum(info.file_size for info in archive.infolist())

    except zipfile.BadZipFile as e:
        raise DocumentParsingError("Invalid DOCX format") from e

    if total_size > MAX_DOCX_UNCOMPRESSED_SIZE:
        raise DocumentParsingError("DOCX content is too large to process")


def _cell_text(cell) -> str:
    # A cell can hold several paragraphs and even nested tables.
    parts = []

    for block in cell.iter_inner_content():
        if isinstance(block, Paragraph):
            parts.append(block.text)
        else:
            parts.extend(_table_lines(block))

    return " ".join(part.strip() for part in parts if part.strip())


def _table_lines(table: Table) -> list[str]:

    lines = []
    seen_cells = set()

    for row in table.rows:

        cells = []

        for cell in row.cells:
            # Merged cells are returned once per grid position;
            # keep only the first occurrence.
            if cell._tc in seen_cells:
                continue

            seen_cells.add(cell._tc)

            text = _cell_text(cell)

            if text:
                cells.append(text)

        if cells:
            lines.append(" | ".join(cells))

    return lines


def _block_lines(container) -> list[str]:
    # iter_inner_content yields paragraphs and tables in document order.
    lines = []

    for block in container.iter_inner_content():
        if isinstance(block, Paragraph):
            lines.append(block.text)
        else:
            lines.extend(_table_lines(block))

    return lines


def _header_footer_lines(document, part: str) -> list[str]:

    lines = []

    for section in document.sections:
        container = getattr(section, part)

        # Linked headers repeat the previous section's header.
        if container.is_linked_to_previous and lines:
            continue

        for line in _block_lines(container):
            if line.strip() and line not in lines:
                lines.append(line)

    return lines


def read_docx(content: bytes) -> str:

    check_archive_size(content)

    try:
        document = docx.Document(io.BytesIO(content))

        lines = (
            _header_footer_lines(document, "header")
            + _block_lines(document)
            + _header_footer_lines(document, "footer")
        )

    except (
        PackageNotFoundError,
        zipfile.BadZipFile,
        KeyError,
        ValueError,
        XMLSyntaxError
    ) as e:
        raise DocumentParsingError(
            "Unable to process DOCX document"
        ) from e

    text = "\n".join(lines)

    if not text.strip():
        raise NoExtractableTextError(
            "DOCX contains no extractable text"
        )

    return text

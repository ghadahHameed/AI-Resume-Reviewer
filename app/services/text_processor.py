import re
import unicodedata


# ASCII control characters, except tab (\x09) and newline (\x0a).
# Carriage return (\x0d) is handled separately as a line ending.
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Invisible characters that PDF extraction often leaves behind.
# ZWNJ/ZWJ (‌, ‍) are kept because they matter in Arabic and emoji.
_INVISIBLE_CHARS = re.compile(r"[​⁠﻿]")

_HORIZONTAL_WHITESPACE = re.compile(r"[ \t]+")

_MULTIPLE_BLANK_LINES = re.compile(r"\n{3,}")


def clean_text(text: str) -> str:

    text = unicodedata.normalize("NFKC", text)

    text = text.replace("\r\n", "\n").replace("\r", "\n")

    text = _CONTROL_CHARS.sub(" ", text)
    text = _INVISIBLE_CHARS.sub("", text)

    lines = [
        _HORIZONTAL_WHITESPACE.sub(" ", line).strip()
        for line in text.split("\n")
    ]

    text = "\n".join(lines)
    text = _MULTIPLE_BLANK_LINES.sub("\n\n", text)

    return text.strip()


def read_text(content: str) -> str:
    return clean_text(content)


def _split_long_line(line: str, max_words: int) -> list[str]:

    words = line.split()

    return [
        " ".join(words[start:start + max_words])
        for start in range(0, len(words), max_words)
    ]


def chunk_text(
    text: str,
    max_words: int = 80,
    overlap_lines: int = 1
) -> list[str]:

    if max_words < 1:
        raise ValueError("max_words must be at least 1")

    if overlap_lines < 0:
        raise ValueError("overlap_lines cannot be negative")

    # Each unit is (line, word_count). Blank lines are dropped,
    # and lines longer than max_words are split into word groups.
    units: list[tuple[str, int]] = []

    for line in text.split("\n"):
        if not line.strip():
            continue

        for part in _split_long_line(line, max_words):
            units.append((part, len(part.split())))

    chunks: list[str] = []
    current: list[tuple[str, int]] = []
    current_words = 0

    for line, word_count in units:

        if current and current_words + word_count > max_words:

            chunks.append("\n".join(unit[0] for unit in current))

            overlap = current[-overlap_lines:] if overlap_lines else []

            # Drop overlap lines until the next line fits in the chunk.
            while (
                overlap
                and sum(unit[1] for unit in overlap) + word_count > max_words
            ):
                overlap = overlap[1:]

            current = list(overlap)
            current_words = sum(unit[1] for unit in current)

        current.append((line, word_count))
        current_words += word_count

    if current:
        chunks.append("\n".join(unit[0] for unit in current))

    return chunks

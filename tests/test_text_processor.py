import pytest

from app.services.text_processor import (
    clean_text,
    read_text,
    chunk_text
)


# ---------- clean_text ----------

def test_clean_text_collapses_spaces_and_tabs():
    assert clean_text("Python   \t  SQL") == "Python SQL"


def test_clean_text_preserves_line_breaks_and_case():
    text = "Skills\nPython, SQL\nMachine Learning"

    assert clean_text(text) == text


def test_clean_text_collapses_multiple_blank_lines():
    text = "Experience\n\n\n\n\nEducation"

    assert clean_text(text) == "Experience\n\nEducation"


def test_clean_text_normalizes_line_endings():
    assert clean_text("Line one\r\nLine two\rLine three") == (
        "Line one\nLine two\nLine three"
    )


def test_clean_text_removes_control_and_invisible_chars():
    text = "Py​thon\x00 and\x0cSQL﻿"

    assert clean_text(text) == "Python and SQL"


def test_clean_text_applies_unicode_normalization():
    # Full-width letters and a non-breaking space
    text = "Ｐｙｔｈｏｎ developer"

    assert clean_text(text) == "Python developer"


def test_clean_text_strips_each_line():
    assert clean_text("   Python   \n   SQL   ") == "Python\nSQL"


def test_read_text_returns_cleaned_text():
    assert read_text("  Hiring   an AI Engineer  ") == "Hiring an AI Engineer"


# ---------- chunk_text ----------

def make_lines(count: int, words_per_line: int) -> str:
    return "\n".join(
        " ".join(f"w{line}_{word}" for word in range(words_per_line))
        for line in range(count)
    )


def test_chunk_text_short_text_returns_single_chunk():
    text = "Python developer\nThree years of experience"

    assert chunk_text(text) == [text]


def test_chunk_text_empty_text_returns_no_chunks():
    assert chunk_text("") == []
    assert chunk_text("\n\n  \n") == []


def test_chunk_text_respects_max_words():
    text = make_lines(count=20, words_per_line=10)

    chunks = chunk_text(text, max_words=30, overlap_lines=1)

    assert len(chunks) > 1

    for chunk in chunks:
        assert len(chunk.split()) <= 30


def test_chunk_text_keeps_lines_whole():
    text = make_lines(count=20, words_per_line=10)
    original_lines = set(text.split("\n"))

    for chunk in chunk_text(text, max_words=30):
        for line in chunk.split("\n"):
            assert line in original_lines


def test_chunk_text_overlaps_one_line():
    text = make_lines(count=20, words_per_line=10)

    chunks = chunk_text(text, max_words=30, overlap_lines=1)

    for previous, following in zip(chunks, chunks[1:]):
        assert previous.split("\n")[-1] == following.split("\n")[0]


def test_chunk_text_without_overlap_covers_every_line_once():
    text = make_lines(count=20, words_per_line=10)

    chunks = chunk_text(text, max_words=30, overlap_lines=0)
    lines = [line for chunk in chunks for line in chunk.split("\n")]

    assert lines == text.split("\n")


def test_chunk_text_splits_a_line_longer_than_max_words():
    text = " ".join(f"word{i}" for i in range(25))

    chunks = chunk_text(text, max_words=10, overlap_lines=0)

    assert len(chunks) == 3
    assert " ".join(chunks).split() == text.split()


def test_chunk_text_rejects_invalid_parameters():
    with pytest.raises(ValueError):
        chunk_text("text", max_words=0)

    with pytest.raises(ValueError):
        chunk_text("text", overlap_lines=-1)

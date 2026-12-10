import io

import docx
import pymupdf
import pytest
from pydantic import ValidationError

from app.schemas.outputs import ImprovementDraft, TailorRequest
from app.services.resume_tailor import (
    apply_improvements,
    build_tailored_resume,
    prioritize_skills
)
from samples import arabic_resume, english_resume


def change(original: str, suggested: str) -> ImprovementDraft:
    return ImprovementDraft(original=original, suggested=suggested, reason="r")


def bullets(resume) -> list[str]:
    return resume.sections[1].entries[0].bullets


# ---------- apply_improvements ----------

def test_bullet_is_replaced_and_rest_is_unchanged():
    original = english_resume()

    tailored, applied = apply_improvements(original, [
        change("Wrote SQL queries to clean and join customer data",
               "Wrote PostgreSQL queries to clean and join customer data")
    ])

    assert bullets(tailored)[1] == (
        "Wrote PostgreSQL queries to clean and join customer data"
    )
    assert len(applied) == 1

    # Everything else is identical, and the input is not modified
    bullets(tailored)[1] = bullets(original)[1]
    assert tailored == original


def test_summary_is_replaced():
    tailored, _ = apply_improvements(english_resume(), [
        change("Analyst who builds reports. Enjoys working with data.",
               "Data analyst focused on SQL reporting.")
    ])

    assert tailored.sections[0].text == "Data analyst focused on SQL reporting."


def test_one_sentence_of_the_summary():
    tailored, _ = apply_improvements(english_resume(), [
        change("Enjoys working with data.", "Turns data into decisions.")
    ])

    assert tailored.sections[0].text == (
        "Analyst who builds reports. Turns data into decisions."
    )


def test_match_ignores_bullet_case_and_spaces():
    tailored, applied = apply_improvements(english_resume(), [
        change("•  wrote SQL   queries to clean and join customer data",
               "• Wrote optimized SQL queries")
    ])

    assert bullets(tailored)[1] == "Wrote optimized SQL queries"
    assert len(applied) == 1


def test_names_titles_and_unknown_text_are_not_applied():
    original = english_resume()

    tailored, applied = apply_improvements(original, [
        change("Data Analyst", "Senior Data Scientist"),      # job title
        change("XYZ Company", "Google"),                      # company
        change("Led a team of 5", "Led a team of 10"),        # not in resume
    ])

    assert applied == []
    assert tailored == original


def test_special_characters_are_safe():
    tailored, _ = apply_improvements(english_resume(), [
        change("Built dashboards in Power BI – résumé “quote”",
               r"Built \1 dashboards (Power BI) $&")
    ])

    assert bullets(tailored)[0] == r"Built \1 dashboards (Power BI) $&"


def test_arabic_bullet():
    tailored, applied = apply_improvements(arabic_resume(), [
        change("بناء لوحات بيانات باستخدام Power BI لفريق المبيعات",
               "تصميم 5 لوحات Power BI لمتابعة مؤشرات المبيعات")
    ])

    assert tailored.sections[0].entries[0].bullets == [
        "تصميم 5 لوحات Power BI لمتابعة مؤشرات المبيعات"
    ]
    assert len(applied) == 1


def test_short_phrase_inside_a_line_is_not_changed():
    original = english_resume()

    tailored, applied = apply_improvements(original, [
        change("Power BI", "Tableau"),            # inside a bullet
        change("builds reports.", "leads teams."),  # short, inside summary
    ])

    assert applied == []
    assert tailored == original


# ---------- prioritize_skills ----------

def test_job_skills_move_to_the_front():
    tailored = prioritize_skills(english_resume(), ["SQL", "power bi"])

    assert tailored.sections[2].items == ["SQL", "Power BI", "Excel", "Python"]


def test_keyword_must_match_whole_word():
    tailored = prioritize_skills(english_resume(), ["Exc", "R"])

    assert tailored.sections[2].items == ["Excel", "Python", "SQL", "Power BI"]


def test_no_keywords_keeps_order():
    assert prioritize_skills(english_resume(), []) == english_resume()


# ---------- build_tailored_resume ----------

def test_build_pdf():
    content, media_type, filename = build_tailored_resume(
        TailorRequest(resume=english_resume(), file_format="pdf")
    )

    assert media_type == "application/pdf"
    assert filename == "tailored_resume.pdf"
    assert "Sara Ahmed" in pymupdf.open(stream=content, filetype="pdf")[0].get_text()


def test_build_docx():
    content, media_type, filename = build_tailored_resume(
        TailorRequest(resume=english_resume(), file_format="docx")
    )

    assert "wordprocessingml" in media_type
    assert filename == "tailored_resume.docx"
    assert docx.Document(io.BytesIO(content)).paragraphs[0].text == "Sara Ahmed"


def test_request_size_is_limited():
    resume = english_resume()
    resume.sections[0].text = "x" * 100_001

    with pytest.raises(ValidationError):
        TailorRequest(resume=resume, file_format="pdf")

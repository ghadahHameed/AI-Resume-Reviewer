import io
import unicodedata

import docx
import pymupdf
from docx.oxml.ns import qn

from app.schemas.resume import ResumeEntry, ResumeSection, StructuredResume
from app.services.document_generator import (
    generate_docx,
    generate_pdf,
    is_heading,
    is_rtl,
    resume_html,
    resume_is_rtl
)
from samples import arabic_resume, english_resume


# ---------- Helpers ----------

def test_is_heading():
    assert is_heading("WORK EXPERIENCE")
    assert is_heading("المهارات:")
    assert not is_heading("Built dashboards in Power BI")


def test_is_rtl():
    assert is_rtl("بناء لوحات باستخدام Power BI")
    assert not is_rtl("Python and SQL")


def test_document_direction_follows_majority_script():
    assert not resume_is_rtl(english_resume())
    assert resume_is_rtl(arabic_resume())


# ---------- DOCX ----------

def open_docx(content: bytes):
    return docx.Document(io.BytesIO(content))


def docx_texts(resume: StructuredResume) -> list[str]:
    return [p.text for p in open_docx(generate_docx(resume)).paragraphs]


def test_docx_layout_and_text():
    assert docx_texts(english_resume()) == [
        "Sara Ahmed",
        "Data Analyst",
        "sara@example.com  |  Jeddah",
        "SUMMARY",
        "Analyst who builds reports. Enjoys working with data.",
        "EXPERIENCE",
        "Data Analyst\t2022 – Present",      # dates on a right tab stop
        "XYZ Company, Riyadh",
        "Built dashboards in Power BI – résumé “quote”",
        "Wrote SQL queries to clean and join customer data",
        "SKILLS",
        "Excel, Python, SQL, Power BI",
    ]


def test_docx_is_ats_friendly_and_compact():
    document = open_docx(generate_docx(english_resume()))

    assert document.tables == []                         # no tables
    assert len(document.inline_shapes) == 0              # no images

    bullets = [p for p in document.paragraphs if p.style.name == "List Bullet"]
    assert len(bullets) == 2                             # real Word bullets

    # No large default gaps between paragraphs
    assert all(p.paragraph_format.space_after.pt <= 3
               for p in document.paragraphs)


def test_docx_entry_without_title_uses_organization():
    resume = StructuredResume(name="Sara", sections=[
        ResumeSection(heading="Education", kind="entries", entries=[
            ResumeEntry(organization="King Saud University", location="Riyadh")
        ])
    ])

    assert docx_texts(resume)[2:] == ["King Saud University", "Riyadh"]


def test_docx_arabic_is_rtl():
    document = open_docx(generate_docx(arabic_resume()))
    paragraphs = {p.text: p for p in document.paragraphs}

    bullet = paragraphs["بناء لوحات بيانات باستخدام Power BI لفريق المبيعات"]

    assert bullet._p.pPr.find(qn("w:bidi")) is not None
    assert "محللة بيانات  |  2022 – الآن" in paragraphs     # no tab in RTL
    assert "تحليل البيانات، SQL" in paragraphs              # Arabic comma
    assert "الخبرات" in paragraphs                          # not uppercased


# ---------- PDF ----------

def open_pdf(content: bytes):
    return pymupdf.open(stream=content, filetype="pdf")


def test_pdf_english_text_is_extractable():
    document = open_pdf(generate_pdf(english_resume()))
    text = document[0].get_text()

    # What an ATS reads: special characters must survive
    for expected in ("Sara Ahmed", "EXPERIENCE", "résumé “quote”",
                     "2022 – Present", "XYZ Company, Riyadh",
                     "Excel, Python, SQL, Power BI"):
        assert expected in text
    assert "�" not in text


def test_pdf_fits_one_page():
    assert open_pdf(generate_pdf(english_resume())).page_count == 1


def test_pdf_dates_are_right_aligned():
    page = open_pdf(generate_pdf(english_resume()))[0]

    dates = page.search_for("2022 – Present")[0]
    title = page.search_for("Data Analyst")[-1]

    assert dates.x1 > page.rect.width - 60          # at the right margin
    assert abs(dates.y0 - title.y0) < 2             # same line as the title


def test_pdf_fonts_follow_language():
    english = open_pdf(generate_pdf(english_resume()))[0]
    arabic = open_pdf(generate_pdf(arabic_resume()))[0]

    assert any("Noto Sans" in font[3] for font in english.get_fonts())
    assert any("FiraGO" in font[3] for font in arabic.get_fonts())


def test_pdf_ligature_words_are_read_correctly():
    # An ATS must read "office" as "office", not as a ligature glyph
    resume = english_resume()
    resume.sections[0].text = "Verified office files with different efficient tools."

    text = open_pdf(generate_pdf(resume))[0].get_text()

    assert "Verified office files with different efficient tools." in text
    assert not any(0xFB00 <= ord(c) <= 0xFB06 for c in text)


def test_pdf_arabic_is_right_aligned():
    page = open_pdf(generate_pdf(arabic_resume()))[0]

    blocks = page.get_text("blocks")
    bullet = next(b for b in blocks if "Power BI" in b[4])

    # Ends near the right margin (40pt + a small inner padding)
    assert bullet[2] > page.rect.width - 60
    assert bullet[0] > page.rect.width / 3


def test_pdf_arabic_text_is_mostly_recoverable():
    # Known limitation: MuPDF may map a few shaped Arabic glyphs to wrong
    # code points. This checks the text is largely readable, not perfect.
    page = open_pdf(generate_pdf(arabic_resume()))[0]
    text = unicodedata.normalize("NFKC", page.get_text())

    assert "Power BI" in text
    assert "بيانات" in text


def test_html_escapes_resume_text():
    resume = StructuredResume(name="<b>Name</b>", sections=[
        ResumeSection(heading="Skills", kind="list",
                      items=["<script>x</script> & more"])
    ])

    body = resume_html(resume)

    assert "<script>" not in body and "<b>Name" not in body

    text = open_pdf(generate_pdf(resume))[0].get_text()

    assert "<script>x</script> & more" in text


def test_pdf_long_resume_gets_multiple_pages():
    resume = StructuredResume(name="Name", sections=[
        ResumeSection(heading="Experience", kind="entries", entries=[
            ResumeEntry(title=f"Job {i}", bullets=[
                f"Achievement number {n} with some descriptive text"
                for n in range(5)
            ])
            for i in range(30)
        ])
    ])

    assert open_pdf(generate_pdf(resume)).page_count > 1

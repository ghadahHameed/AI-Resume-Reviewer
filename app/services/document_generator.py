"""Lay out a structured resume as ATS-friendly DOCX and PDF files.

ATS-friendly means: one column, no images, no text boxes, standard
section headings, simple bullets and real selectable text. The layout is
compact so a typical resume fits on one or two pages.
"""

import html
import io
import re

import docx
import pymupdf
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from app.schemas.resume import ResumeEntry, StructuredResume


SECTION_HEADINGS = {
    # English
    "summary", "professional summary", "profile", "objective", "about me",
    "experience", "work experience", "professional experience",
    "employment history", "work history", "education", "skills",
    "technical skills", "core skills", "projects", "certifications",
    "certificates", "courses", "training", "languages", "awards",
    "achievements", "publications", "volunteer experience", "volunteering",
    "interests", "contact", "contact information", "references",
    # Arabic
    "الملخص", "الملخص المهني", "نبذة", "نبذة عني", "الهدف", "الهدف الوظيفي",
    "الخبرات", "الخبرة", "الخبرات العملية", "الخبرة العملية",
    "الخبرات المهنية", "التعليم", "المؤهلات", "المؤهلات العلمية",
    "المهارات", "المهارات التقنية", "المشاريع", "الشهادات", "الدورات",
    "الدورات التدريبية", "اللغات", "الجوائز", "الإنجازات", "التطوع",
    "العمل التطوعي", "الاهتمامات", "الهوايات", "معلومات التواصل",
    "المعرفون",
}

BULLET_PATTERN = re.compile(r"^\s*[•●▪◦‣\-\*–·]\s+")

ARABIC_LETTER = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿ]")
LATIN_LETTER = re.compile(r"[A-Za-z]")


# ---------- Shared helpers ----------

def is_rtl(text: str) -> bool:
    return len(ARABIC_LETTER.findall(text)) > len(LATIN_LETTER.findall(text))


def is_heading(line: str) -> bool:
    normalized = " ".join(line.strip().rstrip(":：").split()).lower()
    return normalized in SECTION_HEADINGS


def resume_is_rtl(resume: StructuredResume) -> bool:
    """One direction for the whole document: the majority script."""

    # Imported here to avoid a circular import with the structurer.
    from app.services.resume_structurer import resume_to_text

    return is_rtl(resume_to_text(resume))


def heading_text(heading: str, rtl: bool) -> str:
    # Uppercase English headings; Arabic has no letter case.
    return heading if rtl else heading.upper()


def list_text(items: list[str], rtl: bool) -> str:
    return ("، " if rtl else ", ").join(items)


def entry_subtitle(entry: ResumeEntry, rtl: bool) -> str:
    """Second line of an entry: organization and location."""

    if not entry.title:
        # The organization is already the first line.
        return entry.location

    parts = (entry.organization, entry.location)

    return ("، " if rtl else ", ").join(part for part in parts if part)


def entry_title(entry: ResumeEntry) -> str:
    return entry.title or entry.organization


# ---------- Sizes (points) ----------

NAME_SIZE = 18
HEADLINE_SIZE = 11
CONTACT_SIZE = 9.5
HEADING_SIZE = 11
BODY_SIZE = 10
GRAY = RGBColor(0x44, 0x44, 0x44)


# ---------- DOCX ----------

FONT_NAME = "Arial"   # available in Word everywhere; supports Arabic

PAGE_WIDTH = Inches(8.27)      # A4
PAGE_HEIGHT = Inches(11.69)
SIDE_MARGIN = Inches(0.6)
TOP_MARGIN = Inches(0.5)


def _add_run(paragraph, text: str, size: float, *, bold: bool = False,
             italic: bool = False, gray: bool = False, rtl: bool = False):

    run = paragraph.add_run(text)
    run.font.name = FONT_NAME
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic

    if gray:
        run.font.color.rgb = GRAY

    # Arabic is a "complex script" in Word: it has its own font/size/bold.
    rpr = run._element.get_or_add_rPr()
    rpr.get_or_add_rFonts().set(qn("w:cs"), FONT_NAME)

    size_cs = OxmlElement("w:szCs")
    size_cs.set(qn("w:val"), str(int(size * 2)))
    rpr.append(size_cs)

    if bold:
        rpr.append(OxmlElement("w:bCs"))

    if italic:
        rpr.append(OxmlElement("w:iCs"))

    if rtl:
        rpr.append(OxmlElement("w:rtl"))

    return run


def _new_paragraph(document, rtl: bool, *, style: str | None = None,
                   align=None, before: float = 0, after: float = 0):

    paragraph = document.add_paragraph(style=style)
    paragraph_format = paragraph.paragraph_format
    paragraph_format.space_before = Pt(before)
    paragraph_format.space_after = Pt(after)
    paragraph_format.line_spacing = 1.0

    if rtl:
        paragraph._p.get_or_add_pPr().append(OxmlElement("w:bidi"))

    if align is not None:
        paragraph.alignment = align
    elif rtl:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    return paragraph


def _add_bottom_border(paragraph) -> None:
    border = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "888888")
    border.append(bottom)
    paragraph._p.get_or_add_pPr().append(border)


def _docx_entry(document, entry: ResumeEntry, rtl: bool) -> None:

    title = entry_title(entry)

    if title or entry.dates:
        paragraph = _new_paragraph(document, rtl, before=5, after=0)
        _add_run(paragraph, title, BODY_SIZE, bold=True, rtl=rtl)

        if entry.dates:
            if rtl:
                # Right tab stops do not mirror reliably in RTL paragraphs
                _add_run(paragraph, "  |  " + entry.dates, BODY_SIZE,
                         gray=True, rtl=rtl)
            else:
                text_width = PAGE_WIDTH - 2 * SIDE_MARGIN
                paragraph.paragraph_format.tab_stops.add_tab_stop(
                    text_width, WD_TAB_ALIGNMENT.RIGHT
                )
                _add_run(paragraph, "\t" + entry.dates, BODY_SIZE, gray=True)

    subtitle = entry_subtitle(entry, rtl)

    if subtitle:
        paragraph = _new_paragraph(document, rtl, after=1)
        _add_run(paragraph, subtitle, BODY_SIZE, italic=True, rtl=rtl)

    for bullet in entry.bullets:
        paragraph = _new_paragraph(document, rtl, style="List Bullet",
                                   after=1)
        _add_run(paragraph, bullet, BODY_SIZE, rtl=rtl)


def generate_docx(resume: StructuredResume) -> bytes:

    rtl = resume_is_rtl(resume)
    document = docx.Document()

    for section in document.sections:
        section.page_width, section.page_height = PAGE_WIDTH, PAGE_HEIGHT
        section.left_margin = section.right_margin = SIDE_MARGIN
        section.top_margin = section.bottom_margin = TOP_MARGIN

    center = WD_ALIGN_PARAGRAPH.CENTER

    paragraph = _new_paragraph(document, rtl, align=center)
    _add_run(paragraph, resume.name, NAME_SIZE, bold=True, rtl=rtl)

    if resume.headline:
        paragraph = _new_paragraph(document, rtl, align=center, before=2)
        _add_run(paragraph, resume.headline, HEADLINE_SIZE, rtl=rtl)

    if resume.contact:
        paragraph = _new_paragraph(document, rtl, align=center, before=3)
        _add_run(paragraph, "  |  ".join(resume.contact), CONTACT_SIZE,
                 gray=True, rtl=rtl)

    for section in resume.sections:

        if section.heading:
            paragraph = _new_paragraph(document, rtl, before=10, after=3)
            _add_run(paragraph, heading_text(section.heading, rtl),
                     HEADING_SIZE, bold=True, rtl=rtl)
            _add_bottom_border(paragraph)

        if section.kind == "paragraph" and section.text:
            paragraph = _new_paragraph(document, rtl, after=1)
            _add_run(paragraph, section.text, BODY_SIZE, rtl=rtl)

        elif section.kind == "list" and section.items:
            paragraph = _new_paragraph(document, rtl, after=1)
            _add_run(paragraph, list_text(section.items, rtl), BODY_SIZE,
                     rtl=rtl)

        else:
            for entry in section.entries:
                _docx_entry(document, entry, rtl)

    buffer = io.BytesIO()
    document.save(buffer)

    return buffer.getvalue()


# ---------- HTML (PDF) ----------

PAGE_MARGIN = 40   # points

RESUME_CSS = f"""
body {{ font-size: {BODY_SIZE}pt; line-height: 1.25; }}
h1 {{ font-size: {NAME_SIZE}pt; text-align: center; margin: 0; }}
.headline {{ font-size: {HEADLINE_SIZE}pt; text-align: center;
             margin: 2pt 0 0 0; }}
.contact {{ font-size: {CONTACT_SIZE}pt; text-align: center; color: #444;
            margin: 3pt 0 0 0; }}
h2 {{ font-size: {HEADING_SIZE}pt; margin: 10pt 0 3pt 0;
      border-bottom: 1px solid #888; padding-bottom: 1pt; }}
p {{ margin: 0 0 1pt 0; }}
table {{ width: 100%; border-collapse: collapse; margin-top: 5pt; }}
td {{ padding: 0; }}
.title {{ font-weight: bold; }}
.entry {{ margin-top: 5pt; }}
.dates {{ text-align: right; color: #444; white-space: nowrap; }}
.subtitle {{ font-style: italic; }}
ul {{ margin: 1pt 0 0 0; padding-left: 14pt; }}
li {{ margin: 0 0 1pt 0; }}
.bullet {{ margin: 0 8pt 1pt 0; }}
"""


def _escape(text: str) -> str:
    return html.escape(text)


def _html_entry(entry: ResumeEntry, rtl: bool) -> str:

    title = _escape(entry_title(entry))
    dates = _escape(entry.dates)
    parts = []

    if title or dates:
        if rtl:
            # Tables do not mirror in RTL, so the dates follow the title
            separator = "  |  " if title and dates else ""
            parts.append(
                f'<p class="entry"><b>{title}</b>{separator}{dates}</p>'
            )
        else:
            parts.append(
                f'<table><tr><td class="title">{title}</td>'
                f'<td class="dates">{dates}</td></tr></table>'
            )

    subtitle = entry_subtitle(entry, rtl)

    if subtitle:
        parts.append(f'<p class="subtitle">{_escape(subtitle)}</p>')

    if entry.bullets and rtl:
        # List markers stay on the left in RTL, so the bullet is text
        parts.extend(f'<p class="bullet">•  {_escape(bullet)}</p>'
                     for bullet in entry.bullets)

    elif entry.bullets:
        items = "".join(f"<li>{_escape(bullet)}</li>"
                        for bullet in entry.bullets)
        parts.append(f"<ul>{items}</ul>")

    return "\n".join(parts)


def resume_html(resume: StructuredResume) -> str:
    """The resume body as HTML; all resume text is escaped."""

    rtl = resume_is_rtl(resume)
    parts = [f"<h1>{_escape(resume.name)}</h1>"]

    if resume.headline:
        parts.append(f'<p class="headline">{_escape(resume.headline)}</p>')

    if resume.contact:
        contact = "  |  ".join(_escape(item) for item in resume.contact)
        parts.append(f'<p class="contact">{contact}</p>')

    for section in resume.sections:

        if section.heading:
            parts.append(
                f"<h2>{_escape(heading_text(section.heading, rtl))}</h2>"
            )

        if section.kind == "paragraph" and section.text:
            parts.append(f"<p>{_escape(section.text)}</p>")

        elif section.kind == "list" and section.items:
            parts.append(f"<p>{_escape(list_text(section.items, rtl))}</p>")

        else:
            parts.extend(_html_entry(entry, rtl) for entry in section.entries)

    body = "\n".join(parts)

    # dir="rtl" sets both the reading direction and the right alignment
    return f'<div dir="rtl">{body}</div>' if rtl else body


# Fonts from pymupdf-fonts: (regular, bold).
# - Noto Sans: its text extracts cleanly. FiraGO draws "fi", "ff", "ffi"
#   as single glyphs that extract wrongly ("office" -> "o?ce"), which an
#   ATS would misread. Arabic letters fall back to a built-in font.
# - FiraGO: the best Arabic text layer of the available fonts.
LATIN_FONTS = ("notos", "notosbo")
ARABIC_FONTS = ("figo", "figbo")


def generate_pdf(resume: StructuredResume) -> bytes:

    regular, bold = ARABIC_FONTS if resume_is_rtl(resume) else LATIN_FONTS

    archive = pymupdf.Archive()
    css = pymupdf.css_for_pymupdf_font(regular, archive=archive, name="resume")
    css = pymupdf.css_for_pymupdf_font(
        bold, CSS=css, archive=archive, name="resume"
    )
    css += "body { font-family: resume; }"

    story = pymupdf.Story(resume_html(resume), user_css=css + RESUME_CSS,
                          archive=archive)

    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)

    page = pymupdf.paper_rect("a4")
    content_area = page + (PAGE_MARGIN, PAGE_MARGIN,
                           -PAGE_MARGIN, -PAGE_MARGIN)

    more = True

    while more:
        device = writer.begin_page(page)
        more, _ = story.place(content_area)
        story.draw(device)
        writer.end_page()

    writer.close()

    return buffer.getvalue()

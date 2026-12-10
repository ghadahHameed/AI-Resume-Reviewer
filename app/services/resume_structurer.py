"""Organize resume text into sections (name, contact, jobs, skills...).

Gemini only reorganizes: it must copy every piece of text exactly.
Code then checks that:
  1. every piece really exists in the original resume (nothing invented);
  2. most of the original words survived (nothing important dropped).
If the check fails, or Gemini is unavailable, a simple code-only
structure is used instead.
"""

import re
import unicodedata

from google import genai

from app.core.config import STRUCTURE_MIN_COVERAGE
from app.core.exceptions import AIServiceError
from app.schemas.resume import ResumeEntry, ResumeSection, StructuredResume
from app.services.ai_feedback import SYSTEM_INSTRUCTION, wrap
from app.services.document_generator import BULLET_PATTERN, is_heading
from app.services.gemini_client import generate_structured


class StructureRejectedError(Exception):
    """The AI structure dropped or changed too much of the resume."""


# ---------- Comparing text ----------

def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return " ".join(text.split()).lower()


def exists_in(piece: str, normalized_original: str) -> bool:
    piece = normalize(BULLET_PATTERN.sub("", piece))
    return bool(piece) and piece in normalized_original


def words(text: str) -> list[str]:
    return re.findall(r"\w+", normalize(text))


# ---------- Resume -> plain text ----------

def resume_to_text(resume: StructuredResume) -> str:
    """One complete line per bullet, used for matching and feedback."""

    lines = [resume.name, resume.headline, " | ".join(resume.contact)]

    for section in resume.sections:

        lines.append(section.heading)

        if section.kind == "paragraph":
            lines.append(section.text)

        elif section.kind == "list":
            lines.append(", ".join(section.items))

        else:
            for entry in section.entries:
                header = [entry.title, entry.organization,
                          entry.location, entry.dates]
                lines.append(" | ".join(part for part in header if part))
                lines.extend(f"• {bullet}" for bullet in entry.bullets)

    return "\n".join(line for line in lines if line.strip())


# ---------- Guards ----------

def remove_invented_text(
    resume: StructuredResume,
    original_text: str
) -> StructuredResume:
    """Drop every piece of text that is not in the original resume."""

    original = normalize(original_text)

    def keep(text: str) -> str:
        return text.strip() if exists_in(text, original) else ""

    def keep_all(texts: list[str]) -> list[str]:
        return [text.strip() for text in texts if exists_in(text, original)]

    if not keep(resume.name):
        raise StructureRejectedError("The name is not in the resume")

    sections = []

    for section in resume.sections:

        # Headings are labels: a standard heading may replace a missing one.
        if not (keep(section.heading) or is_heading(section.heading)):
            continue

        entries = []

        for entry in section.entries:
            cleaned = ResumeEntry(
                title=keep(entry.title),
                organization=keep(entry.organization),
                location=keep(entry.location),
                dates=keep(entry.dates),
                bullets=keep_all(entry.bullets)
            )

            if any(cleaned.model_dump().values()):
                entries.append(cleaned)

        cleaned_section = ResumeSection(
            heading=section.heading.strip(),
            kind=section.kind,
            text=keep(section.text),
            items=keep_all(section.items),
            entries=entries
        )

        if cleaned_section.text or cleaned_section.items or entries:
            sections.append(cleaned_section)

    return StructuredResume(
        name=resume.name.strip(),
        headline=keep(resume.headline),
        contact=keep_all(resume.contact),
        sections=sections
    )


def coverage(original_text: str, resume: StructuredResume) -> float:
    """Share of the original words that also appear in the structure."""

    original_words = words(original_text)

    if not original_words:
        return 1.0

    kept = set(words(resume_to_text(resume)))

    return sum(word in kept for word in original_words) / len(original_words)


# ---------- With Gemini ----------

def build_structure_prompt(resume_text: str) -> str:
    return f"""\
Organize the resume below into the given JSON structure.

Rules:
- Copy every piece of text exactly as written: same words, same
  language, same spelling. Do not rewrite, translate, summarize, correct
  or add anything.
- Keep all the content. Do not drop any line.
- The text was extracted from a file, so one sentence may be broken
  across several lines: join those parts into one bullet.
- Remove only bullet symbols, icons and decorative characters.
- name: the candidate's name. headline: the title line under the name,
  only if there is one. contact: email, phone, city, links; one per item.
- Keep the resume's own section headings and their order. Text that has
  no heading goes in a section with a standard heading such as "Summary".
- Section kind: "paragraph" for a summary or profile; "list" for short
  items such as skills, tools, languages or certifications (one item
  each); "entries" for jobs, education, projects and similar.
- In an entry, put the title, organization, location and dates in their
  own fields when the resume has them.
- organization and location are only for a real company, university,
  client or place. Never split a sentence to fill them. A project or item
  described in one sentence goes, whole, in "bullets" with an empty
  title (or its short name as the title, if it has one).

{wrap("resume", resume_text)}
"""


# Copying and organizing needs no creativity: the most predictable output
STRUCTURE_TEMPERATURE = 0.0


def drop_repeated_fields(resume: StructuredResume) -> StructuredResume:
    """Clear an organization or location that only repeats bullet text.

    In entries without dates (projects and similar), Gemini sometimes
    copies part of a sentence into these fields, which then shows as a
    fake company name. Jobs, which have dates, are left alone.
    """

    cleaned = resume.model_copy(deep=True)

    for section in cleaned.sections:
        for entry in section.entries:

            if entry.dates:
                continue

            bullets = " ".join(normalize(bullet) for bullet in entry.bullets)

            if entry.organization and normalize(entry.organization) in bullets:
                entry.organization = ""

            if entry.location and normalize(entry.location) in bullets:
                entry.location = ""

    return cleaned


def structure_with_ai(
    resume_text: str,
    client: genai.Client | None = None
) -> StructuredResume:

    resume = generate_structured(
        build_structure_prompt(resume_text),
        StructuredResume,
        SYSTEM_INSTRUCTION,
        client=client,
        temperature=STRUCTURE_TEMPERATURE
    )

    resume = drop_repeated_fields(remove_invented_text(resume, resume_text))

    if coverage(resume_text, resume) < STRUCTURE_MIN_COVERAGE:
        raise StructureRejectedError("Too much of the resume was dropped")

    return resume


# ---------- Without Gemini (fallback) ----------

PARAGRAPH_HEADINGS = {
    "summary", "professional summary", "profile", "objective", "about me",
    "الملخص", "الملخص المهني", "نبذة", "نبذة عني", "الهدف", "الهدف الوظيفي",
}

LIST_HEADINGS = {
    "skills", "technical skills", "core skills", "languages", "interests",
    "certifications", "certificates", "courses", "training",
    "المهارات", "المهارات التقنية", "اللغات", "الاهتمامات", "الهوايات",
    "الشهادات", "الدورات", "الدورات التدريبية",
}

LIST_SEPARATORS = re.compile(r"\s*[,،|•·;]\s*")


def _heading_key(line: str) -> str:
    return " ".join(line.strip().rstrip(":：").split()).lower()


def _fill_section(section: ResumeSection, lines: list[str]) -> None:

    if section.kind == "paragraph":
        section.text = " ".join(lines)

    elif section.kind == "list":
        for line in lines:
            line = BULLET_PATTERN.sub("", line)
            section.items.extend(
                item for item in LIST_SEPARATORS.split(line) if item
            )

    else:
        for line in lines:
            if BULLET_PATTERN.match(line):
                if not section.entries:
                    section.entries.append(ResumeEntry())
                section.entries[-1].bullets.append(
                    BULLET_PATTERN.sub("", line)
                )

            # A line starting in lowercase continues the previous bullet
            elif (section.entries and section.entries[-1].bullets
                  and line[:1].islower()):
                section.entries[-1].bullets[-1] += " " + line

            else:
                section.entries.append(ResumeEntry(title=line))


def structure_from_text(resume_text: str) -> StructuredResume:
    """A simple structure from headings and bullets, without AI."""

    lines = [line.strip() for line in resume_text.split("\n") if line.strip()]

    resume = StructuredResume(name=lines[0] if lines else "")

    # Lines before the first heading: short ones are contact details,
    # long ones are an untitled summary.
    intro = ResumeSection(heading="Summary", kind="paragraph")
    groups: list[tuple[ResumeSection, list[str]]] = [(intro, [])]

    if not any(is_heading(line) for line in lines[1:]):
        # No known headings at all: keep everything in one plain section
        section = ResumeSection(heading="", kind="entries")
        _fill_section(section, lines[1:])
        resume.sections.append(section)
        return resume

    for line in lines[1:]:

        if is_heading(line):
            key = _heading_key(line)
            kind = ("paragraph" if key in PARAGRAPH_HEADINGS
                    else "list" if key in LIST_HEADINGS
                    else "entries")
            groups.append(
                (ResumeSection(heading=line.rstrip(":："), kind=kind), [])
            )

        elif len(groups) == 1 and len(line.split()) <= 8:
            resume.contact.append(line)

        else:
            groups[-1][1].append(line)

    for section, section_lines in groups:
        _fill_section(section, section_lines)

        if section.text or section.items or section.entries:
            resume.sections.append(section)

    return resume


# ---------- Clean-up ----------

# An entry whose "title" is longer than this is really a sentence.
MAX_TITLE_WORDS = 8


def _is_sentence_entry(entry: ResumeEntry) -> bool:
    return (len(entry.title.split()) > MAX_TITLE_WORDS
            and not (entry.organization or entry.location or entry.dates
                     or entry.bullets))


def sentences_to_bullets(resume: StructuredResume) -> StructuredResume:
    """Turn entries that are only one long sentence into bullets.

    E.g. "Graduation project: a website for booking rooms using PHP" has
    no organization or dates: shown as a bold title it looks wrong, and
    improvements (which apply to bullets) could not reach it.
    Consecutive sentences are grouped into one list.
    """

    tailored = resume.model_copy(deep=True)

    for section in tailored.sections:

        entries = []

        for entry in section.entries:

            if not _is_sentence_entry(entry):
                entries.append(entry)

            elif entries and not entries[-1].title and entries[-1].bullets:
                entries[-1].bullets.append(entry.title)

            else:
                entries.append(ResumeEntry(bullets=[entry.title]))

        section.entries = entries

    return tailored


# ---------- Entry point ----------

def structure_resume(
    resume_text: str,
    client: genai.Client | None = None
) -> StructuredResume:

    try:
        resume = structure_with_ai(resume_text, client=client)

    except (AIServiceError, StructureRejectedError):
        resume = structure_from_text(resume_text)

    return sentences_to_bullets(resume)

"""Apply approved improvements to a structured resume and build the file.

Only the text of the improved lines changes; names, titles, companies
and dates are never touched. Nothing is stored.
"""

import re

from app.schemas.outputs import ImprovementDraft, TailorRequest
from app.schemas.resume import StructuredResume
from app.services.document_generator import (
    BULLET_PATTERN,
    generate_docx,
    generate_pdf
)
from app.services.resume_structurer import normalize


MEDIA_TYPES = {
    "pdf": "application/pdf",
    "docx": (
        "application/vnd.openxmlformats-officedocument"
        ".wordprocessingml.document"
    ),
}

GENERATORS = {
    "pdf": generate_pdf,
    "docx": generate_docx,
}


def _flexible_pattern(text: str) -> re.Pattern:
    # Match the words of `text` with any whitespace between them,
    # ignoring case.
    words = [re.escape(word) for word in text.split()]
    return re.compile(r"\s+".join(words), re.IGNORECASE)


# A partial change of the summary must be at least this many words,
# so a short phrase such as a job title is never swapped inside it.
MIN_PARTIAL_WORDS = 4


def _replace(piece: str, original: str, suggested: str,
             allow_partial: bool = False) -> str | None:
    """The new piece if `original` matches it, otherwise None.

    Bullets must match whole. Only a paragraph (the summary) may have
    one of its sentences replaced. List items (skills, languages...) are
    never rewritten: changing one could add a skill the candidate lacks.
    """

    original = BULLET_PATTERN.sub("", original).strip()

    if not original:
        return None

    if normalize(original) == normalize(piece):
        return suggested

    if (not allow_partial
            or len(original.split()) < MIN_PARTIAL_WORDS
            or normalize(original) not in normalize(piece)):
        return None

    # Part of a longer piece, e.g. one sentence of the summary.
    # A function replacement avoids interpreting "\1" etc. in the text.
    return _flexible_pattern(original).sub(lambda _: suggested, piece,
                                           count=1)


def _apply_one(resume: StructuredResume,
               improvement: ImprovementDraft) -> bool:
    """Change the first matching line in place. True if one changed."""

    suggested = BULLET_PATTERN.sub("", improvement.suggested).strip()

    for section in resume.sections:

        if section.kind == "paragraph":
            new = _replace(section.text, improvement.original, suggested,
                           allow_partial=True)
            if new is not None:
                section.text = new
                return True

        for entry in section.entries:
            for index, bullet in enumerate(entry.bullets):
                new = _replace(bullet, improvement.original, suggested)
                if new is not None:
                    entry.bullets[index] = new
                    return True

    return False


def apply_improvements(
    resume: StructuredResume,
    improvements: list[ImprovementDraft]
) -> tuple[StructuredResume, list[ImprovementDraft]]:
    """Return (tailored copy, the improvements that were applied).

    Improvements that point at a name, title, company, date, list item
    or text that is not in the resume are not applied.
    """

    tailored = resume.model_copy(deep=True)

    applied = [improvement for improvement in improvements
               if _apply_one(tailored, improvement)]

    return tailored, applied


def prioritize_skills(
    resume: StructuredResume,
    keywords: list[str]
) -> StructuredResume:
    """Move list items that mention a job keyword to the front.

    The order of the other items is kept, and nothing is added.
    """

    patterns = [
        re.compile(rf"(?<!\w){re.escape(keyword)}(?!\w)", re.IGNORECASE)
        for keyword in keywords if keyword.strip()
    ]

    def relevant(item: str) -> bool:
        return any(pattern.search(item) for pattern in patterns)

    tailored = resume.model_copy(deep=True)

    for section in tailored.sections:
        if section.kind == "list":
            # sorted() is stable: relevant items first, same order inside
            section.items = sorted(section.items,
                                   key=lambda item: not relevant(item))

    return tailored


def build_tailored_resume(request: TailorRequest) -> tuple[bytes, str, str]:
    """Return (file bytes, media type, file name). Nothing is stored."""

    content = GENERATORS[request.file_format](request.resume)

    return (
        content,
        MEDIA_TYPES[request.file_format],
        f"tailored_resume.{request.file_format}"
    )

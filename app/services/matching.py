import re
from typing import Callable

import numpy as np

from app.core.config import (
    CHUNK_MAX_WORDS,
    IMPORTANCE_WEIGHTS,
    MATCH_MET_THRESHOLD,
    MATCH_PARTIAL_THRESHOLD,
    MIN_UNIT_WORDS,
    STATUS_VALUES
)
from app.schemas.matching import (
    MatchResult,
    MatchStatus,
    Requirement,
    RequirementMatch
)
from app.services.embeddings import embed
from app.services.text_processor import chunk_text


EmbedFunction = Callable[[list[str]], np.ndarray]


def get_resume_units(resume_text: str) -> list[str]:
    # Lines give precise evidence for short requirements ("SQL");
    # chunks give context for broader ones ("stakeholder communication").
    lines = [
        line.strip()
        for line in resume_text.split("\n")
        if line.strip()
    ]

    chunks = chunk_text(resume_text, max_words=CHUNK_MAX_WORDS)

    # dict.fromkeys removes duplicates while keeping order
    units = list(dict.fromkeys(lines + chunks))

    # Drop very short units such as section headers ("Skills"), which
    # look similar to many requirements and produce false evidence.
    # Short skills ("Python") are still caught by keyword matching.
    long_units = [
        unit for unit in units
        if len(unit.split()) >= MIN_UNIT_WORDS
    ]

    # Fallback for a tiny resume where every unit is short.
    return long_units or units


def _keyword_pattern(keyword: str) -> re.Pattern:
    # Not preceded/followed by a word character, so "Java" does not
    # match "JavaScript", while "C++" and "Node.js" still work.
    return re.compile(
        r"(?<!\w)" + re.escape(keyword) + r"(?!\w)",
        re.IGNORECASE
    )


def _unique_keywords(keywords: list[str]) -> list[str]:

    seen = set()
    unique = []

    for keyword in keywords:
        keyword = keyword.strip()

        if keyword and keyword.lower() not in seen:
            seen.add(keyword.lower())
            unique.append(keyword)

    return unique


def find_keywords(keywords: list[str], resume_text: str) -> list[str]:
    return [
        keyword
        for keyword in _unique_keywords(keywords)
        if _keyword_pattern(keyword).search(resume_text)
    ]


def _line_containing(keyword: str, resume_text: str) -> str | None:

    pattern = _keyword_pattern(keyword)

    for line in resume_text.split("\n"):
        if pattern.search(line):
            return line.strip()

    return None


def decide_status(
    similarity: float,
    keyword_count: int,
    matched_keyword_count: int,
    any_keyword: bool = False
) -> MatchStatus:

    # "Power BI or Tableau": one of the alternatives is enough
    needed = 1 if any_keyword else keyword_count

    keywords_satisfied = (
        keyword_count > 0
        and matched_keyword_count >= needed
    )

    if similarity >= MATCH_MET_THRESHOLD or keywords_satisfied:
        return "met"

    if similarity >= MATCH_PARTIAL_THRESHOLD or matched_keyword_count > 0:
        return "partial"

    return "missing"


def calculate_score(matches: list[RequirementMatch]) -> int:

    if not matches:
        return 0

    total_weight = sum(
        IMPORTANCE_WEIGHTS[match.requirement.importance]
        for match in matches
    )

    earned = sum(
        IMPORTANCE_WEIGHTS[match.requirement.importance]
        * STATUS_VALUES[match.status]
        for match in matches
    )

    return round(100 * earned / total_weight)


def match_requirements(
    requirements: list[Requirement],
    resume_text: str,
    embed_fn: EmbedFunction = embed
) -> MatchResult:

    if not requirements:
        raise ValueError("At least one requirement is needed for matching")

    units = get_resume_units(resume_text)

    if not units:
        raise ValueError("Resume text is empty")

    requirement_vectors = embed_fn([req.text for req in requirements])
    unit_vectors = embed_fn(units)

    # Vectors are normalized, so the matrix product is cosine similarity.
    # Shape: (number of requirements, number of resume units)
    similarities = requirement_vectors @ unit_vectors.T

    matches = []

    for index, requirement in enumerate(requirements):

        best_unit = int(np.argmax(similarities[index]))
        similarity = float(similarities[index][best_unit])

        keywords = _unique_keywords(requirement.keywords)
        matched_keywords = find_keywords(keywords, resume_text)

        status = decide_status(
            similarity,
            len(keywords),
            len(matched_keywords),
            any_keyword=requirement.any_keyword
        )

        if matched_keywords:
            evidence = _line_containing(matched_keywords[0], resume_text)
        elif status != "missing":
            evidence = units[best_unit]
        else:
            evidence = None

        matches.append(
            RequirementMatch(
                requirement=requirement,
                status=status,
                similarity=round(similarity, 3),
                matched_keywords=matched_keywords,
                evidence=evidence
            )
        )

    return MatchResult(
        score=calculate_score(matches),
        matches=matches
    )

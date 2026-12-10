import hashlib

import numpy as np
import pytest

from app.core.config import MATCH_MET_THRESHOLD, MATCH_PARTIAL_THRESHOLD
from app.schemas.matching import Requirement, RequirementMatch
from app.services.matching import (
    calculate_score,
    decide_status,
    find_keywords,
    get_resume_units,
    match_requirements
)


RESUME = (
    "Experience\n"
    "Data Analyst at XYZ Company (2022-2024)\n"
    "Built dashboards in Power BI for the sales team\n"
    "Wrote SQL queries to clean and join customer data\n"
    "Presented monthly reports to management"
)

SQL_LINE = "Wrote SQL queries to clean and join customer data"

SECTION_HEADERS = {"Experience", "Skills", "Education"}

# Similarity values derived from config, so tests survive recalibration
HIGH = MATCH_MET_THRESHOLD + 0.05
MEDIUM = (MATCH_MET_THRESHOLD + MATCH_PARTIAL_THRESHOLD) / 2
LOW = 0.10


# ---------- Fake embedder ----------

DIM = 256


def random_unit_vector(text: str) -> np.ndarray:
    # Deterministic per text; random 256-d vectors are almost orthogonal,
    # so unrelated texts get a similarity close to 0.
    seed = int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)
    vector = np.random.default_rng(seed).normal(size=DIM)
    return vector / np.linalg.norm(vector)


def basis(index: int) -> np.ndarray:
    vector = np.zeros(DIM)
    vector[index] = 1.0
    return vector


class FakeEmbedder:

    def __init__(self, fixed: dict[str, np.ndarray] | None = None):
        self.fixed = fixed or {}

    def __call__(self, texts: list[str]) -> np.ndarray:
        return np.array([
            self.fixed.get(text, random_unit_vector(text))
            for text in texts
        ])


def embedder_with_similarity(
    requirement_text: str,
    unit_text: str,
    similarity: float
) -> FakeEmbedder:
    # requirement = e0, unit = s*e0 + sqrt(1-s^2)*e1  ->  cosine = s
    return FakeEmbedder({
        requirement_text: basis(0),
        unit_text: similarity * basis(0)
        + np.sqrt(1 - similarity ** 2) * basis(1)
    })


def make_requirement(
    text: str,
    importance: str = "required",
    keywords: list[str] | None = None
) -> Requirement:
    return Requirement(
        text=text,
        importance=importance,
        category="skill",
        keywords=keywords or []
    )


def make_match(importance: str, status: str) -> RequirementMatch:
    return RequirementMatch(
        requirement=make_requirement("x", importance=importance),
        status=status,
        similarity=0.0,
        matched_keywords=[],
        evidence=None
    )


# ---------- Resume units ----------

def test_resume_units_include_lines_and_chunks():
    units = get_resume_units(RESUME)

    assert SQL_LINE in units
    # The whole short resume fits in one chunk
    assert RESUME in units


def test_resume_units_have_no_duplicates():
    line = "Built a churn prediction model"

    units = get_resume_units(f"{line}\n\n{line}")

    assert units.count(line) == 1


def test_resume_units_exclude_short_lines():
    units = get_resume_units(RESUME)

    assert "Experience" not in units


def test_resume_units_fall_back_when_all_lines_are_short():
    assert get_resume_units("Python") == ["Python"]


# ---------- Keywords ----------

def test_find_keywords_is_case_insensitive():
    assert find_keywords(["sql", "power bi"], RESUME) == ["sql", "power bi"]


def test_find_keywords_uses_word_boundaries():
    resume = "Frontend developer using JavaScript"

    assert find_keywords(["Java"], resume) == []
    assert find_keywords(["JavaScript"], resume) == ["JavaScript"]


def test_find_keywords_handles_special_characters():
    resume = "Languages: C++, Node.js"

    assert find_keywords(["C++", "Node.js"], resume) == ["C++", "Node.js"]


def test_find_keywords_ignores_duplicates_and_blanks():
    assert find_keywords(["SQL", "sql", " "], RESUME) == ["SQL"]


# ---------- Status ----------

@pytest.mark.parametrize(
    "similarity, keywords, matched, expected",
    [
        (HIGH, 0, 0, "met"),        # high similarity
        (LOW, 2, 2, "met"),         # all keywords found
        (MEDIUM, 0, 0, "partial"),  # medium similarity
        (LOW, 2, 1, "partial"),     # some keywords found
        (LOW, 2, 0, "missing"),
        (LOW, 0, 0, "missing"),
    ]
)
def test_decide_status(similarity, keywords, matched, expected):
    assert decide_status(similarity, keywords, matched) == expected


# ---------- Score ----------

def test_score_all_met_is_100():
    matches = [make_match("required", "met"), make_match("preferred", "met")]

    assert calculate_score(matches) == 100


def test_score_all_missing_is_0():
    matches = [make_match("required", "missing")]

    assert calculate_score(matches) == 0


def test_score_weights_required_over_preferred():
    # required met (2 x 1) + preferred missing (1 x 0) = 2 / 3
    matches = [
        make_match("required", "met"),
        make_match("preferred", "missing")
    ]

    assert calculate_score(matches) == 67


def test_score_counts_partial_as_half():
    # required partial (2 x 0.5) + required missing (2 x 0) = 1 / 4
    matches = [
        make_match("required", "partial"),
        make_match("required", "missing")
    ]

    assert calculate_score(matches) == 25


def test_score_empty_is_0():
    assert calculate_score([]) == 0


# ---------- match_requirements ----------

def test_keyword_match_is_met_with_line_evidence():
    requirement = make_requirement("Strong SQL skills", keywords=["SQL"])

    result = match_requirements([requirement], RESUME, FakeEmbedder())
    match = result.matches[0]

    assert match.status == "met"
    assert match.matched_keywords == ["SQL"]
    assert match.evidence == SQL_LINE
    assert result.score == 100


def test_some_keywords_found_is_partial():
    requirement = make_requirement(
        "SQL and Tableau",
        keywords=["SQL", "Tableau"]
    )

    match = match_requirements([requirement], RESUME, FakeEmbedder()).matches[0]

    assert match.status == "partial"
    assert match.matched_keywords == ["SQL"]


def test_high_similarity_is_met_with_unit_evidence():
    text = "Experience querying relational databases"
    embedder = embedder_with_similarity(text, SQL_LINE, HIGH)

    match = match_requirements(
        [make_requirement(text)], RESUME, embedder
    ).matches[0]

    assert match.status == "met"
    assert match.similarity == pytest.approx(HIGH, abs=0.001)
    assert match.evidence == SQL_LINE


def test_medium_similarity_is_partial():
    text = "Experience querying relational databases"
    embedder = embedder_with_similarity(text, SQL_LINE, MEDIUM)

    match = match_requirements(
        [make_requirement(text)], RESUME, embedder
    ).matches[0]

    assert match.status == "partial"
    assert match.evidence == SQL_LINE


def test_unrelated_requirement_is_missing_without_evidence():
    requirement = make_requirement(
        "Kubernetes cluster administration",
        keywords=["Kubernetes"]
    )

    match = match_requirements([requirement], RESUME, FakeEmbedder()).matches[0]

    assert match.status == "missing"
    assert match.evidence is None


def test_match_keeps_requirement_order():
    requirements = [
        make_requirement("Kubernetes", keywords=["Kubernetes"]),
        make_requirement("SQL", keywords=["SQL"])
    ]

    result = match_requirements(requirements, RESUME, FakeEmbedder())

    assert [m.requirement.text for m in result.matches] == ["Kubernetes", "SQL"]
    assert [m.status for m in result.matches] == ["missing", "met"]
    assert result.score == 50


def test_match_rejects_empty_inputs():
    with pytest.raises(ValueError):
        match_requirements([], RESUME, FakeEmbedder())

    with pytest.raises(ValueError):
        match_requirements([make_requirement("SQL")], "   ", FakeEmbedder())


# ---------- Real model (slow) ----------

@pytest.mark.slow
def test_real_model_finds_related_requirement():
    # No keywords: this checks the semantic path only.
    requirement = make_requirement("Strong SQL skills")

    match = match_requirements([requirement], RESUME).matches[0]

    assert match.status in {"met", "partial"}
    # Evidence must be real content, not a section header
    assert match.evidence not in SECTION_HEADERS
    assert len(match.evidence.split()) >= 3


@pytest.mark.slow
def test_real_model_rejects_unrelated_requirement():
    requirement = make_requirement("Kubernetes cluster administration")

    match = match_requirements([requirement], RESUME).matches[0]

    assert match.status == "missing"


ARABIC_RESUME = (
    "الخبرات\n"
    "محللة بيانات في شركة XYZ (2022-2024)\n"
    "بناء لوحات بيانات باستخدام Power BI لفريق المبيعات\n"
    "كتابة استعلامات SQL لتنظيف ودمج بيانات العملاء\n"
    "تقديم تقارير شهرية للإدارة"
)


@pytest.mark.slow
def test_real_model_english_requirement_matches_arabic_resume():
    # Requirements are always in English; the resume may be Arabic
    requirement = make_requirement("Experience querying relational databases")

    match = match_requirements([requirement], ARABIC_RESUME).matches[0]

    assert match.status in {"met", "partial"}
    assert "SQL" in match.evidence


@pytest.mark.slow
def test_real_model_unrelated_requirement_with_arabic_resume():
    requirement = make_requirement("Registered nurse license")

    match = match_requirements([requirement], ARABIC_RESUME).matches[0]

    assert match.status == "missing"


@pytest.mark.slow
def test_real_model_chunks_fit_in_model_input():
    from app.core.config import CHUNK_MAX_WORDS
    from app.services.embeddings import get_model
    from app.services.text_processor import chunk_text

    model = get_model()
    long_arabic = "\n".join(
        ["تطوير لوحات بيانات تفاعلية وتحليل بيانات العملاء باستخدام SQL"] * 20
    )

    for chunk in chunk_text(long_arabic, max_words=CHUNK_MAX_WORDS):
        tokens = model.tokenizer(chunk)["input_ids"]
        assert len(tokens) <= model.max_seq_length

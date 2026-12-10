"""Requirements that accept alternatives, e.g. "Power BI or Tableau"."""

import hashlib
import os

import numpy as np
import pytest
from dotenv import load_dotenv

from app.schemas.matching import Requirement
from app.services import gemini_client
from app.services.ai_feedback import build_requirements_prompt, extract_requirements
from app.services.matching import decide_status, match_requirements


RESUME = (
    "Experience\n"
    "Built dashboards in Power BI for the sales team\n"
    "Wrote SQL queries to clean and join customer data"
)


def orthogonal_embed(texts: list[str]) -> np.ndarray:
    # Random unit vectors seeded by the text: near-zero similarity between
    # different texts, so only the keywords decide the status
    vectors = []
    for text in texts:
        seed = int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)
        vector = np.random.default_rng(seed).normal(size=512)
        vectors.append(vector / np.linalg.norm(vector))
    return np.array(vectors)


def requirement(keywords: list[str], any_keyword: bool) -> Requirement:
    return Requirement(
        text=" or ".join(keywords),
        importance="required",
        category="skill",
        keywords=keywords,
        any_keyword=any_keyword
    )


# ---------- decide_status ----------

@pytest.mark.parametrize(
    "matched, any_keyword, expected",
    [
        (1, True, "met"),        # one alternative is enough
        (2, True, "met"),
        (0, True, "missing"),
        (1, False, "partial"),   # "Power BI and Tableau": both needed
        (2, False, "met"),
    ]
)
def test_decide_status_with_alternatives(matched, any_keyword, expected):
    assert decide_status(0.0, 2, matched, any_keyword=any_keyword) == expected


def test_default_still_needs_all_keywords():
    assert decide_status(0.0, 2, 1) == "partial"


# ---------- match_requirements ----------

def test_power_bi_or_tableau_is_met_with_power_bi():
    result = match_requirements(
        [requirement(["Power BI", "Tableau"], any_keyword=True)],
        RESUME,
        embed_fn=orthogonal_embed
    )

    match = result.matches[0]

    assert match.status == "met"
    assert match.matched_keywords == ["Power BI"]
    assert result.score == 100


def test_power_bi_and_tableau_is_partial_with_power_bi():
    result = match_requirements(
        [requirement(["Power BI", "Tableau"], any_keyword=False)],
        RESUME,
        embed_fn=orthogonal_embed
    )

    assert result.matches[0].status == "partial"


# ---------- Prompt ----------

def test_prompt_explains_alternatives():
    prompt = build_requirements_prompt("Experience with Power BI or Tableau")

    assert '"Tableau and AWS" becomes two items' in prompt
    assert "Do not split alternatives" in prompt
    assert "any_keyword: true" in prompt


def test_schema_sent_to_gemini_has_the_field():
    assert "any_keyword" in Requirement.model_json_schema()["properties"]


# ---------- Real Gemini API (live) ----------

load_dotenv()


@pytest.mark.live
@pytest.mark.skipif(
    not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
    reason="GEMINI_API_KEY is not set"
)
def test_live_alternatives_are_not_split():
    gemini_client.get_client.cache_clear()

    result = extract_requirements(
        "Data Analyst. Requirements: experience with Power BI or Tableau. "
        "Strong SQL and Python."
    )

    bi = [r for r in result if "Power BI" in r.keywords or "Tableau" in r.keywords]

    # One requirement holds both alternatives
    assert len(bi) == 1
    assert {"Power BI", "Tableau"} <= set(bi[0].keywords)
    assert bi[0].any_keyword is True

    # "SQL and Python" is still split into two
    assert any(r.keywords == ["SQL"] for r in result)
    assert any(r.keywords == ["Python"] for r in result)

from typing import Literal

from pydantic import BaseModel, Field


Importance = Literal["required", "preferred"]

Category = Literal[
    "skill",
    "experience",
    "education",
    "certification",
    "other"
]

MatchStatus = Literal["met", "partial", "missing"]


class Requirement(BaseModel):
    text: str
    importance: Importance
    category: Category
    keywords: list[str] = Field(default_factory=list)
    any_keyword: bool = Field(
        default=False,
        description=(
            "true when the job accepts any one of the keywords as an "
            "alternative, e.g. 'Power BI or Tableau'"
        )
    )


class RequirementMatch(BaseModel):
    requirement: Requirement
    status: MatchStatus
    similarity: float
    matched_keywords: list[str]
    evidence: str | None


class MatchResult(BaseModel):
    score: int = Field(ge=0, le=100)
    matches: list[RequirementMatch]

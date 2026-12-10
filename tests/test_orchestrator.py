import hashlib
import json
from types import SimpleNamespace

import numpy as np
import pymupdf
import pytest

from app.core.exceptions import AIServiceError, InvalidURLError
from app.orchestrator import run_analysis
from app.schemas.inputs import AnalysisInput, JobInput, ResumeInput
from app.schemas.outputs import AnalysisResult


RESUME_TEXT = (
    "Data Analyst at XYZ Company (2022-2024)\n"
    "Wrote SQL queries to clean and join customer data"
)

JOB_TEXT = "Hiring a Data Analyst. Required: SQL. Nice to have: Tableau."


def make_pdf(text: str) -> bytes:

    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((50, 50), text)
        return document.tobytes()


def fake_embed(texts: list[str]) -> np.ndarray:
    # Near-orthogonal vectors: matching relies on keywords only.
    vectors = []

    for text in texts:
        seed = int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)
        vector = np.random.default_rng(seed).normal(size=256)
        vectors.append(vector / np.linalg.norm(vector))

    return np.array(vectors)


class RoutingClient:
    """Fake Gemini client that answers according to the kind of prompt.

    The structuring and requirement calls run in parallel, so replies
    are chosen by content, not by order. A missing reply is an error.
    """

    PROMPTS = {
        "structure": "Organize the resume",
        "requirements": "Extract the concrete requirements",
        "feedback": "Review the resume against the job",
    }

    def __init__(self, **replies: str):
        self.replies = replies
        self.calls = []
        self.interactions = self

    def create(self, **kwargs):
        kind = next(name for name, start in self.PROMPTS.items()
                    if kwargs["input"].startswith(start))
        self.calls.append(kind)
        return SimpleNamespace(output_text=self.replies.get(kind, "not json"))


STRUCTURE_REPLY = json.dumps({
    "name": "Data Analyst at XYZ Company (2022-2024)",
    "sections": [{"heading": "Experience", "kind": "entries", "entries": [{
        "bullets": ["Wrote SQL queries to clean and join customer data"]
    }]}]
})

REQUIREMENTS_REPLY = json.dumps({
    "requirements": [
        {"text": "SQL", "importance": "required",
         "category": "skill", "keywords": ["SQL"]},
        {"text": "Tableau", "importance": "preferred",
         "category": "skill", "keywords": ["Tableau"]}
    ]
})


def feedback_reply(improvements: list[dict]) -> str:
    return json.dumps({
        "summary": "Solid SQL background.",
        "strengths": ["SQL"],
        "gaps": ["Tableau"],
        "recommendations": ["Learn Tableau basics"],
        "resume_improvements": improvements
    })


def make_input(job_type: str = "text", job_content=JOB_TEXT) -> AnalysisInput:
    return AnalysisInput(
        resume=ResumeInput(file_type="pdf", content=make_pdf(RESUME_TEXT)),
        job=JobInput(job_type=job_type, content=job_content)
    )


def full_client(improvements: list[dict] | None = None) -> RoutingClient:
    return RoutingClient(
        structure=STRUCTURE_REPLY,
        requirements=REQUIREMENTS_REPLY,
        feedback=feedback_reply(improvements or [])
    )


def test_run_analysis_full_pipeline():
    client = full_client()

    result = run_analysis(make_input(), client=client, embed_fn=fake_embed)

    assert isinstance(result, AnalysisResult)

    statuses = {m.requirement.text: m.status for m in result.match.matches}

    assert statuses == {"SQL": "met", "Tableau": "missing"}
    # required met (2) + preferred missing (0) out of 3
    assert result.match.score == 67
    assert result.feedback.summary == "Solid SQL background."
    assert result.tailored_resume.name == "Data Analyst at XYZ Company (2022-2024)"

    # Three Gemini calls; feedback comes last
    assert sorted(client.calls[:2]) == ["requirements", "structure"]
    assert client.calls[2] == "feedback"


def test_improvements_are_applied_to_the_preview():
    client = full_client([
        {"original": "Wrote SQL queries to clean and join customer data",
         "suggested": "Wrote 20+ SQL queries to clean and join customer data",
         "reason": "r"},
        # Points at the name: not applied, so not shown either
        {"original": "Data Analyst at XYZ Company (2022-2024)",
         "suggested": "Senior Data Analyst at XYZ Company",
         "reason": "r"},
    ])

    result = run_analysis(make_input(), client=client, embed_fn=fake_embed)

    bullets = result.tailored_resume.sections[0].entries[0].bullets

    assert bullets == ["Wrote 20+ SQL queries to clean and join customer data"]
    assert len(result.feedback.resume_improvements) == 1
    assert result.feedback.resume_improvements[0].estimated_numbers == ["20"]


def test_structuring_failure_uses_simple_layout():
    client = full_client()
    client.replies["structure"] = "not json"

    result = run_analysis(make_input(), client=client, embed_fn=fake_embed)

    assert result.tailored_resume.name == "Data Analyst at XYZ Company (2022-2024)"
    assert result.match.score == 67


def test_run_analysis_stops_before_gemini_for_invalid_input():
    client = full_client()

    with pytest.raises(InvalidURLError):
        run_analysis(
            make_input(job_type="url", job_content="http://127.0.0.1/admin"),
            client=client,
            embed_fn=fake_embed
        )

    assert client.calls == []


def test_run_analysis_propagates_ai_errors():
    client = full_client()
    client.replies["requirements"] = "not json"

    with pytest.raises(AIServiceError):
        run_analysis(make_input(), client=client, embed_fn=fake_embed)

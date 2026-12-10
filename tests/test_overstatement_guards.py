"""Guards that stop the AI from overstating the candidate's experience."""

import json
from types import SimpleNamespace

import pytest

from app.schemas.outputs import FeedbackDraft, ImprovementDraft
from app.schemas.resume import ResumeEntry, ResumeSection, StructuredResume
from app.services.ai_feedback import (
    apply_fact_guards,
    overstates_role,
    remove_unsupported_words
)
from app.services.resume_structurer import (
    STRUCTURE_TEMPERATURE,
    drop_repeated_fields,
    structure_with_ai
)


# ---------- remove_unsupported_words ----------

@pytest.mark.parametrize(
    "original, suggested, expected",
    [
        ("Made weekly reports using Excel",
         "Created weekly reports utilizing advanced Excel to deliver "
         "actionable insights.",
         "Created weekly reports utilizing Excel to deliver insights."),
        ("Wrote queries",
         "Wrote complex PostgreSQL queries, providing critical insights.",
         "Wrote PostgreSQL queries, providing insights."),
        ("Did some analysis on churn",
         "Performed an extensive analysis of churn.",
         "Performed an analysis of churn."),
        ("Did an review of reports",
         "Performed an expert review of reports.",
         "Performed a review of reports."),
        # Kept when the original already says it
        ("Used advanced Excel formulas",
         "Used advanced Excel formulas to automate reports.",
         "Used advanced Excel formulas to automate reports."),
        # Arabic
        ("كتابة استعلامات SQL",
         "كتابة استعلامات SQL معقدة لتحليل بيانات العملاء",
         "كتابة استعلامات SQL لتحليل بيانات العملاء"),
    ]
)
def test_unsupported_words_are_removed(original, suggested, expected):
    assert remove_unsupported_words(original, suggested) == expected


def test_words_inside_other_words_are_not_touched():
    # "criticality" and "highlighted" contain "critical" and "highly"
    text = "Highlighted the criticality of data quality."

    assert remove_unsupported_words("x", text) == text


# ---------- overstates_role ----------

@pytest.mark.parametrize(
    "original, suggested, expected",
    [
        ("Helped with moving reports to Power BI",
         "Built and deployed Power BI dashboards", True),
        ("Assisted the team with the data migration",
         "Led the data migration", True),
        ("Supported the manager with weekly reports",
         "Managed weekly reporting", True),
        ("ساعدت في نقل التقارير إلى Power BI",
         "قدت مشروع نقل التقارير إلى Power BI", True),
        # Same level of ownership: allowed
        ("Helped with moving reports to Power BI",
         "Assisted in migrating reports to Power BI dashboards", False),
        # The original did not start with a supporting verb
        ("Made weekly reports in Excel",
         "Developed weekly Excel reports", False),
        # The leading verb was already in the original
        ("Helped build the first dashboard",
         "Helped build the first Power BI dashboard", False),
    ]
)
def test_overstates_role(original, suggested, expected):
    assert overstates_role(original, suggested) is expected


# ---------- apply_fact_guards ----------

def test_guards_drop_overstated_and_clean_inflated_lines():
    resume = (
        "• Helped with moving reports from Excel to Power BI dashboards.\n"
        "• Made weekly reports using Excel.\n"
        "• Talked with stakeholders about reports."
    )

    draft = FeedbackDraft(
        summary="s", strengths=[], gaps=[], recommendations=[],
        resume_improvements=[
            ImprovementDraft(
                original="Helped with moving reports from Excel to Power BI "
                         "dashboards.",
                suggested="Built and deployed Power BI dashboards.",
                reason="r"),
            ImprovementDraft(
                original="Made weekly reports using Excel.",
                suggested="Built weekly reports using advanced Excel.",
                reason="r"),
            # Only an inflation word added: nothing left to change
            ImprovementDraft(
                original="Talked with stakeholders about reports.",
                suggested="Talked with stakeholders about strategic reports.",
                reason="r"),
        ]
    )

    feedback = apply_fact_guards(draft, resume)

    assert [item.suggested for item in feedback.resume_improvements] == [
        "Built weekly reports using Excel."
    ]


# ---------- Structuring ----------

def test_repeated_fields_are_cleared_in_projects_only():
    resume = StructuredResume(name="Sara", sections=[
        ResumeSection(heading="Projects", kind="entries", entries=[
            ResumeEntry(
                title="Graduation project",
                organization="university study rooms using PHP and MySQL",
                bullets=["a website for booking university study rooms "
                         "using PHP and MySQL"]),
        ]),
        ResumeSection(heading="Experience", kind="entries", entries=[
            ResumeEntry(title="Analyst", organization="XYZ Company",
                        dates="2022 – Present",
                        bullets=["Led the XYZ Company data migration"]),
        ]),
    ])

    cleaned = drop_repeated_fields(resume)

    assert cleaned.sections[0].entries[0].organization == ""
    assert cleaned.sections[0].entries[0].title == "Graduation project"
    # A job (with dates) keeps its company even if a bullet mentions it
    assert cleaned.sections[1].entries[0].organization == "XYZ Company"


def test_structuring_uses_zero_temperature():
    calls = []

    class Client:
        interactions = None

        def __init__(self):
            self.interactions = self

        def create(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(output_text=json.dumps(
                {"name": "Sara Ahmed", "sections": []}
            ))

    structure_with_ai("Sara Ahmed", client=Client())

    assert STRUCTURE_TEMPERATURE == 0.0
    assert calls[0]["generation_config"] == {"temperature": 0.0}

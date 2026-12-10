import json
from types import SimpleNamespace

import pytest

from app.services.resume_structurer import (
    sentences_to_bullets,
    StructureRejectedError,
    coverage,
    remove_invented_text,
    resume_to_text,
    structure_from_text,
    structure_resume
)
from app.schemas.resume import ResumeEntry, ResumeSection, StructuredResume
from samples import english_resume


# Text as it comes out of a PDF: one bullet broken across two lines
RAW_RESUME = (
    "Sara Ahmed\n"
    "sara@example.com | Jeddah\n"
    "Experience\n"
    "Data Analyst – XYZ Company 2022 – Present\n"
    "• Built dashboards in Power BI for the sales\n"
    "team and regional managers\n"
    "• Wrote SQL queries to clean customer data\n"
    "Skills\n"
    "Python, SQL, Power BI"
)

GOOD_STRUCTURE = {
    "name": "Sara Ahmed",
    "headline": "",
    "contact": ["sara@example.com", "Jeddah"],
    "sections": [
        {"heading": "Experience", "kind": "entries", "entries": [{
            "title": "Data Analyst", "organization": "XYZ Company",
            "location": "", "dates": "2022 – Present",
            "bullets": [
                "Built dashboards in Power BI for the sales team and "
                "regional managers",
                "Wrote SQL queries to clean customer data"
            ]
        }]},
        {"heading": "Skills", "kind": "list",
         "items": ["Python", "SQL", "Power BI"]}
    ]
}


class FakeClient:

    def __init__(self, reply: str):
        self.reply = reply
        self.calls = []
        self.interactions = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(output_text=self.reply)


def with_changes(**changes) -> dict:
    structure = json.loads(json.dumps(GOOD_STRUCTURE))
    structure.update(changes)
    return structure


# ---------- resume_to_text ----------

def test_resume_to_text_has_one_line_per_bullet():
    text = resume_to_text(StructuredResume.model_validate(GOOD_STRUCTURE))

    assert text.split("\n") == [
        "Sara Ahmed",
        "sara@example.com | Jeddah",
        "Experience",
        "Data Analyst | XYZ Company | 2022 – Present",
        "• Built dashboards in Power BI for the sales team and regional managers",
        "• Wrote SQL queries to clean customer data",
        "Skills",
        "Python, SQL, Power BI",
    ]


# ---------- With Gemini ----------

def test_good_structure_is_used():
    client = FakeClient(json.dumps(GOOD_STRUCTURE))

    resume = structure_resume(RAW_RESUME, client=client)

    assert resume == StructuredResume.model_validate(GOOD_STRUCTURE)
    assert "<resume>" in client.calls[0]["input"]


def test_invented_bullet_is_removed():
    structure = with_changes()
    structure["sections"][0]["entries"][0]["bullets"].append(
        "Led a team of 10 engineers"
    )

    resume = structure_resume(RAW_RESUME, client=FakeClient(json.dumps(structure)))

    bullets = resume.sections[0].entries[0].bullets

    assert "Led a team of 10 engineers" not in bullets
    assert len(bullets) == 2


def test_rewritten_text_is_removed():
    resume = remove_invented_text(
        StructuredResume.model_validate(with_changes(
            contact=["sara@example.com", "Riyadh"]     # changed city
        )),
        RAW_RESUME
    )

    assert resume.contact == ["sara@example.com"]


def test_invented_name_rejects_the_structure():
    with pytest.raises(StructureRejectedError):
        remove_invented_text(
            StructuredResume.model_validate(with_changes(name="Dr. Sara")),
            RAW_RESUME
        )


def test_standard_heading_may_be_added():
    structure = with_changes()
    structure["sections"][0]["heading"] = "Summary"      # not in the text

    resume = remove_invented_text(
        StructuredResume.model_validate(structure), RAW_RESUME
    )

    assert resume.sections[0].heading == "Summary"


def test_made_up_heading_drops_its_section():
    structure = with_changes()
    structure["sections"][1]["heading"] = "Superpowers"

    resume = remove_invented_text(
        StructuredResume.model_validate(structure), RAW_RESUME
    )

    assert [s.heading for s in resume.sections] == ["Experience"]


def test_dropped_content_falls_back_to_simple_layout():
    structure = with_changes()
    structure["sections"] = structure["sections"][1:]     # experience lost

    resume = structure_resume(RAW_RESUME, client=FakeClient(json.dumps(structure)))

    # The fallback keeps everything (no AI structure)
    assert "Wrote SQL queries to clean customer data" in resume_to_text(resume)


def test_ai_failure_falls_back_to_simple_layout():
    resume = structure_resume(RAW_RESUME, client=FakeClient("not json"))

    assert resume.name == "Sara Ahmed"
    assert [s.heading for s in resume.sections] == ["Experience", "Skills"]


def test_coverage():
    good = StructuredResume.model_validate(GOOD_STRUCTURE)
    empty = StructuredResume(name="Sara Ahmed")

    assert coverage(RAW_RESUME, good) > 0.9
    assert coverage(RAW_RESUME, empty) < 0.2


def test_arabic_structure_passes_guard():
    raw = "سارة أحمد\nالخبرات\n• بناء لوحات بيانات\nلفريق المبيعات"
    structure = {
        "name": "سارة أحمد",
        "sections": [{"heading": "الخبرات", "kind": "entries", "entries": [
            {"bullets": ["بناء لوحات بيانات لفريق المبيعات"]}
        ]}]
    }

    resume = structure_resume(raw, client=FakeClient(json.dumps(structure)))

    assert resume.sections[0].entries[0].bullets == [
        "بناء لوحات بيانات لفريق المبيعات"
    ]


# ---------- Without Gemini ----------

def test_fallback_structure():
    resume = structure_from_text(RAW_RESUME)

    assert resume.name == "Sara Ahmed"
    assert resume.contact == ["sara@example.com | Jeddah"]

    experience, skills = resume.sections

    assert experience.kind == "entries"
    assert experience.entries[0].title == "Data Analyst – XYZ Company 2022 – Present"
    # The broken line is joined back to its bullet
    assert experience.entries[0].bullets == [
        "Built dashboards in Power BI for the sales team and regional managers",
        "Wrote SQL queries to clean customer data",
    ]
    assert skills.kind == "list"
    assert skills.items == ["Python", "SQL", "Power BI"]


def test_fallback_summary_and_long_intro():
    resume = structure_from_text(
        "Sara Ahmed\n"
        "Analyst with three years of experience building reports for teams\n"
        "Summary\n"
        "Detail oriented."
    )

    assert resume.contact == []
    assert resume.sections[0].text.startswith("Analyst with three years")
    assert resume.sections[1].text == "Detail oriented."


def test_fallback_without_headings_keeps_everything():
    resume = structure_from_text("Sara\nLine one here\n• A bullet")

    assert resume.sections[0].heading == ""
    assert "A bullet" in resume_to_text(resume)


def test_sample_resume_round_trip_keeps_all_words():
    resume = english_resume()

    assert coverage(resume_to_text(resume), resume) == 1.0


# ---------- sentences_to_bullets ----------

def test_long_title_only_entries_become_one_list():
    resume = StructuredResume(name="Sara", sections=[
        ResumeSection(heading="Projects", kind="entries", entries=[
            ResumeEntry(title="Graduation project: a website for booking "
                              "university study rooms using PHP"),
            ResumeEntry(title="Personal project: analyzed a public dataset "
                              "about car prices using Python"),
        ])
    ])

    entries = sentences_to_bullets(resume).sections[0].entries

    assert len(entries) == 1
    assert entries[0].title == ""
    assert entries[0].bullets[1].startswith("Personal project")


def test_real_titles_are_kept():
    resume = StructuredResume(name="Sara", sections=[
        ResumeSection(heading="Education", kind="entries", entries=[
            ResumeEntry(title="B.Sc. in Management Information Systems"),
            ResumeEntry(title="Data Analyst at a very large retail company "
                              "in the city", dates="2022"),
        ])
    ])

    assert sentences_to_bullets(resume) == resume

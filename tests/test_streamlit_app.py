"""Headless tests of the Streamlit page using Streamlit's AppTest."""

import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
APP_FILE = str(FRONTEND / "streamlit_app.py")

# The app imports "api_client" as a sibling module, like `streamlit run` does
sys.path.insert(0, str(FRONTEND))

import api_client  # noqa: E402


TAILORED_RESUME = {
    "name": "Sara Ahmed",
    "headline": "",
    "contact": ["sara@example.com"],
    "sections": [
        {"heading": "Experience", "kind": "entries", "text": "", "items": [],
         "entries": [{
             "title": "Data Analyst", "organization": "XYZ", "location": "",
             "dates": "2022 – Present",
             "bullets": ["Built 5+ Power BI dashboards <script>x</script>",
                         "Wrote SQL queries"]
         }]},
        {"heading": "Skills", "kind": "list", "text": "", "entries": [],
         "items": ["SQL", "Power BI"]}
    ]
}

RESULT = {
    "tailored_resume": TAILORED_RESUME,
    "match": {
        "score": 80,
        "matches": [
            {
                "requirement": {"text": "SQL", "importance": "required",
                                "category": "skill", "keywords": ["SQL"]},
                "status": "met",
                "similarity": 0.64,
                "matched_keywords": ["SQL"],
                "evidence": "Wrote SQL queries"
            },
            {
                "requirement": {"text": "AWS", "importance": "preferred",
                                "category": "skill", "keywords": ["AWS"]},
                "status": "missing",
                "similarity": 0.3,
                "matched_keywords": [],
                "evidence": None
            }
        ]
    },
    "feedback": {
        "summary": "توافق قوي مع الوظيفة",
        "strengths": ["خبرة في SQL"],
        "gaps": ["لا توجد خبرة في AWS"],
        "recommendations": ["تعلم أساسيات AWS"],
        "resume_improvements": [
            {
                "original": "Built dashboards in Power BI",
                "suggested": "Built 5+ Power BI dashboards <script>x</script>",
                "reason": "يوضح حجم العمل",
                "estimated_numbers": ["5"]
            }
        ]
    }
}


def app_with_result() -> AppTest:
    app = AppTest.from_file(APP_FILE, default_timeout=30)
    app.session_state["result"] = RESULT
    return app.run()


def all_markdown(app: AppTest) -> str:
    return "\n".join(element.value for element in app.markdown)


# ---------- Empty page ----------

def test_page_loads_with_all_job_methods():
    app = AppTest.from_file(APP_FILE, default_timeout=30).run()

    assert not app.exception
    assert app.title[0].value == "AI Resume Reviewer"
    assert "Google Gemini" in app.info[0].value
    assert app.radio[0].options == [
        "Paste text", "Job link", "Screenshot", "Document"
    ]


def test_only_the_selected_job_field_is_shown():
    app = AppTest.from_file(APP_FILE, default_timeout=30).run()

    assert len(app.text_area) == 1          # "Paste text" is the default
    assert len(app.text_input) == 0

    app.radio[0].set_value("Job link").run()

    assert len(app.text_area) == 0
    assert len(app.text_input) == 1


def test_analyze_without_inputs_shows_errors():
    app = AppTest.from_file(APP_FILE, default_timeout=30).run()

    app.button[0].click().run()

    assert app.error[0].value == "Please upload your resume."


# ---------- Results ----------

def test_results_show_score_and_requirements():
    app = app_with_result()

    assert not app.exception
    assert app.metric[0].value == "80 / 100"

    table = app.dataframe[0].value

    assert list(table["Requirement"]) == ["SQL", "AWS"]
    assert list(table["Status"]) == ["✅ met", "❌ missing"]
    assert list(table["Evidence from your resume"]) == ["Wrote SQL queries", "—"]


def test_arabic_feedback_is_right_to_left():
    markdown = all_markdown(app_with_result())

    assert '<div dir="rtl"' in markdown
    assert "توافق قوي مع الوظيفة" in markdown
    assert "لا توجد خبرة في AWS" in markdown


def test_estimated_numbers_are_highlighted_and_html_is_escaped():
    app = app_with_result()
    markdown = all_markdown(app)

    assert "<mark>5 ⚠️</mark>+" in markdown
    assert "<script>" not in markdown          # AI text cannot inject HTML
    assert "&lt;script&gt;" in markdown
    assert "Estimated by AI" in app.warning[0].value


def test_preview_shows_tailored_resume_with_changes_highlighted():
    markdown = all_markdown(app_with_result())

    assert "Sara Ahmed" in markdown
    assert "EXPERIENCE" in markdown
    assert "2022 – Present" in markdown
    assert "SQL, Power BI" in markdown
    # The changed bullet is highlighted, the unchanged one is not
    assert ('background: #e6f4ea; border-radius: 3px; padding: 0 2px">'
            "Built 5+ Power BI dashboards &lt;script&gt;") in markdown
    assert "<li>Wrote SQL queries</li>" in markdown


# ---------- Approve / Reject ----------

def test_approve_generates_both_files(monkeypatch):
    calls = []

    def fake_generate(self, resume, file_format):
        assert resume == TAILORED_RESUME          # exactly what was previewed
        calls.append(file_format)
        return b"file-" + file_format.encode()

    monkeypatch.setattr(api_client.ApiClient, "generate_resume", fake_generate)

    app = app_with_result()
    approve = next(b for b in app.button if "Approve" in b.label)
    approve.click().run()

    assert calls == ["docx", "pdf"]
    assert app.session_state["decision"] == "approved"
    assert "ready" in app.success[0].value


def test_reject_generates_nothing(monkeypatch):

    def fail(*args, **kwargs):
        raise AssertionError("must not be called")

    monkeypatch.setattr(api_client.ApiClient, "generate_resume", fail)

    app = app_with_result()
    reject = next(b for b in app.button if "Reject" in b.label)
    reject.click().run()

    assert app.session_state["decision"] == "rejected"
    assert any("No file was generated" in info.value for info in app.info)

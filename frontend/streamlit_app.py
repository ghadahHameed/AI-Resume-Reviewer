"""AI Resume Reviewer - Streamlit interface.

Run with:  streamlit run frontend/streamlit_app.py
The FastAPI backend must be running (uvicorn app.main:app).
"""

import html
import re

import streamlit as st

from api_client import ApiClient, BackendError
from resume_preview import preview_html


STATUS_ICONS = {"met": "✅", "partial": "🟡", "missing": "❌"}

JOB_METHODS = ["Paste text", "Job link", "Screenshot", "Document"]

DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


# ---------- Helpers ----------

def reset_results() -> None:
    for key in ("result", "decision", "files"):
        st.session_state.pop(key, None)


def rtl_block(inner_html: str) -> None:
    # Feedback is in Arabic: show it right-to-left.
    st.markdown(
        f'<div dir="rtl" style="text-align: right">{inner_html}</div>',
        unsafe_allow_html=True
    )


def rtl_list(title: str, items: list[str]) -> None:
    if not items:
        return

    list_items = "".join(f"<li>{html.escape(item)}</li>" for item in items)
    rtl_block(f"<h4>{html.escape(title)}</h4><ul>{list_items}</ul>")


def highlight_numbers(text: str, numbers: list[str]) -> str:
    """Escape the text, then mark AI-estimated numbers with a warning."""

    escaped = html.escape(text)

    for number in numbers:
        pattern = r"(?<![\d.,])" + re.escape(number) + r"(?![\d])"
        escaped = re.sub(
            pattern,
            lambda m: f"<mark>{m.group(0)} ⚠️</mark>",
            escaped
        )

    return escaped


def get_job_input() -> dict | None:
    """Show only the field for the chosen method and return its value."""

    method = st.radio(
        "2. How do you want to add the job description?",
        JOB_METHODS,
        horizontal=True,
        on_change=reset_results
    )

    if method == "Paste text":
        text = st.text_area("Job description", height=220)
        return {"job_text": text} if text.strip() else None

    if method == "Job link":
        url = st.text_input("Job posting URL", placeholder="https://...")
        st.caption(
            "Some sites (for example LinkedIn) require a login and may not "
            "work. If that happens, paste the text or upload a screenshot."
        )
        return {"job_url": url.strip()} if url.strip() else None

    if method == "Screenshot":
        image = st.file_uploader(
            "Screenshot of the job post",
            type=["png", "jpg", "jpeg"],
            key="job_image"
        )
        return {"job_file": (image.name, image.getvalue())} if image else None

    document = st.file_uploader(
        "Job description document",
        type=["pdf", "docx"],
        key="job_document"
    )
    return {"job_file": (document.name, document.getvalue())} if document else None


# ---------- Result sections ----------

def show_score(match: dict) -> None:
    st.metric("Match score", f"{match['score']} / 100")
    st.caption(
        "A relevance score based on this job's requirements. "
        "It is not an ATS score or a hiring probability."
    )


def show_requirements(match: dict) -> None:
    st.subheader("Requirements")

    rows = [
        {
            "Status": f"{STATUS_ICONS[m['status']]} {m['status']}",
            "Requirement": m["requirement"]["text"],
            "Importance": m["requirement"]["importance"],
            "Evidence from your resume": m["evidence"] or "—",
        }
        for m in match["matches"]
    ]

    st.dataframe(rows, hide_index=True, width="stretch")


def show_feedback(feedback: dict) -> None:
    st.subheader("Feedback")

    rtl_block(
        f"<h4>الملخص</h4><p>{html.escape(feedback['summary'])}</p>"
    )
    rtl_list("نقاط القوة", feedback["strengths"])
    rtl_list("النواقص", feedback["gaps"])
    rtl_list("التوصيات", feedback["recommendations"])


def show_improvements(improvements: list[dict]) -> None:
    st.subheader("Suggested improvements")

    if not improvements:
        st.info("No changes are needed for this job.")
        return

    for index, item in enumerate(improvements, start=1):

        with st.container(border=True):

            before = html.escape(item["original"])
            after = highlight_numbers(item["suggested"], item["estimated_numbers"])

            st.markdown(
                f'<p dir="auto"><b>Before:</b> {before}</p>'
                f'<p dir="auto"><b>After:</b> {after}</p>',
                unsafe_allow_html=True
            )

            rtl_block(f"<small>{html.escape(item['reason'])}</small>")

            if item["estimated_numbers"]:
                st.warning(
                    "⚠️ Estimated by AI. Not from your resume. "
                    "Make sure this number is accurate before you use it."
                )


def show_preview(result: dict) -> None:
    st.subheader("Preview of your tailored resume")
    st.caption("Highlighted lines are the AI's changes. "
               "The downloaded file uses a clean ATS-friendly layout.")

    with st.container(border=True):
        st.markdown(
            preview_html(result["tailored_resume"],
                         result["feedback"]["resume_improvements"]),
            unsafe_allow_html=True
        )


def show_decision(client: ApiClient, result: dict) -> None:
    st.subheader("Your decision")

    decision = st.session_state.get("decision")

    if decision is None:
        st.write(
            "Approve to download the resume shown in the preview, "
            "in an ATS-friendly format."
        )

        approve, reject = st.columns(2)

        if approve.button("✅ Approve changes", type="primary", width="stretch"):
            try:
                with st.spinner("Building your resume..."):
                    st.session_state["files"] = {
                        file_format: client.generate_resume(
                            result["tailored_resume"], file_format
                        )
                        for file_format in ("docx", "pdf")
                    }
                st.session_state["decision"] = "approved"
            except BackendError as e:
                st.error(str(e))
            st.rerun()

        if reject.button("❌ Reject", width="stretch"):
            st.session_state["decision"] = "rejected"
            st.rerun()

    elif decision == "approved":
        files = st.session_state["files"]

        st.success("Your tailored resume is ready.")

        st.download_button(
            "⬇ Download DOCX (recommended for ATS)",
            data=files["docx"],
            file_name="tailored_resume.docx",
            mime=DOCX_MIME,
            type="primary"
        )
        st.download_button(
            "⬇ Download PDF",
            data=files["pdf"],
            file_name="tailored_resume.pdf",
            mime="application/pdf"
        )

    else:
        st.info("Changes rejected. No file was generated.")


# ---------- Page ----------

def main() -> None:

    st.set_page_config(page_title="AI Resume Reviewer", page_icon="📄")

    st.title("AI Resume Reviewer")
    st.info(
        "Your resume is sent to Google Gemini for analysis. "
        "Nothing is stored: your data is discarded after the analysis."
    )

    client = ApiClient()

    resume = st.file_uploader(
        "1. Upload your resume (PDF or DOCX)",
        type=["pdf", "docx"],
        key="resume",
        on_change=reset_results
    )

    job_input = get_job_input()

    if st.button("Analyze Resume", type="primary"):

        reset_results()

        if resume is None:
            st.error("Please upload your resume.")
        elif job_input is None:
            st.error("Please add the job description.")
        else:
            try:
                with st.spinner("Analyzing your resume. This can take up to a minute..."):
                    st.session_state["result"] = client.analyze(
                        resume.name, resume.getvalue(), **job_input
                    )
            except BackendError as e:
                st.error(str(e))

    result = st.session_state.get("result")

    if result:
        st.divider()
        show_score(result["match"])
        show_requirements(result["match"])
        show_feedback(result["feedback"])
        show_improvements(result["feedback"]["resume_improvements"])
        show_preview(result)
        show_decision(client, result)


main()

from concurrent.futures import ThreadPoolExecutor

from google import genai

from app.schemas.inputs import AnalysisInput
from app.schemas.outputs import AnalysisResult
from app.services.ai_feedback import extract_requirements, generate_feedback
from app.services.dispatcher import process_inputs
from app.services.embeddings import embed
from app.services.matching import EmbedFunction, match_requirements
from app.services.resume_structurer import resume_to_text, structure_resume
from app.services.resume_tailor import apply_improvements, prioritize_skills


def run_analysis(
    data: AnalysisInput,
    client: genai.Client | None = None,
    embed_fn: EmbedFunction = embed
) -> AnalysisResult:

    # Stage 2: bytes / raw text -> clean text
    processed = process_inputs(data)

    # Stage 3: two independent Gemini calls, run at the same time:
    # resume -> sections, and job text -> requirements.
    with ThreadPoolExecutor(max_workers=2) as pool:
        structure_job = pool.submit(
            structure_resume, processed.resume_text, client
        )
        requirements_job = pool.submit(
            extract_requirements, processed.job_text, client
        )

        resume = structure_job.result()
        requirements = requirements_job.result()

    # Whole sentences, one per line (no lines broken by the PDF layout)
    resume_text = resume_to_text(resume)

    match = match_requirements(requirements, resume_text, embed_fn=embed_fn)

    # Stage 4: feedback grounded in the match results (Gemini)
    feedback = generate_feedback(
        resume_text,
        processed.job_text,
        match,
        client=client
    )

    # Stage 5: the tailored resume to preview. Only improvements that
    # really apply are kept, so the preview matches the list shown.
    tailored, applied = apply_improvements(
        resume, feedback.resume_improvements
    )

    matched_keywords = [
        keyword
        for item in match.matches if item.status != "missing"
        for keyword in item.matched_keywords
    ]

    return AnalysisResult(
        match=match,
        feedback=feedback.model_copy(update={"resume_improvements": applied}),
        tailored_resume=prioritize_skills(tailored, matched_keywords)
    )

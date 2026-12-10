MAX_RESUME_SIZE = 5 * 1024 * 1024
MAX_JOB_FILE_SIZE = 10 * 1024 * 1024

ALLOWED_RESUME_EXTENSIONS = {"pdf", "docx"}

EXTENSION_TO_JOB_TYPE = {
    "pdf": "pdf",
    "docx": "docx",
    "png": "image",
    "jpg": "image",
    "jpeg": "image"
}

ALLOWED_JOB_EXTENSIONS = set(EXTENSION_TO_JOB_TYPE.keys())

# A DOCX file is a zip archive. Reject archives that expand beyond this
# size, to protect the server from "zip bombs".
MAX_DOCX_UNCOMPRESSED_SIZE = 50 * 1024 * 1024


# ---------- URL fetching (SSRF protection) ----------

URL_ALLOWED_PORTS = {80, 443}
URL_MAX_REDIRECTS = 3
URL_TIMEOUT_SECONDS = 10
URL_MAX_RESPONSE_SIZE = 2 * 1024 * 1024
URL_ALLOWED_CONTENT_TYPES = {"text/html", "application/xhtml+xml", "text/plain"}

# Pages with less text than this are treated as unreadable
# (login walls, JavaScript-only pages).
URL_MIN_JOB_WORDS = 30


# ---------- Matching ----------
# Initial values. Thresholds must be calibrated against real examples.

# Multilingual (Arabic + English). Requirements are always extracted in
# English, because this model separates related/unrelated requirements
# well only when the requirement is in English (resume can be either).
EMBEDDING_MODEL_NAME = (
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)

# The model reads at most 128 tokens; Arabic words use more tokens than
# English ones, so resume chunks are kept short.
CHUNK_MAX_WORDS = 60

# Calibrated on synthetic Arabic and English resumes, English requirements:
# related 0.41-0.72, unrelated 0.08-0.35.
MATCH_MET_THRESHOLD = 0.55
MATCH_PARTIAL_THRESHOLD = 0.40

# Resume lines shorter than this (e.g. section headers like "Skills")
# are not used as matching units; they stay inside the chunks.
MIN_UNIT_WORDS = 3

IMPORTANCE_WEIGHTS = {
    "required": 2.0,
    "preferred": 1.0
}

STATUS_VALUES = {
    "met": 1.0,
    "partial": 0.5,
    "missing": 0.0
}


# ---------- Gemini ----------
# The model can be overridden with the GEMINI_MODEL environment variable.

GEMINI_MODEL_DEFAULT = "gemini-3.5-flash-lite"
GEMINI_TEMPERATURE = 0.2
GEMINI_TIMEOUT_SECONDS = 60

# Language of the feedback (summary, strengths, gaps, recommendations,
# reasons). Suggested resume lines always keep their original language.
# Kept as one setting so it can later become a user choice.
FEEDBACK_LANGUAGE = "Arabic"

MAX_REQUIREMENTS = 25
MAX_RESUME_IMPROVEMENTS = 15

# Upper bound for the resume content sent back to /generate-resume
MAX_RESUME_TEXT_LENGTH = 100_000

# ---------- Resume structuring ----------
# Share of the original resume's words that must survive structuring;
# below this, the AI structure is rejected and a simple layout is used.
STRUCTURE_MIN_COVERAGE = 0.9
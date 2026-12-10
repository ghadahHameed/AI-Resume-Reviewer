# AI Resume Reviewer

[English](README.md) | [العربية](README.ar.md)

A bilingual AI-powered resume analysis and optimization platform that combines semantic matching, large language models, and evidence-based gap analysis to evaluate resumes against job descriptions and generate tailored, ATS-friendly documents through a human-in-the-loop workflow.

Built with Python, FastAPI, Streamlit, Sentence Transformers, and Google Gemini.

**Project Status:** Functional MVP

## Problem Statement

Many companies filter applications with Applicant Tracking Systems (ATS) before a person reads them. A qualified candidate can be filtered out because the resume uses different terms from the job posting, describes the work vaguely, or uses a layout the ATS can't read. Tailoring a resume by hand for every job takes a long time.

## Solution

AI Resume Reviewer compares your resume with a specific job description and:

- gives you a **match score**, and shows which requirements are met, partial or missing, with the evidence from your resume;
- writes **feedback in Arabic**: summary, strengths, gaps and recommendations;
- **suggests edits** that use the job's own terms for skills you already have, start with strong verbs and state the purpose of the work, without inventing anything;
- after your approval, builds the tailored resume in a clean **ATS-friendly** template, as DOCX or PDF.

> ⚠️ **Note:** The match score represents the estimated alignment between a resume and a specific job description. It is not an official ATS score or a prediction of hiring success.

## Screenshots

All data in these screenshots is fictional.

**The analysis:** match score and requirements table, with the evidence from the resume.

![Analysis](docs/images/ui_analysis.png)

**Before and after:** the same resume after the app tailored it for a Data Analyst job.

![Before and after](docs/images/before_after.png)

## Key Features

- **Four ways to add the job description:** paste the text, a link to the posting, a screenshot, or a PDF/DOCX file.
- **Arabic and English:** for both the resume and the job description. Arabic resumes are laid out right to left.
- **ATS-friendly template:** one column, no tables or images, standard section headings and real selectable text. A typical resume fits on one page.
- **Human-in-the-loop:** Users can review and approve suggested edits before generating the final downloadable document.
- **Factual integrity:** The system is designed to preserve the candidate's original qualifications and minimize unsupported claims.
- **Privacy:** The application does not use a database or intentionally persist resume content. Selected content is sent to the Gemini API for AI processing and is subject to the provider's data-handling policies.
- **Security:** Implements security measures to mitigate prompt injection, SSRF, oversized uploads, and DOCX decompression attacks.

## Tech Stack

| Part | Technology |
|---|---|
| Language | Python |
| Backend API | FastAPI / Uvicorn |
| Data validation | Pydantic |
| Frontend | Streamlit |
| AI: requirements, resume structure, feedback, reading images | Google Gemini via `google-genai` (model `gemini-3.5-flash-lite`) |
| Semantic matching, runs locally | sentence-transformers (model `paraphrase-multilingual-MiniLM-L12-v2`) |
| Reading and generating PDF | PyMuPDF / pymupdf-fonts |
| Reading and generating DOCX | python-docx |
| Reading web pages | BeautifulSoup |
| Tests | pytest |

Exact versions are pinned in [requirements.txt](requirements.txt).

## Requirements

- **Python 3.13**
- **A Gemini API key** (free from [Google AI Studio](https://aistudio.google.com/))
- **About 2 GB of disk space** for the dependencies (mostly PyTorch) and the matching model (about 460 MB, downloaded automatically the first time)
- **An internet connection** for Gemini and the first model download

## Installation & Setup

**1. Get the code**

```bash
git clone https://github.com/ghadahHameed/AI-Resume-Reviewer.git
cd AI-Resume-Reviewer
```

**2. Create a virtual environment and install the dependencies**

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux
pip install -r requirements.txt
```

**3. Set up the environment variables:** copy `.env.example` to `.env` and put your key in it (see the next section).

**4. Start the API** (terminal 1):

```bash
uvicorn app.main:app --reload
```

**5. Start the interface** (terminal 2, with the virtual environment active):

```bash
streamlit run frontend/streamlit_app.py
```

**6.** Open http://localhost:8501.

> The first analysis after starting the server takes longer, because the matching model is downloaded and loaded the first time.

## Environment Variables

Put them in a `.env` file in the project root. `.env` is listed in `.gitignore`, so it is never uploaded. **Never share your key or commit it.**

| Variable | Required | Description |
|---|---|---|
| `GEMINI_API_KEY` | Yes | Your Gemini API key |
| `GEMINI_MODEL` | No | Another Gemini model to use. Default: `gemini-3.5-flash-lite` |
| `BACKEND_URL` | No | The API address used by the interface. Default: `http://127.0.0.1:8000` |

```
GEMINI_API_KEY=your-gemini-api-key-here
```

## How to Use

1. Upload your resume (PDF or DOCX, up to 5 MB).
2. Choose how to add the job description and add it.
3. Press **Analyze Resume** and wait (usually under 30 seconds).
4. Read the score, the requirements table and the feedback.
5. Review the suggested edits and the preview.
6. Press **Approve** and download the resume. DOCX is recommended for ATS. Or press **Reject**.

## API Endpoints

| Endpoint | Purpose |
|---|---|
| `GET /health` | Checks that the server is running |
| `POST /analyze` | Takes the resume and the job description; returns the analysis and the tailored resume |
| `POST /generate-resume` | Builds the DOCX or PDF file after approval |

While the server is running, the interactive API docs are at http://localhost:8000/docs.

## Testing

The project includes **288 automated tests** covering:

- Input validation and text processing.
- Multi-format document parsing.
- Multilingual semantic matching and score calculation.
- Gemini integration and error handling.
- Factual integrity and unsupported claim detection.
- PDF and DOCX generation.
- API and end-to-end pipeline integration.
- Streamlit frontend and human-in-the-loop workflow.
- Security, including SSRF, prompt injection mitigation, and ZIP bomb protection.

**Test distribution:**

| Category | Tests |
|---|---|
| Offline tests | 279 |
| Real matching model tests | 5 |
| Live external service tests | 4 |
| **Total** | **288** |

### Running the tests

```bash
pytest -m "not live"
pytest -m "not live and not slow"
pytest -m live
```

Live tests require a valid Gemini API key.

## Project Structure

```
app/
  api/             # the endpoints and the error-to-HTTP mapping
  core/            # settings, exceptions, validation
  schemas/         # Pydantic models
  services/        # text extraction, matching, Gemini, resume generation
  orchestrator.py  # runs the analysis steps in order
frontend/
  streamlit_app.py # the user interface
  api_client.py    # talks to the API
tests/
docs/images/       # screenshots used in the documentation
README.md          # English documentation
README.ar.md       # Arabic documentation
```

## Known Limitations

- Arabic text inside the generated PDF may be read with some wrong letters when extracted automatically. That's why **DOCX** is recommended when applying through an ATS.
- Links to sites such as LinkedIn and X usually can't be read because they require a login. Paste the text or upload a screenshot instead.
- Text inside Word text boxes is not read.
- Soft skills are harder for the matching model than technical skills.
- The free tier of the Gemini API may use submitted data to improve Google's services. Don't send sensitive data while on the free tier.
- The app uses the server owner's Gemini key. A public deployment needs rate limiting or a password.

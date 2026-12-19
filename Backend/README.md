# BookFlow AI — Backend

Modular monolithic FastAPI backend that converts uploaded PDFs into validated Kindle-compatible EPUB 3 packages with generated covers, Gemini AI catalog metadata, real-time job progress tracking, and interactive Playwright-assisted Amazon KDP submission.

## Features & Architecture

```
Backend/
├── app/
│   ├── main.py              # FastAPI app, CORS, rate limiting, exception handlers, startup recovery
│   ├── config.py            # Pydantic environment settings and structured secret-redacting logging
│   ├── database.py          # SQLite + SQLAlchemy engine and session lifecycle
│   ├── models/job.py        # Persistent Job model, checkpoints, stage timings, SSE event bus
│   ├── schemas/             # Pydantic validation schemas (upload, book, job)
│   ├── routes/              # Modular REST + SSE API endpoints
│   │   ├── upload.py        # POST /api/upload
│   │   ├── extraction.py    # POST /api/extract/{job_id}
│   │   ├── metadata.py      # POST/GET/PUT /api/metadata/{job_id}
│   │   ├── cover.py         # POST/GET /api/cover/{job_id}, POST /api/cover/{job_id}/upload
│   │   ├── epub.py          # POST /api/epub/{job_id}, POST /api/validate/{job_id}, GET /api/books/{job_id}/download
│   │   ├── publishing.py    # POST /api/publish/{job_id}, /resume-auth, /confirm-submit, /status
│   │   └── jobs.py          # GET /api/jobs, GET /api/jobs/{job_id}, /events (SSE), /cleanup
│   ├── services/            # Core PDF, OCR, structure analysis, Gemini AI, EPUB, cover, validator, KDP services
│   └── utils/               # Secure file isolation, PDF validation, wall-clock TimeTracker
├── uploads/                 # Isolated per-job uploaded PDFs
├── generated/               # Per-job extraction JSON, cover.jpg, book.epub, validation.json
└── tests/                   # Pytest unit and integration suite
```

## Setup & Installation

### 1. Create and activate virtual environment

```powershell
cd Backend
python -m venv --system-site-packages .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Install Playwright Chromium (for KDP automation)

```powershell
playwright install chromium
```

### 3. Optional system tools

- **OCR (scanned PDFs):** Install Tesseract OCR and ensure `tesseract` is on `PATH` (or set `TESSERACT_CMD` in `.env`).
- **External EPUB verification:** If Amazon Kindle Previewer (`kindlegen`) or `epubcheck` is installed on the host, `/api/validate/{job_id}` runs it automatically in addition to built-in OCF/OPF/XHTML/spine/asset checks.

### 4. Configure `.env`

Copy `.env.example` to `.env` and set `GEMINI_API_KEY` (never commit real secrets):

```env
GEMINI_API_KEY=your_gemini_api_key_here
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

## Running the Backend

```powershell
cd Backend
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
```

Interactive OpenAPI docs are available at `http://127.0.0.1:8000/docs`.

## API Workflow Reference

1. `GET /api/health` — Database and dependency readiness check.
2. `POST /api/upload` — Upload multipart PDF (`file`). Validates extension, `%PDF-` signature, size limit, and PyMuPDF integrity; returns `job_id`.
3. `POST /api/extract/{job_id}` — Extracts page text, embedded images, headings, chapters, and runs OCR selectively on scanned pages.
4. `POST /api/metadata/{job_id}` — Sends a compact document digest to Gemini AI to produce validated JSON metadata (`title`, `subtitle`, `description`, `keywords`, `suggested_categories`, verified `author` only when present in source, and KDP AI disclosure metadata). Use `GET` / `PUT /api/metadata/{job_id}` to review or edit.
5. `POST /api/cover/{job_id}` — Generates a `1600x2560` JPEG cover via Pillow. Preview with `GET /api/cover/{job_id}` or replace with `POST /api/cover/{job_id}/upload`.
6. `POST /api/epub/{job_id}` — Builds an EPUB 3 package (title page, copyright page when applicable, NCX/EPUB3 nav TOC, ordered chapters, embedded images with captions, closing section). Download via `GET /api/books/{job_id}/download`.
7. `POST /api/validate/{job_id}` — Validates EPUB OCF/OPF/XHTML/navigation/chapters/images and cover dimensions.
8. `POST /api/publish/{job_id}` — Starts Playwright KDP automation only after explicit confirmation (`confirm_start`, `rights_confirmed`, `ai_disclosure_confirmed`) and passed EPUB validation.
   - Pauses at `awaiting_kdp_login` if Amazon requests login, OTP/MFA, or CAPTCHA (signal completion via `POST /api/publish/{job_id}/resume-auth`).
   - Pauses at `awaiting_final_approval` before final submission (approve or decline via `POST /api/publish/{job_id}/confirm-submit`).
   - Distinguishes `draft_created`, `manuscript_uploaded`, `cover_uploaded`, `awaiting_final_confirmation`, `submitted`, and `pending_amazon_review`.
9. `GET /api/jobs/{job_id}` & `GET /api/jobs/{job_id}/events` — Poll job status, checkpoints, actual stage timings, and 120-minute workflow budget, or subscribe via Server-Sent Events (SSE).

## Running Tests

```powershell
cd Backend
.\.venv\Scripts\python.exe -m pytest -v
```

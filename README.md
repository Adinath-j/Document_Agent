# Multi-Agent Financial Research System

A full-stack financial research application for analyzing corporate filings such as annual reports, SEC Form 10-K/10-Q filings, and earnings transcripts. Uploaded PDFs are parsed, chunked, and indexed into a vector store so every extracted financial metric, ratio, red flag, research answer, comparison table, and exported PDF report links back to a document, page number, and source quote.

## Project Structure

```
.
├── Engine/          FastAPI backend, multi-agent pipeline, background worker, and tests
├── Frontend/        React + Vite web application
├── .env.example     Sample root environment variables
└── .gitignore       Excludes env files, virtualenvs, local databases, uploads, slides, and docs
```

More details for each part are in [Engine/README.md](Engine/README.md) and [Frontend/README.md](Frontend/README.md).

## How the Pipeline Works

1. **Document Agent (`Engine/app/agents/document_agent/`)**: Validates uploaded PDFs (up to 50 MB), deduplicates by SHA-256 hash, extracts text and financial tables using PyMuPDF, creates token-aware chunks, and indexes embeddings in ChromaDB (or Qdrant).
2. **Extraction Agent (`Engine/app/agents/extraction_agent/`)**: Maps financial statement line items across Income Statement, Balance Sheet, and Cash Flow schedules, normalizes currencies/units, and computes financial ratios with Python `Decimal`.
3. **Evidence Validation (`Engine/app/orchestration/evidence.py`)**: Checks each extracted figure and finding against the source document pages and quotes.
4. **Red Flag Agent (`Engine/app/agents/red_flag_agent/`)**: Runs rule-based liquidity/leverage/cash-flow checks alongside disclosure scans.
5. **Research Agent (`Engine/app/agents/research_agent/`)**: Answers single-document and multi-document questions with page citations and stores session chat history.
6. **Comparison Agent (`Engine/app/agents/comparison_agent/`)**: Benchmarks extracted metrics and ratios across companies on normalized units.
7. **Report Agent (`Engine/app/agents/report_agent/`)**: Builds 5-section research reports and exports PDFs with ReportLab.

---

## Local Setup Guide

To run the full application locally, start three processes in separate terminals: the **Backend API**, the **Background Worker**, and the **Frontend UI**.

### Prerequisites

- Python 3.11 or newer
- Node.js 18+ and npm
- Optional: OpenAI or Gemini API key for cloud LLM reasoning (an offline `mock` + `hashing` / `sentence-transformers` mode works out of the box)
- Optional: Supabase project for cloud PostgreSQL, Storage, and Google OAuth (if Supabase is not configured or unavailable, the app automatically uses local SQLite `Engine/documents.db` and local email/password sign-in)

---

### 1. Backend Setup (`Engine/`)

Open a terminal in the project root:

```powershell
cd Engine
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

On macOS/Linux:

```bash
cd Engine
python3 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Create your local environment file from the template:

```powershell
copy .env.example .env
```

For a **local setup** (SQLite + local file storage + ChromaDB + local auth), `Engine/.env` works with:

```dotenv
APP_ENV=development
DEBUG=true
PORT=8000
AUTH_MODE=auto

DATABASE_URL=
SQLITE_DB_PATH=documents.db

STORAGE_PROVIDER=local
UPLOAD_DIR=uploads
SEED_DOCS_DIR=seed_documents

VECTOR_STORE_TYPE=chroma
CHROMA_DB_DIR=chroma_db
CHROMA_COLLECTION=financial_chunks_local_minilm_v1

EMBEDDING_PROVIDER=sentence-transformers
EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
EMBEDDING_DIMENSION=384

LLM_PROVIDER=mock
# Optional cloud keys:
# OPENAI_API_KEY=...
# GEMINI_API_KEY=...
```

Start the FastAPI backend server:

```powershell
.\venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Verify it is running:
- Health check: <http://127.0.0.1:8000/health>
- Swagger API docs: <http://127.0.0.1:8000/docs>

---

### 2. Background Worker Setup (`Engine/worker.py`)

The worker polls `ai_processing_jobs` and runs the multi-agent pipeline (`Document Agent -> Extraction Agent -> Validation -> Red Flag Agent -> Persistence`) for queued jobs.

Open a **second terminal** in `Engine/` with the same virtual environment:

```powershell
cd Engine
.\venv\Scripts\python.exe worker.py
```

On macOS/Linux:

```bash
cd Engine
./venv/bin/python worker.py
```

Keep this terminal running alongside the backend server.

---

### 3. Frontend Setup (`Frontend/`)

Open a **third terminal** in the project root:

```powershell
cd Frontend
copy .env.example .env
npm install
npm run dev
```

For local mode, `Frontend/.env` only needs:

```dotenv
VITE_API_BASE_URL=/api
PORT=5173
```

Open <http://localhost:5173> in your browser. Vite proxies `/api/*` requests to `http://127.0.0.1:8000`.

- If Supabase Auth is not configured or reachable, use **Create Account** on the login screen to register a local account (email + password) and sign in.
- If you configure `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` (along with `SUPABASE_URL` and `SUPABASE_KEY` in `Engine/.env`) for an active Supabase project, Google OAuth sign-in will also appear automatically.

---

## Running Tests

All automated tests use isolated temporary databases, upload folders, and vector indexes so they will not alter your local `documents.db` or `uploads/` folder.

```powershell
cd Engine

# Main pytest suite
.\venv\Scripts\python.exe run_tests.py

# Full verification runner (syntax, auth/isolation, reports, seed PDFs, frontend build)
.\venv\Scripts\python.exe test_final.py
```

To build the frontend production bundle manually:

```powershell
cd Frontend
npm run build
```

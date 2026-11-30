# Engine — Multi-Agent Financial Research System Backend

**Infosys Springboard — Vidzai Digital**  
**Milestones 1–4 Complete:** Document Intelligence, Financial Extraction (`Decimal`), Evidence Validation, Forensic Red Flag Analysis, Conversational Research, Peer Comparison, 5-Section Research Reports & ReportLab PDF Export, and Multi-Tenant Ownership Isolation.

---

## 1. Overview

`Engine/` is the FastAPI backend, multi-agent orchestration engine, and durable background job worker for the Multi-Agent Financial Research System.

### Core Guarantees
- **Strict Source Grounding:** Every extracted metric, ratio disclosure, forensic red flag, research answer, and report section binds back to `document_id`, `page_number`, and a verbatim quote (`exact_quote`).
- **Deterministic Financial Math:** Financial ratios (`CURRENT_RATIO`, `DEBT_TO_EQUITY`, `GROSS_MARGIN`, `OPERATING_MARGIN`, `NET_PROFIT_MARGIN`, `RETURN_ON_EQUITY`, `FREE_CASH_FLOW`, `YOY_REVENUE_GROWTH`) are computed using Python `Decimal`, never LLM arithmetic.
- **Multi-Tenant Isolation:** Authenticated Supabase JWTs (`Authorization: Bearer <token>`) scope workspaces, sessions, uploaded documents, vector chunks (Qdrant / ChromaDB / LocalJSON), saved reports, and worker jobs per `user_id`.

### Six Specialized Agents + Validation Node

| Stage | Component | Responsibility |
|---|---|---|
| 1 | Document Agent (`app/agents/document_agent/`) | PDF validation (up to 50 MiB), SHA-256 deduplication, PyMuPDF layout/table parsing, 350-token chunking, embeddings, vector indexing |
| 2 | Extraction Agent (`app/agents/extraction_agent/`) | GAAP/IFRS income statement, balance sheet, cash flow mapping, normalization, and Python `Decimal` ratio calculations |
| — | Evidence Validation (`app/orchestration/evidence.py`) | Verifies document existence, page bounds, verbatim quotes, and numeric literals; rejects ungrounded claims |
| 3 | Red Flag Agent (`app/agents/red_flag_agent/`) | Deterministic liquidity/leverage/cash-flow rules plus narrative disclosure risk scans |
| 4 | Research Agent (`app/agents/research_agent/`) | Multi-document citation-backed Q&A with persisted session conversation history (`ai_research_messages`) |
| 5 | Comparison Agent (`app/agents/comparison_agent/`) | Unit-normalized peer benchmarking with currency/period mismatch warnings |
| 6 | Report Agent (`app/agents/report_agent/`) | 5-section research dossiers (`executive_summary`, `key_financials`, `red_flags`, `company_comparison`, `outlook`), SQLite/PostgreSQL report persistence (`ai_saved_reports`), and ReportLab PDF export |

---

## 2. Prerequisites

- **Python 3.11+** (verified with Python 3.14 in `Engine/venv`)
- **Node.js 20+** and **npm** (only needed if running `Frontend/` alongside `Engine/`)
- **Optional External Services (Production Profile):**
  - **Supabase Project** (Auth, PostgreSQL `DATABASE_URL`, and Storage bucket `financial-documents`)
  - **Qdrant** (`http://localhost:6333` Docker container or Qdrant Cloud cluster)
  - **OpenAI API Key** (`gpt-4o` reasoning + `text-embedding-3-small` 1536-dim embeddings)

---

## 3. How to Run `Engine/` (Step-by-Step)

### Step 1: Create a Virtual Environment and Install Dependencies

From the repository root:

**Windows (PowerShell):**
```powershell
cd Engine
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

**macOS / Linux:**
```bash
cd Engine
python3 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Step 2: Configure `Engine/.env`

Copy the environment template inside `Engine/`:

```powershell
# Windows PowerShell
copy .env.example .env
```
```bash
# macOS / Linux
cp .env.example .env
```

Choose one of the two configuration profiles in `Engine/.env`:

#### Option A: Local / Offline Development Profile (Zero OpenAI / Qdrant Required)

Uses local SQLite (`documents.db`), local filesystem storage (`uploads/`), local ChromaDB (`chroma_db/` with automatic LocalJSON fallback), offline deterministic 384-dim `hashing` embeddings, and `mock` LLM reasoning:

```dotenv
APP_ENV=development
DEBUG=true
PORT=8000

DATABASE_URL=
SQLITE_DB_PATH=documents.db

STORAGE_PROVIDER=local
UPLOAD_DIR=uploads
SEED_DOCS_DIR=seed_documents
MAX_FILE_SIZE=52428800

VECTOR_STORE_TYPE=chroma
CHROMA_DB_DIR=chroma_db
CHROMA_COLLECTION=financial_chunks_local_minilm_v1

EMBEDDING_PROVIDER=hashing
EMBEDDING_DIMENSION=384

LLM_PROVIDER=mock
OPENAI_API_KEY=

# Optional for validating user JWTs against Supabase Auth on protected endpoints
SUPABASE_URL=
SUPABASE_KEY=
```

> **Note on Auth in Local Mode:** `GET /`, `GET /health`, and OpenAPI docs (`/docs`) work without credentials. Protected API endpoints (`/auth/me`, `/workspaces/*`, `/documents/*`, `/search`, `/research/*`, `/comparison`, `/reports/*`) verify Supabase JWTs using `SUPABASE_URL` and `SUPABASE_KEY` (`app/api/dependencies/auth.py`). To sign in through the React UI locally, populate `SUPABASE_URL` & `SUPABASE_KEY` in `Engine/.env` and matching `VITE_SUPABASE_URL` & `VITE_SUPABASE_ANON_KEY` in `Frontend/.env`.

#### Option B: Production Cloud Profile (Supabase + Qdrant + OpenAI)

```dotenv
APP_ENV=production
DEBUG=false
PORT=8000

DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DATABASE?sslmode=require
STORAGE_PROVIDER=supabase
SUPABASE_URL=https://YOUR_PROJECT.supabase.co
SUPABASE_KEY=YOUR_SUPABASE_SERVICE_OR_API_KEY
SUPABASE_STORAGE_BUCKET=financial-documents

VECTOR_STORE_TYPE=qdrant
QDRANT_URL=http://localhost:6333
QDRANT_API_KEY=
QDRANT_COLLECTION=financial_chunks_openai_te3small_v1

EMBEDDING_PROVIDER=openai       # or 'gemini', 'sentence-transformers', 'hashing'
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_DIMENSION=1536

LLM_PROVIDER=openai             # or 'gemini', 'mock'
OPENAI_API_KEY=sk-...
GEMINI_API_KEY=                 # set if using LLM_PROVIDER=gemini / EMBEDDING_PROVIDER=gemini
LLM_MODEL=gpt-4o                # or gemini-3.8-flash for Gemini
LLM_REASONING_EFFORT=high
OPENAI_ENABLE_PDF_VISION=false

SEED_DOCS_DIR=seed_documents
MAX_FILE_SIZE=52428800
WORKER_POLL_SECONDS=3
WORKER_MAX_RETRIES=3
```

If using PostgreSQL and managing schema versions explicitly with Alembic:

```powershell
.\venv\Scripts\python.exe -m alembic upgrade head
```

(`SupabasePostgresRepository` also ensures required tables and columns exist idempotently on startup.)

### Step 3: Start the FastAPI Server

From inside `Engine/`:

```powershell
.\venv\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

Or directly via `main.py`:

```powershell
.\venv\Scripts\python.exe main.py
```

Verify the server is live:
- Health & diagnostics: <http://localhost:8000/health>
- Interactive Swagger UI: <http://localhost:8000/docs>
- Service root: <http://localhost:8000/>

### Step 4 (Optional): Start the Durable Background Job Worker

For durable background processing of `QUEUED` jobs in `ai_processing_jobs`, open a **second terminal**:

```powershell
cd Engine
.\venv\Scripts\python.exe worker.py
```

### Step 5 (Optional): Run the React Frontend Alongside `Engine/`

Open a **third terminal** from the repository root:

```powershell
cd Frontend
copy .env.example .env    # Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY
npm ci                    # or: npm install
npm run dev
```

Open <http://localhost:5173>. Vite proxies `/api/*` requests to `http://localhost:8000`.

---

## 4. Bundled Seed Financial Filings

Four real FY25 corporate annual reports ship in `Engine/seed_documents/`:
1. `infosys_annual_report_fy25.pdf` (Infosys Limited)
2. `tcs_annual_report_fy25.pdf` (Tata Consultancy Services)
3. `wipro_annual_report_fy25.pdf` (Wipro Limited)
4. `hcltech_annual_report_fy25.pdf` (HCL Technologies)

Default `MAX_FILE_SIZE` is `52428800` bytes (`50 MiB`), which accommodates all four seed reports (largest file: `tcs_annual_report_fy25.pdf` at ~22.8 MiB).

To ingest seed filings via CLI:

```powershell
cd Engine
.\venv\Scripts\python.exe scripts\test_seed_ingestion.py
```

Or via API (with a valid Bearer token): `POST /documents/seed`.

---

## 5. Running Tests & Verification Suites

All test suites isolate themselves using temporary SQLite databases, upload directories, and vector collections so they never modify `documents.db` or `seed_documents/`.

```powershell
cd Engine

# Full Engine/tests/ suite (124 tests)
.\venv\Scripts\python.exe run_tests.py

# Equivalent pytest run across Engine/tests/
.\venv\Scripts\python.exe -m pytest tests -q

# End-to-end project check runner (24 checks: syntax, security/isolation suites,
# Qdrant/vector isolation, Report Agent, PDF export, seed PDFs, Frontend Vite build)
.\venv\Scripts\python.exe test_final.py

# Python bytecode syntax check
.\venv\Scripts\python.exe -m compileall -q app
```

Run individual test modules with `unittest`:

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_database -v
.\venv\Scripts\python.exe -m unittest tests.test_m24_validation -v
.\venv\Scripts\python.exe -m unittest tests.test_m3_agents -v
.\venv\Scripts\python.exe -m unittest tests.test_postgres_and_worker_parity -v
.\venv\Scripts\python.exe test_vector_isolation.py
```

---

## 6. Key API Endpoints

Except for `/`, `/health`, and `/docs`, all endpoints require `Authorization: Bearer <Supabase JWT>`.

| Category | Method | Endpoint | Purpose |
|---|---|---|---|
| System | `GET` | `/health` | Live readiness & diagnostics (`database`, `storage`, `vector_store`, `embedding_engine`, `llm_engine`, `worker_queue`) |
| Auth | `GET` | `/auth/me` | Return authenticated Supabase user profile |
| Workspaces | `POST` | `/workspaces/default` | Get or provision caller's default workspace |
| Workspaces | `POST`, `GET` | `/workspaces`, `/workspaces/{workspace_id}` | Create, list, or inspect owned workspaces |
| Sessions | `POST`, `GET` | `/workspaces/{workspace_id}/sessions` | Create or list research sessions in an owned workspace |
| Sessions | `GET`, `PATCH`, `DELETE`, `POST` | `/sessions/{session_id}`, `/sessions/{session_id}/duplicate` | Inspect, rename, delete, or duplicate owned sessions |
| Documents | `POST`, `GET`, `DELETE` | `/documents/upload`, `/sessions/{session_id}/documents/upload`, `/documents`, `/documents/{document_id}`, `/documents/{document_id}/file` | Upload PDFs, list owned filings, stream PDF binary, or delete owned filings & vectors |
| Seed Docs | `POST` | `/documents/seed` | Ingest bundled `seed_documents/*.pdf` into caller's default workspace and queue processing |
| Pipeline | `POST`, `GET` | `/documents/{document_id}/process`, `/documents/process`, `/documents/{document_id}/status`, `/workflows/{run_id}/status` | Execute multi-agent pipeline and inspect job/stage status |
| Extraction & Risks | `GET` | `/documents/{document_id}/extraction`, `/documents/{document_id}/red-flags` | Retrieve verified financial metrics (`Decimal`) and forensic findings |
| Semantic Search | `POST` | `/search` | Ownership-filtered semantic chunk retrieval (`is_table`, `top_k`) |
| Research Agent | `POST`, `GET`, `DELETE` | `/research/sessions/{session_id}/query`, `/research/query`, `/research/sessions/{session_id}/messages` | Grounded Q&A and session conversation history |
| Comparison | `POST` | `/comparison` | Multi-company unit-normalized financial comparison |
| Report Agent | `POST`, `GET`, `PATCH`, `DELETE` | `/reports/generate`, `/reports/export/pdf`, `/reports`, `/reports/{report_id}`, `/reports/{report_id}/pdf` | Generate 5-section dossiers, persist/rename/delete saved reports, and export ReportLab PDFs |

For deeper technical details, see [docs/API_REFERENCE.md](docs/API_REFERENCE.md), [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md), and [../docs/handoff/ARCHITECTURE_AND_DATA_FLOW.md](../docs/handoff/ARCHITECTURE_AND_DATA_FLOW.md).

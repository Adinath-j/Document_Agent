# Engine (Backend API & Background Worker)

`Engine/` contains the FastAPI backend, the six financial analysis agents, evidence validation, database/vector-store adapters, and the background job worker.

## Components

- `main.py` — FastAPI application entry point and router registration.
- `worker.py` — Database-backed job worker polling `ai_processing_jobs`.
- `app/agents/` — `document_agent`, `extraction_agent`, `red_flag_agent`, `research_agent`, `comparison_agent`, and `report_agent`.
- `app/orchestration/` — Sequential pipeline execution (`workflow.py`) and citation/numeric verification (`evidence.py`).
- `app/infrastructure/` — Database repositories (`SQLiteRepository` and `SupabasePostgresRepository`), file storage (`LocalFileStorage` and `SupabaseStorage`), vector stores (`ChromaVectorStore`, `QdrantVectorStore`, and `LocalJSONVectorStore` fallback), PDF parser/chunker/embeddings, LLM provider wrapper, and local JWT auth helper (`auth_local.py`).
- `app/api/routes/` — REST endpoints for auth, workspaces, sessions, documents, search, extraction, comparison, research chat, reports, and health.

## Prerequisites

- Python 3.11+ (tested with Python 3.14)
- Optional external services: Supabase (PostgreSQL/Auth/Storage), Qdrant (`http://localhost:6333`), OpenAI or Gemini API key

## Installation & Environment Setup

1. Create and activate a virtual environment inside `Engine/`:

```powershell
cd Engine
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

2. Create `.env`:

```powershell
copy .env.example .env
```

### Configuration Profiles

#### Local / Offline Profile (Recommended for local testing)

Uses SQLite (`documents.db`), local filesystem PDF storage (`uploads/`), local ChromaDB (`chroma_db/`), and local email/password JWT authentication when Supabase is unset or unreachable:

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
MAX_FILE_SIZE=52428800

VECTOR_STORE_TYPE=chroma
CHROMA_DB_DIR=chroma_db
CHROMA_COLLECTION=financial_chunks_local_minilm_v1

EMBEDDING_PROVIDER=sentence-transformers
EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
EMBEDDING_DIMENSION=384

LLM_PROVIDER=mock
WORKER_POLL_SECONDS=3
WORKER_MAX_RETRIES=3
```

If you do not want to download/run `sentence-transformers`, you can set `EMBEDDING_PROVIDER=hashing` for instant deterministic 384-dim embeddings.

#### Cloud / Production Profile (Supabase + Qdrant + OpenAI/Gemini)

```dotenv
APP_ENV=production
DEBUG=false
PORT=8000
AUTH_MODE=auto

DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DATABASE?sslmode=require
STORAGE_PROVIDER=supabase
SUPABASE_URL=https://YOUR_PROJECT.supabase.co
SUPABASE_KEY=YOUR_SUPABASE_KEY
SUPABASE_STORAGE_BUCKET=financial-documents

VECTOR_STORE_TYPE=qdrant
QDRANT_URL=http://localhost:6333
QDRANT_API_KEY=
QDRANT_COLLECTION=financial_chunks_openai_te3small_v1

EMBEDDING_PROVIDER=openai
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_DIMENSION=1536

LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...
LLM_MODEL=gpt-4o
```

If using PostgreSQL with Alembic migrations:

```powershell
.\venv\Scripts\python.exe -m alembic upgrade head
```

## Running the Backend Server

```powershell
cd Engine
.\venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Useful URLs once started:
- Health diagnostics: <http://127.0.0.1:8000/health>
- OpenAPI docs: <http://127.0.0.1:8000/docs>

## Running the Background Worker

Open a second terminal in `Engine/` and run:

```powershell
cd Engine
.\venv\Scripts\python.exe worker.py
```

The worker recovers stale `PROCESSING` jobs on startup and polls every `WORKER_POLL_SECONDS` (default `3` seconds) for `QUEUED` jobs to run extraction, evidence validation, and red-flag analysis.

## Running Tests

```powershell
cd Engine
.\venv\Scripts\python.exe run_tests.py
.\venv\Scripts\python.exe test_final.py
.\venv\Scripts\python.exe -m pytest tests -q
```

Syntax check only:

```powershell
.\venv\Scripts\python.exe -m compileall -q app
```

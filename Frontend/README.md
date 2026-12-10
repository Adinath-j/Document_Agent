# Frontend — Financial Research Workspace

React + Vite web interface for managing research sessions, uploading PDF filings, inspecting extracted metrics and citations, running peer comparisons, chatting with the Research Agent, and exporting reports.

## Tech Stack

- React 19
- Vite 7
- React Router 7
- Lucide React icons and `react-hot-toast`
- Custom CSS design tokens (`src/index.css`) with dark and light themes

## Directory Layout

```
Frontend/
├── index.html
├── package.json
├── vite.config.js                 # Dev server on port 5173 with /api proxy to 127.0.0.1:8000
└── src/
    ├── App.jsx                    # Root routing and workspace/session/document state
    ├── index.css                  # Theme tokens and layout styles
    ├── main.jsx
    ├── context/AuthContext.jsx    # Local JWT & Supabase session management
    ├── lib/
    │   ├── sessionMatch.js        # Matches uploaded filenames to target sessions
    │   └── supabase.js            # Supabase browser client wrapper
    ├── services/api.js            # Backend REST client
    ├── components/                # Shared UI primitives, modals, chat, comparison, and report views
    └── pages/                     # Dashboard, Sessions, Documents, Analysis, Research, Reports, Login
```

## Setup & Running Locally

Make sure the backend server (`Engine/`) is running on port `8000` first.

1. Install dependencies:

```bash
cd Frontend
npm install
```

2. Create your environment file:

```powershell
# Windows PowerShell
copy .env.example .env
```

```bash
# macOS / Linux
cp .env.example .env
```

For local development with Vite proxying to the FastAPI backend:

```dotenv
VITE_API_BASE_URL=/api
PORT=5173

# Leave blank for local email/password auth, or fill in for Supabase OAuth:
VITE_SUPABASE_URL=
VITE_SUPABASE_ANON_KEY=
```

3. Start the development server:

```bash
npm run dev
```

Open <http://localhost:5173>. All requests to `/api/*` are forwarded to `http://127.0.0.1:8000`.

## Production Build

```bash
npm run build
npm run preview
```

# StoryVerse AI

Interactive multi-character AI storytelling and roleplay platform built with **FastAPI**, **PostgreSQL**, **SQLAlchemy 2.x**, and **Next.js (TypeScript)**.

## Key Features
- **Multi-Character Storytelling**: Distinct AI-driven characters (e.g., *Mira* and *Rowan* in *The Drowned Archive*) plus custom story world creation.
- **Tiered Memory System**:
  - Tier 1: Authoritative structured `JSONB` story state (chapter, location, inventory, item ownership, character trust, quests, decisions, flags).
  - Tier 2: Rolling background summarization (`SummarizationService`) that excludes the recent window and never re-summarizes already compressed messages.
  - Tier 3: Configurable recent message window (`RECENT_MESSAGE_WINDOW`).
  - Tier 4: Current user input included exactly once.
- **Real-Time WebSocket Streaming**: Framed speaker protocol (`[[SPEAKER:...]]`, `[[STATE]]`) parsed incrementally so raw markers/JSON never reach the UI.
- **Idempotency & Concurrency Protection**: `(session_id, client_request_id)` uniqueness + atomic PostgreSQL session reservation with TTL expiration.
- **Story Intelligence Inspector**: Live UI panel displaying persisted story memory and real token/TTFT/latency telemetry.

## Technology Stack
- **Backend**: Python 3.11+, FastAPI, Async SQLAlchemy 2.x, `asyncpg`, Alembic, Pydantic v2, `httpx`, `pytest`, `ruff`.
- **Frontend**: Next.js 15 (App Router), TypeScript (strict), Tailwind CSS, Lucide React.
- **Database**: PostgreSQL 16 (via Docker Compose or local PostgreSQL).

## Setup Instructions (Windows PowerShell)

### 1. Start PostgreSQL
Using Docker Compose:
```powershell
docker compose up -d
```
*(If Docker is unavailable, install PostgreSQL 16 locally and create a `storyverse` database matching `DATABASE_URL`.)*

### 2. Backend Setup
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
Copy-Item .env.example .env
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m app.seed
.\.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

### 3. Frontend Setup
```powershell
cd frontend
npm install
Copy-Item .env.local.example .env.local
npm run dev
```
Open `http://localhost:3000`.

## Enabling Real AI Mode vs. Mock Mode
- **Mock Mode (Default)**: `LLM_PROVIDER=mock` in `backend/.env` uses `MockLLMProvider` for deterministic offline testing and demos.
- **Real AI Mode**: Set `LLM_PROVIDER=openai` (or any OpenAI-compatible provider such as Groq), `LLM_API_KEY=<your-key>`, `LLM_BASE_URL=https://api.openai.com/v1` (or `https://api.groq.com/openai/v1`), `LLM_MODEL=gpt-4o-mini` (or `openai/gpt-oss-120b`), `SUMMARY_MODEL=gpt-4o-mini` (or `openai/gpt-oss-20b`), and `MAX_OUTPUT_TOKENS=2000` (recommended for reasoning models so `[[STATE]]` is never truncated) in `backend/.env`.

## Testing & Quality Commands
```powershell
# Backend lint & tests
backend\.venv\Scripts\ruff check backend\app backend\tests
backend\.venv\Scripts\pytest backend\tests -v

# Frontend typecheck, lint & production build
cd frontend
npm run typecheck
npm run lint
npm run build
```

## Documentation
- [Architecture](docs/ARCHITECTURE.md)
- [Technical Trade-offs](docs/TRADEOFFS.md)
- [Testing Report](docs/TESTING.md)
- [AI Review Log](docs/AI_REVIEW.md)
- [Interview Guide](docs/INTERVIEW_GUIDE.md)

## Known Limitations
- Uses an anonymous `X-Owner-Id` / `localStorage` owner identifier for PoC session isolation rather than production authentication (OAuth/JWT); anyone possessing another client's `owner_id` string could impersonate that browser profile.
- `TurnCancellationRegistry` is in-process (single-worker); multi-worker deployments should store cancellation flags in PostgreSQL or Redis.
- Token counts are marked `is_estimated=true` when the upstream provider omits `usage` metadata, and locally computed USD totals are labeled `Estimated Cost`.

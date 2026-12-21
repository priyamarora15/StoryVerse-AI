# StoryVerse AI — Engineering & AI Review Log

This document records actual issues discovered during implementation and testing, along with the fixes applied.

## 1. Issues Discovered & Resolved
1. **Setuptools Flat-Layout Package Discovery (`backend/pyproject.toml`)**:
   - *Issue*: `pip install -e "backend[dev]"` failed because setuptools discovered both `app` and `migrations` as top-level packages.
   - *Fix*: Added `[tool.setuptools.packages.find]` with `include = ["app*"]`.
2. **TestClient Lifespan Overwriting Test Dependencies (`backend/app/main.py`)**:
   - *Issue*: `test_websocket_streaming_and_reconnect_persistence` failed with `ConnectionRefusedError` because Starlette's `TestClient` ran `lifespan(app)` on entry and overwrote `app.state.session_factory` with the default PostgreSQL factory.
   - *Fix*: Updated `lifespan` to only initialize `app.state.session_factory` and `app.state.turn_service` if not already injected on `app.state`.
3. **Frontend TypeScript Typo (`frontend/src/types/story.ts`)**:
   - *Issue*: `character_id` on `Message` was initially typed with Python's `None` (`string | None | null`).
   - *Fix*: Corrected to `string | null` and verified with `npm run typecheck`.
4. **Ruff Lint & Formatting Cleanup**:
   - *Issue*: `ruff check` flagged 16 style/line-length items and `TurnStatus(str, enum.Enum)` (`UP042`).
   - *Fix*: Updated `TurnStatus` to `enum.StrEnum`, wrapped long lines to <= 100 chars, and organized imports.
5. **SQLite Timezone-Aware vs Naive Comparison in Concurrent Update (`backend/app/services/turn_service.py`)**:
   - *Issue*: `update(StorySession)` with default `synchronize_session="evaluate"` raised `TypeError: can't compare offset-naive and offset-aware datetimes` under SQLite.
   - *Fix*: Added `.execution_options(synchronize_session=False)` to atomic `update(StorySession)` statements.
6. **Memory Gap Before First Summary & >200 Message Pagination (`turn_service.py`, `story_service.py`)**:
   - *Issue*: Before the first summary was generated, `.limit(recent_message_window)` dropped early unsummarized messages, and `GET /messages?limit=200` returned only the oldest 200 messages.
   - *Fix*: Always load `sequence_num > summarized_up_to_seq` into `ContextBuilder`, and added `tail=true` for recent message fetching.
7. **Strict Owner Isolation (`api/stories.py`, `api/sessions.py`, `api/websocket.py`)**:
   - *Issue*: Missing or blank `X-Owner-Id` headers / `owner_id` query params previously bypassed owner filtering.
   - *Fix*: Enforced `_require_owner` (401 on missing/blank header), WebSocket `owner_id` validation (1008 close), and template modification protection.

## 2. Verification Approach
- Automated unit and integration tests run against an isolated async database with `MockLLMProvider` for deterministic verification of streaming framing, state patches, idempotency, concurrency conflicts, failure recovery, and a 100-turn simulation.
- Frontend verified with `tsc --noEmit` and `next build`.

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

## 2. Verification Approach
- Automated unit and integration tests run against an isolated async database with `MockLLMProvider` for deterministic verification of streaming framing, state patches, idempotency, concurrency conflicts, failure recovery, and a 100-turn simulation.
- Frontend verified with `tsc --noEmit` and `next build`.

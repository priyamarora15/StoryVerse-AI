# StoryVerse AI — Testing & Verification Report

## 1. Automated Test Suite

All backend unit, integration, WebSocket, and 100-turn simulation tests are located in `backend/tests/`.

### Executed Command
```powershell
backend\.venv\Scripts\pytest backend\tests -v
```

### Observed Results (11 / 11 Passed)
- `test_api_and_turns.py::test_story_character_and_session_lifecycle_with_isolation` — **PASSED**
- `test_api_and_turns.py::test_drowned_archive_end_to_end_and_session_independence` — **PASSED**
- `test_api_and_turns.py::test_invalid_character_concurrent_turn_and_failure_recovery` — **PASSED**
- `test_api_and_turns.py::test_websocket_streaming_and_reconnect_persistence` — **PASSED**
- `test_long_simulation.py::test_100_turn_long_conversation_simulation` — **PASSED**
- `test_memory_and_state.py::test_context_builder_ordering_and_single_user_input` — **PASSED**
- `test_memory_and_state.py::test_state_manager_inventory_transfer_and_constraints` — **PASSED**
- `test_memory_and_state.py::test_summarizer_threshold_and_no_duplicate_summarization` — **PASSED**
- `test_memory_and_state.py::test_summarizer_preserves_previous_summary_on_failure` — **PASSED**
- `test_stream_parser.py::test_stream_parser_handles_arbitrarily_split_chunks` — **PASSED**
- `test_stream_parser.py::test_stream_parser_rejects_invalid_state_json` — **PASSED**

*Note*: Automated tests used `MockLLMProvider` and an isolated async SQLite (`aiosqlite`) test database because a local PostgreSQL server / Docker daemon was not running in this environment. Set `TEST_DATABASE_URL=postgresql+asyncpg://...` to run the identical suite against PostgreSQL.

## 2. Reproducible Failure Scenarios Covered
- **Invalid AI State Output**: `test_stream_parser_rejects_invalid_state_json` verifies malformed `[[STATE]]` JSON raises `ValueError` without leaking raw JSON.
- **Constraint Violation**: `test_state_manager_inventory_transfer_and_constraints` verifies unlocking the sealed chamber without possessing the `Brass Key` raises `ValidationError`.
- **Provider Failure & Timeout**: `test_invalid_character_concurrent_turn_and_failure_recovery` triggers `__SIMULATE_ERROR__` and `__SIMULATE_TIMEOUT__`, verifies `TurnStatus.FAILED`, confirms prior state and messages remain intact, and verifies safe retry with the same `client_request_id`.
- **Concurrent Turn Conflict**: `test_invalid_character_concurrent_turn_and_failure_recovery` verifies overlapping turns on the same session raise `ConflictError`.

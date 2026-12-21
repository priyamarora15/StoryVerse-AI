# StoryVerse AI — Testing & Verification Report

## 1. Automated Test Suite

All backend unit, integration, WebSocket, memory, pricing, isolation, and 100-turn simulation tests are located in `backend/tests/`.

### Executed Commands
```powershell
# SQLite isolated run
backend\.venv\Scripts\pytest backend\tests -v

# PostgreSQL isolated run
$env:TEST_DATABASE_URL="postgresql+asyncpg://storyverse:storyverse_dev_password@localhost:5432/storyverse_test"
backend\.venv\Scripts\pytest backend\tests -v
```

### Observed Results (27 / 27 Passed on both SQLite & PostgreSQL)
- `test_api_and_turns.py` (4 tests): Story/character/session lifecycle & isolation, The Drowned Archive end-to-end + session independence, invalid character + concurrent turn conflict + provider failure/timeout recovery, WebSocket streaming + reconnect persistence.
- `test_long_simulation.py` (1 test): 100-turn conversation simulation verifying contiguous sequence numbers (`1..201`), bounded context size, monotonic state versions, and non-duplicating summarization.
- `test_memory_and_state.py` (5 tests): Context ordering & single user input, inventory transfer & key constraints, summarizer threshold & non-duplication, summary failure preservation, zero-gap unsummarized context before first summary + expired reservation recovery.
- `test_narrative_consistency.py` (8 tests): State-aware suggestion filtering, custom story item filtering, narrative constraint in-world recovery, full 12-step key transfer/return/unlock scenario, atomic multi-item transfer & single-item return, semantic consistency check, incomplete multi-item patch rejection, missing `X-Owner-Id` rejection + template protection + >200-message tail pagination.
- `test_pricing.py` (4 tests): `openai/gpt-oss-120b` & `openai/gpt-oss-20b` cached-token pricing, env fallback rates, unconfigured model `None`.
- `test_stream_parser.py` (5 tests): 1-character chunk-split parsing, invalid `[[STATE]]` JSON rejection, leading colon stripping & `[[SPEAKER:Player]]` suppression, incomplete `[[STATE]]` stream rejection, stray `[[END_STATE]]` / `[[END_SUGGESTIONS]]` marker suppression.

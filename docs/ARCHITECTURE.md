# StoryVerse AI — System Architecture

## 1. High-Level Architecture

StoryVerse AI is structured as a **modular monolith**: a Next.js App Router frontend communicating over REST and WebSocket with a FastAPI backend, backed by PostgreSQL as the single source of truth.

```mermaid
flowchart LR
    UI["Next.js Frontend\n(Library, Workspace, Inspector)"]
    REST["FastAPI REST API\n/api/stories, /api/sessions"]
    WS["FastAPI WebSocket\n/ws/sessions/{id}"]
    TS["TurnService\n(Idempotency & Reservation)"]
    CB["ContextBuilder\n(4-Tier Memory)"]
    SM["StateManager\n(Patch Validation)"]
    SP["StreamProtocolParser\n(Marker Framing)"]
    LLM["LLMProvider\n(OpenAI-Compat / Mock)"]
    SUM["SummarizationService\n(Background Tier 2)"]
    PG[("PostgreSQL\n(JSONB State, Messages, Turns, Usage)")]

    UI -->|REST| REST
    UI <-->|Typed WS Events| WS
    REST --> PG
    WS --> TS
    TS -->|Phase 1: Reserve & Load| PG
    TS --> CB
    TS -->|Phase 2: Stream| LLM
    LLM --> SP
    SP -->|Tokens| WS
    SP -->|StatePatch| SM
    TS -->|Phase 3: Atomic Commit| PG
    TS -.->|Async Post-Commit| SUM
    SUM --> LLM
    SUM --> PG
```

## 2. Request & Turn Lifecycle

Each user turn executes in three distinct phases so that **no database transaction or connection is held open during AI streaming**:

1. **Phase 1 — Short Reservation Transaction (`TurnService._reserve_and_prepare`)**:
   - Validates `user_input` length and verifies `target_character_id` belongs to `session.story_id`.
   - Checks `(session_id, client_request_id)` in `turns` for idempotency:
     - `COMPLETED`: replays committed messages and current state immediately.
     - `PENDING` / `GENERATING`: returns `409 Conflict`.
     - `FAILED` / `CANCELLED`: reuses the turn record for safe retry.
   - Atomically reserves the session with a conditional `UPDATE story_sessions SET active_turn_id = :turn_id, reservation_expires_at = :exp WHERE id = :sid AND (active_turn_id IS NULL OR reservation_expires_at < :now)`.
   - Loads Tier 1 state, Tier 2 summary, and Tier 3 recent messages, builds the prompt via `ContextBuilder`, commits `status = GENERATING`, and **releases the DB connection**.
2. **Phase 2 — Streaming Generation (`LLMProvider.stream_chat` + `StreamProtocolParser`)**:
   - Streams chunks through `StreamProtocolParser`, emitting `speaker_started`, `token`, and `speaker_completed` WebSocket events.
   - Buffers partial `[[...]]` boundaries so control markers and `[[STATE]]` JSON never reach the client.
   - Validates `StatePatch` with Pydantic and applies domain rules via `StateManager.apply_patch`.
3. **Phase 3 — Short Commit Transaction (`TurnService._commit_turn`)**:
   - Re-verifies `session.active_turn_id == turn_id` and `session.current_state_version == expected_version` so an expired worker cannot overwrite a newer turn.
   - Atomically persists user + AI `Message` rows, incremented `StoryState` snapshot, `StoryEvent` audit rows, `LLMUsageRecord`, marks `Turn.status = COMPLETED`, and clears `active_turn_id`.
   - Schedules `SummarizationService.maybe_summarize_session` asynchronously outside the critical path.

## 3. Database Relationships

- `stories` 1──* `characters` (story template or custom world and its cast)
- `stories` 1──* `story_sessions` (isolated playthroughs keyed by `owner_id`)
- `story_sessions` 1──* `turns` (unique `(session_id, client_request_id)` for idempotency)
- `story_sessions` 1──* `messages` (ordered by `(session_id, sequence_num)`)
- `story_sessions` 1──* `story_states` (unique `(session_id, version)`, PostgreSQL `JSONB`)
- `story_sessions` 1──* `conversation_summaries` (versioned rolling Tier 2 summaries)
- `story_sessions` 1──* `story_events` (narratively significant decisions & state changes)
- `story_sessions` 1──* `llm_usage_records` (token, TTFT, latency, and cost telemetry)

## 4. Tiered Memory Architecture

- **Tier 1 (Authoritative State)**: Latest `StoryState.state_data` JSONB (chapter, location, inventory, item_owners, character trust, active quests, flags, decisions). Always included in full.
- **Tier 2 (Rolling Long-Term Summary)**: Latest `ConversationSummary.summary_text` covering `sequence_num <= summarized_up_to_seq`.
- **Tier 3 (Recent Conversation Window)**: Latest `RECENT_MESSAGE_WINDOW` (default 10) committed messages in chronological order, trimmed from the oldest if `CONTEXT_TOKEN_BUDGET` is tight.
- **Tier 4 (Current User Input)**: Appended **exactly once** as the final `user` message.

Summarization excludes the recent window (`max_seq - RECENT_MESSAGE_WINDOW`), triggers only when at least `SUMMARY_TRIGGER_THRESHOLD` new eligible messages accumulate, and uses an optimistic `ConversationSummary.version` check so stale background jobs cannot overwrite newer summaries.

## 5. Streaming Protocol & Failure Recovery

- Typed WebSocket events: `connected`, `turn_started`, `speaker_started`, `token`, `speaker_completed`, `state_updated`, `turn_completed`, `turn_failed`, `turn_cancelled`, `error`.
- Failed or cancelled turns never commit partial AI messages; `TurnService._mark_turn_terminal` records the failure, releases `active_turn_id`, and leaves prior state untouched so the client can safely retry with the same `client_request_id`.
- On WebSocket disconnect/reconnect, the client automatically reconnects with exponential backoff and fetches `/api/sessions/{id}/messages` and `/api/sessions/{id}/inspector` to restore the last committed state.

# StoryVerse AI — Interview & Code Walkthrough Guide

## 1. End-to-End Request Flow
1. User types a message in `frontend/src/components/StoryWorkspace.tsx` and `useStorySocket.ts` generates a UUID `client_request_id` and sends `{ type: "submit_turn", ... }` over `/ws/sessions/{session_id}`.
2. `backend/app/api/websocket.py` validates the payload and delegates to `TurnService.execute_turn` (`backend/app/services/turn_service.py`).
3. `TurnService._reserve_and_prepare` opens a short DB transaction, checks `(session_id, client_request_id)` for idempotency, atomically sets `active_turn_id` + `reservation_expires_at` on `story_sessions`, loads Tier 1/2/3 memory, builds the prompt via `ContextBuilder.build`, and releases the DB connection.
4. `LLMProvider.stream_chat` streams chunks into `StreamProtocolParser.feed`, emitting `speaker_started`, `token`, and `speaker_completed` events over WebSocket.
5. `StateManager.apply_patch` validates the parsed `StatePatch` (e.g., inventory ownership, valid character names, key requirement for unlocking the chamber).
6. `TurnService._commit_turn` verifies `active_turn_id` and `current_state_version` still match, commits messages, incremented `StoryState`, `StoryEvent`s, and `LLMUsageRecord`, clears `active_turn_id`, and schedules `SummarizationService.maybe_summarize_session` asynchronously.

## 2. Key Source Files
- `backend/app/models/story.py`, `backend/app/models/session.py`: SQLAlchemy 2.x ORM models.
- `backend/app/services/turn_service.py`: Idempotency, atomic reservation, streaming orchestration, commit, and failure recovery.
- `backend/app/memory/context_builder.py`: 4-tier prompt assembly within `CONTEXT_TOKEN_BUDGET`.
- `backend/app/memory/state_manager.py`: Deterministic state-patch validation and application.
- `backend/app/memory/summarizer.py`: Rolling Tier 2 summarization with optimistic version check.
- `backend/app/llm/stream_parser.py`: Incremental marker parser safe against arbitrary chunk splits.
- `frontend/src/hooks/useStorySocket.ts`: Reconnecting WebSocket client with retry support.
- `frontend/src/components/StoryInspector.tsx`: Live Story Memory & Engine Performance inspector.

## 3. Common Live Modification Recipes
- **Add a new character**: `POST /api/stories/{story_id}/characters` (or add to `backend/app/seed.py`). `ContextBuilder` and `StateManager` load characters dynamically from the database.
- **Change the AI model**: Update `LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL`, `LLM_API_KEY`, and `SUMMARY_MODEL` in `backend/.env`.
- **Change the memory window**: Adjust `RECENT_MESSAGE_WINDOW` and `SUMMARY_TRIGGER_THRESHOLD` in `backend/.env` (or `Settings` in `backend/app/config.py`).
- **Introduce a new story-state field**: Add the field to `initial_state` in `seed.py`/`story_service.py`, add its patch field to `StatePatch` in `backend/app/schemas/turn.py`, and apply/validate it in `StateManager.apply_patch`.
- **Implement a usage budget**: Query `SUM(LLMUsageRecord.total_tokens)` for the session in `TurnService._reserve_and_prepare` and raise `ValidationError` if it exceeds `settings.session_token_budget`.

## 4. Grounded Technical Q&A
- **Q: How do you prevent two tabs from corrupting the same story?**
  A: `TurnService._reserve_and_prepare` runs an atomic conditional `UPDATE` on `story_sessions` checking `active_turn_id IS NULL OR reservation_expires_at < now`. The second request gets `rowcount == 0` and immediately receives a `ConflictError`.
- **Q: What happens if a worker hangs and its reservation expires?**
  A: A new request can claim the expired reservation, and when the stale worker tries to commit in `_commit_turn`, `session.active_turn_id != turn_id` rejects the commit so it cannot overwrite newer state.
- **Q: Why not summarize on every turn once the threshold is reached?**
  A: `SummarizationService` only summarizes messages with `sequence_num` between `summarized_up_to_seq` and `max_seq - recent_message_window`, and only when `len(eligible) >= summary_trigger_threshold`. Once summarized, `summarized_up_to_seq` advances, so the next trigger waits for another full batch.

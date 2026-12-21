# StoryVerse AI — Technical Trade-offs

## 1. Modular Monolith vs. Microservices
- **Decision**: Single FastAPI modular monolith (`api/`, `services/`, `memory/`, `llm/`, `models/`).
- **Why**: Eliminates network hops, distributed tracing overhead, and deployment complexity for an interactive storytelling PoC while keeping strict module boundaries. Services can be extracted later if independent scaling is needed.

## 2. FastAPI + Async SQLAlchemy 2.x + asyncpg
- **Decision**: Native `async`/`await` stack end-to-end.
- **Why**: WebSocket streaming and concurrent LLM HTTP requests are I/O-bound. Async SQLAlchemy with `asyncpg` avoids thread-pool exhaustion and provides strong type safety with Pydantic v2.

## 3. PostgreSQL Only (Redis Optional)
- **Decision**: Use PostgreSQL for persistence, idempotency (`UNIQUE(session_id, client_request_id)`), and turn concurrency (`active_turn_id` + `reservation_expires_at` conditional `UPDATE`).
- **Why**: Introducing Redis for a single-region PoC adds operational failure modes (split-brain locks, extra container) when PostgreSQL row-level conditional updates already guarantee atomic turn reservation with TTL recovery. Redis can be added later for multi-instance pub/sub if WebSockets scale horizontally.

## 4. WebSocket Streaming vs. SSE
- **Decision**: Bidirectional WebSocket (`/ws/sessions/{session_id}`).
- **Why**: Supports both real-time token streaming and client-initiated `cancel_turn` / `ping` frames over one persistent connection with clean reconnect recovery.

## 5. Single-Call Framed Streaming Protocol vs. Multi-Call Orchestration
- **Decision**: One primary LLM call per turn using `[[SPEAKER:...]]` and `[[STATE]]...[[END_STATE]]`.
- **Why**: Calling the LLM separately per character multiplies latency, TTFT, and token cost. A single framed call lets the narrator and relevant characters stream in one coherent pass while `StreamProtocolParser` strips control markers before tokens reach the UI.
- **Trade-off**: Relies on the model following the marker format; mitigated by `StreamProtocolParser` validation and safe `turn_failed` recovery if `[[STATE]]` JSON is malformed.

## 6. Tiered Memory vs. Full Conversation History
- **Decision**: 4-tier context (`State` + `Rolling Summary` + `Recent Window` + `Current Input`) bounded by `CONTEXT_TOKEN_BUDGET`.
- **Why**: Sending full history grows linearly ($O(N)$ per turn, $O(N^2)$ across a session) and degrades model focus. Tiered memory keeps prompt size bounded while preserving exact facts in Tier 1.

## 7. Structured JSONB State Updated Every Turn
- **Decision**: Persist a new versioned `StoryState` snapshot on every completed turn, validated by `StatePatch` and `StateManager`.
- **Why**: Deferring state updates for 5–10 turns causes continuity bugs (e.g., unlocking a door after giving away the key). Immediate validated patches guarantee deterministic world rules.

## 8. PoC Assumptions & Limitations
- Uses an anonymous `owner_id` header/localStorage token rather than full OAuth/JWT user accounts.
- `TurnCancellationRegistry` is in-process; multi-worker deployments would move cancellation flags to PostgreSQL or Redis.
- Token counts fall back to a `chars / 4` estimate (`is_estimated = true`) when a provider does not return `usage` metadata.

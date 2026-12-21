import asyncio
import json
import logging
from typing import Any

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from pydantic import ValidationError as PydanticValidationError

from app.config import get_settings
from app.core.exceptions import StoryVerseError
from app.database import async_session_factory
from app.schemas.turn import TurnSubmitPayload
from app.services.story_service import StoryService
from app.services.turn_service import TurnService

logger = logging.getLogger(__name__)
router = APIRouter(tags=["websocket"])


@router.websocket("/ws/sessions/{session_id}")
async def session_websocket(
    websocket: WebSocket,
    session_id: str,
    owner_id: str | None = Query(default=None),
) -> None:
    settings = get_settings()
    origin = websocket.headers.get("origin")
    if origin and "*" not in settings.cors_origins and origin not in settings.cors_origins:
        await websocket.close(code=1008, reason="Origin not allowed")
        return

    # Validate owner_id & session ownership before accepting
    if not owner_id or not owner_id.strip():
        await websocket.close(code=1008, reason="owner_id is required")
        return
    clean_owner = owner_id.strip()

    session_factory = getattr(websocket.app.state, "session_factory", async_session_factory)
    async with session_factory() as db:
        try:
            sess = await StoryService.get_session(db, session_id, owner_id=clean_owner)
        except StoryVerseError:
            await websocket.close(code=1008, reason="Session not found")
            return

    await websocket.accept()
    await websocket.send_json(
        {
            "type": "connected",
            "session_id": sess.id,
            "state_version": sess.current_state_version,
            "is_mock_mode": settings.llm_provider.lower() == "mock",
        }
    )

    turn_service: TurnService = websocket.app.state.turn_service
    active_task: asyncio.Task[Any] | None = None

    async def safe_send(payload: dict[str, Any]) -> None:
        try:
            await websocket.send_json(payload)
        except Exception:
            # Client disconnected mid-stream; TurnService still handles cancellation/commit safely
            pass

    try:
        while True:
            raw_text = await websocket.receive_text()
            try:
                data = json.loads(raw_text)
            except json.JSONDecodeError:
                await safe_send(
                    {"type": "error", "code": "invalid_json", "error": "Malformed JSON"}
                )
                continue

            if not isinstance(data, dict):
                await safe_send(
                    {"type": "error", "code": "invalid_event", "error": "Expected JSON object"}
                )
                continue

            event_type = data.get("type")
            if event_type == "ping":
                await safe_send({"type": "pong"})
                continue

            if event_type == "cancel_turn":
                turn_id = data.get("turn_id")
                if isinstance(turn_id, str) and turn_id:
                    try:
                        await turn_service.cancel_turn(session_id, turn_id, owner_id=owner_id)
                    except StoryVerseError as exc:
                        await safe_send({"type": "error", "code": exc.code, "error": exc.message})
                continue

            if event_type != "submit_turn":
                await safe_send(
                    {
                        "type": "error",
                        "code": "unsupported_event",
                        "error": f"Unsupported event type '{event_type}'",
                    }
                )
                continue

            try:
                payload = TurnSubmitPayload(
                    client_request_id=data.get("client_request_id", ""),
                    user_input=data.get("user_input", ""),
                    target_character_id=data.get("target_character_id"),
                )
            except PydanticValidationError as exc:
                await safe_send(
                    {
                        "type": "error",
                        "code": "validation_error",
                        "error": exc.errors()[0].get("msg", "Invalid turn payload"),
                    }
                )
                continue

            if active_task is not None and not active_task.done():
                await safe_send(
                    {
                        "type": "error",
                        "code": "conflict",
                        "error": "Another turn is currently streaming on this connection",
                    }
                )
                continue

            async def _run_turn(turn_payload: TurnSubmitPayload = payload) -> None:
                try:
                    await turn_service.execute_turn(
                        session_id=session_id,
                        payload=turn_payload,
                        emit=safe_send,
                        owner_id=owner_id,
                    )
                except StoryVerseError as exc:
                    await safe_send({"type": "error", "code": exc.code, "error": exc.message})
                except Exception:
                    logger.exception(
                        "Unhandled error in WS turn task", extra={"session_id": session_id}
                    )
                    await safe_send(
                        {
                            "type": "error",
                            "code": "internal_error",
                            "error": "Internal error while processing turn",
                        }
                    )

            active_task = asyncio.create_task(_run_turn())

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected", extra={"session_id": session_id})

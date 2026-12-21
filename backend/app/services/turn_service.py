import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.config import Settings
from app.core.exceptions import (
    ConflictError,
    NarrativeConstraintError,
    NotFoundError,
    ProviderError,
    ProviderTimeoutError,
    ValidationError,
)
from app.llm.base import LLMProvider, LLMUsage
from app.llm.pricing import calculate_token_cost
from app.llm.stream_parser import (
    SpeakerCompleted,
    SpeakerStarted,
    StreamProtocolParser,
    TextDelta,
)
from app.memory.context_builder import ContextBuilder, ContextMessage
from app.memory.state_manager import StateManager
from app.memory.suggestion_validator import SuggestionValidator
from app.memory.summarizer import SummarizationService
from app.models.session import (
    ConversationSummary,
    LLMUsageRecord,
    Message,
    StoryEvent,
    StorySession,
    StoryState,
    Turn,
    TurnStatus,
)
from app.models.story import Character, Story
from app.schemas.turn import TurnSubmitPayload

logger = logging.getLogger(__name__)

EventCallback = Callable[[dict[str, Any]], Awaitable[None]]


class TurnCancellationRegistry:
    """In-process registry for cancelling active streaming turns."""

    def __init__(self) -> None:
        self._cancelled: set[str] = set()

    def cancel(self, turn_id: str) -> None:
        self._cancelled.add(turn_id)

    def is_cancelled(self, turn_id: str) -> bool:
        return turn_id in self._cancelled

    def clear(self, turn_id: str) -> None:
        self._cancelled.discard(turn_id)


cancellation_registry = TurnCancellationRegistry()


class TurnService:
    """
    Coordinates idempotent turn reservation, context building, streaming AI
    generation, state validation, and transactional commit without holding
    database connections open during LLM calls.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        provider: LLMProvider,
    ) -> None:
        self.session_factory = session_factory
        self.settings = settings
        self.provider = provider
        self.context_builder = ContextBuilder(
            token_budget=settings.context_token_budget,
            recent_window=settings.recent_message_window,
        )
        self.summarizer = SummarizationService(settings=settings, provider=provider)

    async def execute_turn(
        self,
        session_id: str,
        payload: TurnSubmitPayload,
        emit: EventCallback,
        owner_id: str | None = None,
    ) -> Turn:
        user_input = payload.user_input.strip()
        if not user_input:
            raise ValidationError("Message cannot be empty")
        if len(user_input) > self.settings.max_user_message_chars:
            max_chars = self.settings.max_user_message_chars
            raise ValidationError(
                f"Message exceeds maximum length of {max_chars} characters"
            )

        # Phase 1: Short DB transaction for idempotency check + atomic turn reservation
        prep = await self._reserve_and_prepare(
            session_id=session_id,
            payload=payload,
            user_input=user_input,
            owner_id=owner_id,
        )

        if prep["mode"] == "replay":
            turn: Turn = prep["turn"]
            await emit(
                {
                    "type": "turn_started",
                    "turn_id": turn.id,
                    "client_request_id": turn.client_request_id,
                    "replayed": True,
                }
            )
            for msg in prep["messages"]:
                if msg.role == "user":
                    continue
                await emit(
                    {
                        "type": "speaker_started",
                        "turn_id": turn.id,
                        "speaker": msg.speaker_name,
                        "character_id": msg.character_id,
                    }
                )
                await emit(
                    {
                        "type": "token",
                        "turn_id": turn.id,
                        "speaker": msg.speaker_name,
                        "text": msg.content,
                    }
                )
                await emit(
                    {
                        "type": "speaker_completed",
                        "turn_id": turn.id,
                        "speaker": msg.speaker_name,
                        "content": msg.content,
                    }
                )
            await emit(
                {
                    "type": "state_updated",
                    "turn_id": turn.id,
                    "version": prep["state"].version,
                    "state": prep["state"].state_data,
                }
            )
            await emit(
                {
                    "type": "turn_completed",
                    "turn_id": turn.id,
                    "state_version": prep["state"].version,
                    "suggested_actions": turn.suggested_actions,
                    "replayed": True,
                }
            )
            return turn

        if prep["mode"] == "in_progress":
            turn = prep["turn"]
            raise ConflictError(
                f"Request '{payload.client_request_id}' is already processing (turn {turn.id})"
            )

        turn_id: str = prep["turn_id"]
        expected_version: int = prep["expected_version"]
        state_data: dict[str, Any] = prep["state_data"]
        characters_by_name: dict[str, Character] = prep["characters_by_name"]
        context_result = prep["context_result"]
        summarized_count: int = prep["summarized_count"]

        await emit(
            {
                "type": "turn_started",
                "turn_id": turn_id,
                "client_request_id": payload.client_request_id,
                "replayed": False,
            }
        )

        # Phase 2: Stream AI generation with NO DB transaction held open
        valid_speakers = {"Narrator", *characters_by_name.keys()}
        parser = StreamProtocolParser(valid_speakers=valid_speakers)
        generated_segments: list[tuple[str, str]] = []
        usage: LLMUsage | None = None
        validated_suggestions: list[str] = []

        try:
            async for chunk in self.provider.stream_chat(
                messages=context_result.messages,
                max_tokens=self.settings.max_output_tokens,
            ):
                if cancellation_registry.is_cancelled(turn_id):
                    await self._mark_turn_terminal(
                        session_id=session_id,
                        turn_id=turn_id,
                        status=TurnStatus.CANCELLED,
                        error_message="Turn cancelled by user",
                        error_code="cancelled",
                        context_count=context_result.included_recent_count,
                        summarized_count=summarized_count,
                    )
                    await emit({"type": "turn_cancelled", "turn_id": turn_id})
                    return await self._get_turn(turn_id)

                if chunk.text:
                    for evt in parser.feed(chunk.text):
                        await self._dispatch_parser_event(
                            evt, turn_id, characters_by_name, generated_segments, emit
                        )
                if chunk.usage is not None:
                    usage = chunk.usage

            end_events, parsed_output = parser.finish()
            for evt in end_events:
                await self._dispatch_parser_event(
                    evt, turn_id, characters_by_name, generated_segments, emit
                )

            if not generated_segments:
                raise ProviderError("AI provider returned an empty narrative response")

            try:
                new_state, event_descriptions = StateManager.apply_patch(
                    current_state=state_data,
                    patch=parsed_output.state_patch,
                    valid_character_names=set(characters_by_name.keys()),
                )
                StateManager.validate_semantic_consistency(generated_segments, new_state)
                validated_suggestions = SuggestionValidator.filter_and_backfill(
                    raw_suggestions=parsed_output.raw_suggestions,
                    state_data=new_state,
                    valid_character_names=set(characters_by_name.keys()),
                )
            except NarrativeConstraintError as constraint_exc:
                # In-world prerequisite failed: convert to an immersive narrative outcome
                # without corrupting state or showing a technical error banner.
                new_state = state_data
                event_descriptions = []
                generated_segments = self._build_constraint_narrative(
                    constraint_exc, characters_by_name
                )
                validated_suggestions = SuggestionValidator.filter_and_backfill(
                    raw_suggestions=[],
                    state_data=new_state,
                    valid_character_names=set(characters_by_name.keys()),
                )
                await emit(
                    {
                        "type": "narrative_correction",
                        "turn_id": turn_id,
                        "segments": [
                            {
                                "speaker": spk,
                                "character_id": (
                                    characters_by_name[spk].id
                                    if spk in characters_by_name
                                    else None
                                ),
                                "content": txt,
                            }
                            for spk, txt in generated_segments
                        ],
                    }
                )

        except (ProviderError, ProviderTimeoutError, ValidationError, ValueError) as exc:
            err_msg = str(exc)
            err_code = getattr(exc, "code", "invalid_ai_output")
            await self._mark_turn_terminal(
                session_id=session_id,
                turn_id=turn_id,
                status=TurnStatus.FAILED,
                error_message=err_msg,
                error_code=err_code,
                context_count=context_result.included_recent_count,
                summarized_count=summarized_count,
            )
            await emit(
                {
                    "type": "turn_failed",
                    "turn_id": turn_id,
                    "error": err_msg,
                    "code": err_code,
                }
            )
            return await self._get_turn(turn_id)
        except Exception as exc:
            logger.exception("Unexpected error during turn generation", extra={"turn_id": turn_id})
            await self._mark_turn_terminal(
                session_id=session_id,
                turn_id=turn_id,
                status=TurnStatus.FAILED,
                error_message="Unexpected internal error during generation",
                error_code="internal_error",
                context_count=context_result.included_recent_count,
                summarized_count=summarized_count,
            )
            await emit(
                {
                    "type": "turn_failed",
                    "turn_id": turn_id,
                    "error": "Unexpected internal error during generation",
                    "code": "internal_error",
                }
            )
            raise exc
        finally:
            cancellation_registry.clear(turn_id)

        # Phase 3: Short DB transaction to atomically commit messages, state, and usage
        committed_version = await self._commit_turn(
            session_id=session_id,
            turn_id=turn_id,
            expected_version=expected_version,
            user_input=user_input,
            generated_segments=generated_segments,
            characters_by_name=characters_by_name,
            new_state=new_state,
            event_descriptions=event_descriptions,
            suggested_actions=validated_suggestions,
            usage=usage,
            context_count=context_result.included_recent_count,
            summarized_count=summarized_count,
        )

        await emit(
            {
                "type": "state_updated",
                "turn_id": turn_id,
                "version": committed_version,
                "state": new_state,
            }
        )
        await emit(
            {
                "type": "turn_completed",
                "turn_id": turn_id,
                "state_version": committed_version,
                "suggested_actions": validated_suggestions,
                "replayed": False,
            }
        )

        # Schedule background summarization outside the critical response path
        asyncio.create_task(self._run_background_summary(session_id))
        return await self._get_turn(turn_id)

    async def cancel_turn(
        self, session_id: str, turn_id: str, owner_id: str | None = None
    ) -> Turn:
        async with self.session_factory() as db:
            session = await db.scalar(select(StorySession).where(StorySession.id == session_id))
            if session is None or (owner_id is not None and session.owner_id != owner_id):
                raise NotFoundError(f"Session '{session_id}' not found")
            turn = await db.scalar(
                select(Turn).where(Turn.id == turn_id, Turn.session_id == session_id)
            )
            if turn is None:
                raise NotFoundError(f"Turn '{turn_id}' not found")
            if turn.status in (TurnStatus.PENDING.value, TurnStatus.GENERATING.value):
                cancellation_registry.cancel(turn_id)
            return turn

    async def _reserve_and_prepare(
        self,
        *,
        session_id: str,
        payload: TurnSubmitPayload,
        user_input: str,
        owner_id: str | None,
    ) -> dict[str, Any]:
        async with self.session_factory() as db:
            session = await db.scalar(select(StorySession).where(StorySession.id == session_id))
            if session is None or (owner_id is not None and session.owner_id != owner_id):
                raise NotFoundError(f"Session '{session_id}' not found")

            story = await db.scalar(
                select(Story)
                .options(selectinload(Story.characters))
                .where(Story.id == session.story_id)
            )
            if story is None:
                raise NotFoundError("Story not found")

            characters_by_id = {c.id: c for c in story.characters}
            characters_by_name = {c.name: c for c in story.characters}

            target_character: Character | None = None
            if payload.target_character_id:
                target_character = characters_by_id.get(payload.target_character_id)
                if target_character is None:
                    raise ValidationError(
                        f"Character '{payload.target_character_id}' does not belong to this story"
                    )

            # Idempotency check
            existing_turn = await db.scalar(
                select(Turn).where(
                    Turn.session_id == session_id,
                    Turn.client_request_id == payload.client_request_id,
                )
            )
            if existing_turn is not None:
                if existing_turn.status == TurnStatus.COMPLETED.value:
                    msgs = (
                        await db.scalars(
                            select(Message)
                            .where(Message.turn_id == existing_turn.id)
                            .order_by(Message.sequence_num.asc())
                        )
                    ).all()
                    state = await db.scalar(
                        select(StoryState)
                        .where(StoryState.session_id == session_id)
                        .order_by(StoryState.version.desc())
                        .limit(1)
                    )
                    return {
                        "mode": "replay",
                        "turn": existing_turn,
                        "messages": list(msgs),
                        "state": state,
                    }
                if existing_turn.status in (
                    TurnStatus.PENDING.value,
                    TurnStatus.GENERATING.value,
                ):
                    return {"mode": "in_progress", "turn": existing_turn}

            now = datetime.now(UTC)
            turn_id = existing_turn.id if existing_turn is not None else str(uuid.uuid4())
            expires_at = now + timedelta(seconds=self.settings.turn_reservation_ttl_seconds)

            # Atomic session reservation (prevents concurrent turns on the same session)
            res = await db.execute(
                update(StorySession)
                .where(
                    StorySession.id == session_id,
                    or_(
                        StorySession.active_turn_id.is_(None),
                        StorySession.reservation_expires_at < now,
                    ),
                )
                .values(active_turn_id=turn_id, reservation_expires_at=expires_at)
            )
            if res.rowcount == 0:
                await db.rollback()
                raise ConflictError("Another turn is currently in progress for this session")

            expected_version = session.current_state_version
            if existing_turn is not None:
                existing_turn.status = TurnStatus.GENERATING.value
                existing_turn.user_input = user_input
                existing_turn.target_character_id = payload.target_character_id
                existing_turn.expected_state_version = expected_version
                existing_turn.error_message = None
            else:
                db.add(
                    Turn(
                        id=turn_id,
                        session_id=session_id,
                        client_request_id=payload.client_request_id,
                        user_input=user_input,
                        target_character_id=payload.target_character_id,
                        status=TurnStatus.GENERATING.value,
                        expected_state_version=expected_version,
                    )
                )

            latest_state = await db.scalar(
                select(StoryState)
                .where(StoryState.session_id == session_id)
                .order_by(StoryState.version.desc())
                .limit(1)
            )
            state_data = latest_state.state_data if latest_state else dict(story.initial_state)

            latest_summary = await db.scalar(
                select(ConversationSummary)
                .where(ConversationSummary.session_id == session_id)
                .order_by(ConversationSummary.version.desc())
                .limit(1)
            )
            summary_text = latest_summary.summary_text if latest_summary else None
            summarized_count = latest_summary.summarized_message_count if latest_summary else 0
            summarized_up_to_seq = latest_summary.summarized_up_to_seq if latest_summary else 0

            if summarized_up_to_seq > 0:
                recent_db_msgs = (
                    await db.scalars(
                        select(Message)
                        .where(
                            Message.session_id == session_id,
                            Message.is_committed.is_(True),
                            Message.sequence_num > summarized_up_to_seq,
                        )
                        .order_by(Message.sequence_num.asc())
                    )
                ).all()
                recent_msgs = [
                    ContextMessage(
                        role=m.role,
                        speaker_name=m.speaker_name,
                        content=m.content,
                        sequence_num=m.sequence_num,
                    )
                    for m in recent_db_msgs
                ]
            else:
                recent_db_msgs = (
                    await db.scalars(
                        select(Message)
                        .where(Message.session_id == session_id, Message.is_committed.is_(True))
                        .order_by(Message.sequence_num.desc())
                        .limit(self.settings.recent_message_window)
                    )
                ).all()
                recent_msgs = [
                    ContextMessage(
                        role=m.role,
                        speaker_name=m.speaker_name,
                        content=m.content,
                        sequence_num=m.sequence_num,
                    )
                    for m in reversed(recent_db_msgs)
                ]

            context_result = self.context_builder.build(
                story=story,
                characters=list(story.characters),
                state_data=state_data,
                summary_text=summary_text,
                recent_messages=recent_msgs,
                user_input=user_input,
                target_character=target_character,
                preserve_all_unsummarized=summarized_up_to_seq > 0,
            )

            await db.commit()

            return {
                "mode": "execute",
                "turn_id": turn_id,
                "expected_version": expected_version,
                "state_data": state_data,
                "characters_by_name": characters_by_name,
                "context_result": context_result,
                "summarized_count": summarized_count,
            }

    async def _commit_turn(
        self,
        *,
        session_id: str,
        turn_id: str,
        expected_version: int,
        user_input: str,
        generated_segments: list[tuple[str, str]],
        characters_by_name: dict[str, Character],
        new_state: dict[str, Any],
        event_descriptions: list[str],
        suggested_actions: list[str],
        usage: LLMUsage | None,
        context_count: int,
        summarized_count: int,
    ) -> int:
        async with self.session_factory() as db:
            session = await db.scalar(select(StorySession).where(StorySession.id == session_id))
            if session is None:
                raise NotFoundError("Session disappeared before commit")

            if (
                session.active_turn_id != turn_id
                or session.current_state_version != expected_version
            ):
                raise ConflictError("Turn reservation expired or state was modified concurrently")

            max_seq = (
                await db.scalar(
                    select(func.max(Message.sequence_num)).where(Message.session_id == session_id)
                )
                or 0
            )
            next_seq = max_seq + 1

            # Persist user message
            db.add(
                Message(
                    session_id=session_id,
                    turn_id=turn_id,
                    sequence_num=next_seq,
                    role="user",
                    speaker_name="Player",
                    content=user_input,
                    is_committed=True,
                )
            )
            next_seq += 1

            # Persist AI speaker segments in exact order
            for speaker_name, content in generated_segments:
                char = characters_by_name.get(speaker_name)
                db.add(
                    Message(
                        session_id=session_id,
                        turn_id=turn_id,
                        sequence_num=next_seq,
                        role="character" if char else "narrator",
                        character_id=char.id if char else None,
                        speaker_name=speaker_name,
                        content=content,
                        is_committed=True,
                    )
                )
                next_seq += 1

            new_version = expected_version + 1
            db.add(
                StoryState(
                    session_id=session_id,
                    version=new_version,
                    turn_id=turn_id,
                    state_data=new_state,
                )
            )

            for desc in event_descriptions:
                db.add(
                    StoryEvent(
                        session_id=session_id,
                        turn_id=turn_id,
                        event_type="state_change",
                        description=desc,
                        metadata_json={"state_version": new_version},
                    )
                )

            if usage is not None:
                est_cost = calculate_token_cost(
                    model=self.provider.model_name,
                    input_tokens=usage.input_tokens,
                    cached_input_tokens=usage.cached_input_tokens,
                    output_tokens=usage.output_tokens,
                    settings=self.settings,
                    is_summary=False,
                )
                db.add(
                    LLMUsageRecord(
                        session_id=session_id,
                        turn_id=turn_id,
                        operation="turn",
                        provider=self.provider.provider_name,
                        model=self.provider.model_name,
                        input_tokens=usage.input_tokens,
                        cached_input_tokens=usage.cached_input_tokens,
                        output_tokens=usage.output_tokens,
                        total_tokens=usage.total_tokens,
                        is_estimated=usage.is_estimated,
                        ttft_ms=usage.ttft_ms,
                        latency_ms=usage.latency_ms,
                        estimated_cost_usd=est_cost,
                        context_message_count=context_count,
                        summarized_message_count=summarized_count,
                        success=True,
                    )
                )

            now = datetime.now(UTC)
            await db.execute(
                update(Turn)
                .where(Turn.id == turn_id)
                .values(
                    status=TurnStatus.COMPLETED.value,
                    resulting_state_version=new_version,
                    suggested_actions=suggested_actions,
                    completed_at=now,
                )
            )
            await db.execute(
                update(StorySession)
                .where(StorySession.id == session_id, StorySession.active_turn_id == turn_id)
                .values(
                    current_state_version=new_version,
                    active_turn_id=None,
                    reservation_expires_at=None,
                    last_played_at=now,
                )
            )
            await db.commit()
            return new_version

    async def _mark_turn_terminal(
        self,
        *,
        session_id: str,
        turn_id: str,
        status: TurnStatus,
        error_message: str,
        error_code: str,
        context_count: int,
        summarized_count: int,
    ) -> None:
        async with self.session_factory() as db:
            now = datetime.now(UTC)
            await db.execute(
                update(Turn)
                .where(Turn.id == turn_id)
                .values(
                    status=status.value,
                    error_message=error_message[:500],
                    completed_at=now,
                )
            )
            await db.execute(
                update(StorySession)
                .where(StorySession.id == session_id, StorySession.active_turn_id == turn_id)
                .values(active_turn_id=None, reservation_expires_at=None)
            )
            db.add(
                LLMUsageRecord(
                    session_id=session_id,
                    turn_id=turn_id,
                    operation="turn",
                    provider=self.provider.provider_name,
                    model=self.provider.model_name,
                    input_tokens=0,
                    output_tokens=0,
                    total_tokens=0,
                    is_estimated=True,
                    latency_ms=0,
                    context_message_count=context_count,
                    summarized_message_count=summarized_count,
                    success=False,
                    error_code=error_code,
                )
            )
            await db.commit()

    async def _get_turn(self, turn_id: str) -> Turn:
        async with self.session_factory() as db:
            turn = await db.scalar(select(Turn).where(Turn.id == turn_id))
            if turn is None:
                raise NotFoundError(f"Turn '{turn_id}' not found")
            return turn

    async def _run_background_summary(self, session_id: str) -> None:
        try:
            async with self.session_factory() as db:
                await self.summarizer.maybe_summarize_session(db, session_id)
        except Exception as exc:
            logger.warning(
                "Background summarization task error",
                extra={"session_id": session_id},
                exc_info=exc,
            )

    @staticmethod
    async def _dispatch_parser_event(
        evt: SpeakerStarted | TextDelta | SpeakerCompleted,
        turn_id: str,
        characters_by_name: dict[str, Character],
        generated_segments: list[tuple[str, str]],
        emit: EventCallback,
    ) -> None:
        if isinstance(evt, SpeakerStarted):
            char = characters_by_name.get(evt.speaker)
            await emit(
                {
                    "type": "speaker_started",
                    "turn_id": turn_id,
                    "speaker": evt.speaker,
                    "character_id": char.id if char else None,
                }
            )
        elif isinstance(evt, TextDelta):
            await emit(
                {
                    "type": "token",
                    "turn_id": turn_id,
                    "speaker": evt.speaker,
                    "text": evt.text,
                }
            )
        elif isinstance(evt, SpeakerCompleted):
            if evt.full_text:
                generated_segments.append((evt.speaker, evt.full_text))
                await emit(
                    {
                        "type": "speaker_completed",
                        "turn_id": turn_id,
                        "speaker": evt.speaker,
                        "content": evt.full_text,
                    }
                )

    @staticmethod
    def _build_constraint_narrative(
        exc: NarrativeConstraintError,
        characters_by_name: dict[str, Character],
    ) -> list[tuple[str, str]]:
        item = exc.missing_item or "the item you need"
        holder = exc.held_by
        if holder and holder in characters_by_name:
            return [
                (
                    "Narrator",
                    (
                        f"You reach into your pocket, only to remember that "
                        f"{holder} still holds the {item}."
                    ),
                ),
                (
                    holder,
                    (
                        f'"Looking for the {item}? Just say the word if you want '
                        f'it back or want me to use it."'
                    ),
                ),
            ]
        return [
            (
                "Narrator",
                (
                    f"You attempt the action, but quickly realize you do not have "
                    f"the {item} to carry it out."
                ),
            )
        ]

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import Settings
from app.core.exceptions import NotFoundError, ValidationError
from app.memory.suggestion_validator import SuggestionValidator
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
from app.schemas.story import CharacterCreate, SessionCreate, SessionRead, StoryCreate
from app.schemas.turn import SessionInspectorRead, UsageRecordRead


class StoryService:
    """Handles stories, characters, sessions, and inspector read queries."""

    @staticmethod
    async def list_stories(
        db: AsyncSession, owner_id: str | None = None
    ) -> list[Story]:
        stmt = (
            select(Story)
            .options(selectinload(Story.characters))
            .order_by(Story.is_template.desc(), Story.created_at.asc())
        )
        if owner_id:
            stmt = stmt.where(or_(Story.is_template.is_(True), Story.owner_id == owner_id))
        result = await db.scalars(stmt)
        return list(result.all())

    @staticmethod
    async def get_story(
        db: AsyncSession, story_id: str, owner_id: str | None = None
    ) -> Story:
        story = await db.scalar(
            select(Story)
            .options(selectinload(Story.characters))
            .where(Story.id == story_id)
        )
        if story is None:
            raise NotFoundError(f"Story '{story_id}' not found")
        if owner_id and not story.is_template and story.owner_id != owner_id:
            raise NotFoundError(f"Story '{story_id}' not found")
        return story

    @staticmethod
    async def create_story(
        db: AsyncSession, payload: StoryCreate, owner_id: str | None = None
    ) -> Story:
        char_states = {
            c.name: {
                "location": payload.starting_location,
                "trust": c.initial_trust,
                "alive": True,
                "stance": c.role,
            }
            for c in payload.characters
        }
        item_owners = {item: "Player" for item in payload.starting_inventory}
        initial_state: dict[str, Any] = {
            "chapter": 1,
            "location": payload.starting_location,
            "inventory": list(payload.starting_inventory),
            "item_owners": item_owners,
            "world_facts": [payload.premise],
            "character_states": char_states,
            "active_quests": list(payload.starting_quests),
            "completed_events": [],
            "player_decisions": [],
            "flags": {},
        }

        effective_owner = (owner_id or payload.owner_id or "anonymous").strip()
        story = Story(
            title=payload.title.strip(),
            genre=payload.genre.strip(),
            premise=payload.premise.strip(),
            opening_narration=payload.opening_narration.strip(),
            initial_state=initial_state,
            is_template=False,
            owner_id=effective_owner,
        )
        db.add(story)
        await db.flush()

        for c in payload.characters:
            db.add(
                Character(
                    story_id=story.id,
                    name=c.name.strip(),
                    role=c.role.strip(),
                    personality=c.personality.strip(),
                    motivation=c.motivation.strip(),
                    speaking_style=c.speaking_style.strip(),
                    knowledge_boundary=c.knowledge_boundary.strip(),
                    initial_trust=c.initial_trust,
                    accent_color=c.accent_color,
                )
            )

        await db.commit()
        return await StoryService.get_story(db, story.id, owner_id=effective_owner)

    @staticmethod
    async def list_characters(
        db: AsyncSession, story_id: str, owner_id: str | None = None
    ) -> list[Character]:
        await StoryService.get_story(db, story_id, owner_id=owner_id)
        result = await db.scalars(
            select(Character)
            .where(Character.story_id == story_id)
            .order_by(Character.created_at.asc())
        )
        return list(result.all())

    @staticmethod
    async def create_character(
        db: AsyncSession,
        story_id: str,
        payload: CharacterCreate,
        owner_id: str | None = None,
    ) -> Character:
        story = await StoryService.get_story(db, story_id, owner_id=owner_id)
        if story.is_template:
            raise ValidationError("Shared story templates cannot be modified")
        character = Character(
            story_id=story_id,
            name=payload.name.strip(),
            role=payload.role.strip(),
            personality=payload.personality.strip(),
            motivation=payload.motivation.strip(),
            speaking_style=payload.speaking_style.strip(),
            knowledge_boundary=payload.knowledge_boundary.strip(),
            initial_trust=payload.initial_trust,
            accent_color=payload.accent_color,
        )
        db.add(character)
        await db.commit()
        await db.refresh(character)
        return character

    @staticmethod
    async def create_session(
        db: AsyncSession,
        story_id: str,
        payload: SessionCreate,
        owner_id: str | None = None,
    ) -> StorySession:
        story = await StoryService.get_story(db, story_id, owner_id=owner_id)
        session = StorySession(
            story_id=story.id,
            owner_id=payload.owner_id.strip(),
            title=(payload.title or story.title).strip(),
            current_state_version=1,
        )
        db.add(session)
        await db.flush()

        db.add(
            StoryState(
                session_id=session.id,
                version=1,
                state_data=dict(story.initial_state),
            )
        )
        db.add(
            Message(
                session_id=session.id,
                sequence_num=1,
                role="narrator",
                speaker_name="Narrator",
                content=story.opening_narration,
                is_committed=True,
            )
        )
        await db.commit()
        await db.refresh(session)
        return session

    @staticmethod
    async def list_sessions(
        db: AsyncSession, owner_id: str | None = None
    ) -> list[SessionRead]:
        stmt = (
            select(StorySession, Story.title, Story.genre)
            .join(Story, StorySession.story_id == Story.id)
            .order_by(StorySession.last_played_at.desc())
        )
        if owner_id:
            stmt = stmt.where(StorySession.owner_id == owner_id)
        rows = (await db.execute(stmt)).all()
        return [
            SessionRead(
                id=sess.id,
                story_id=sess.story_id,
                owner_id=sess.owner_id,
                title=sess.title,
                current_state_version=sess.current_state_version,
                last_played_at=sess.last_played_at,
                created_at=sess.created_at,
                story_title=story_title,
                story_genre=story_genre,
            )
            for sess, story_title, story_genre in rows
        ]

    @staticmethod
    async def get_session(
        db: AsyncSession, session_id: str, owner_id: str | None = None
    ) -> StorySession:
        session = await db.scalar(select(StorySession).where(StorySession.id == session_id))
        if session is None:
            raise NotFoundError(f"Session '{session_id}' not found")
        if owner_id is not None and session.owner_id != owner_id:
            raise NotFoundError(f"Session '{session_id}' not found")
        return session

    @staticmethod
    async def list_messages(
        db: AsyncSession,
        session_id: str,
        owner_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
        tail: bool = False,
    ) -> list[Message]:
        await StoryService.get_session(db, session_id, owner_id=owner_id)
        if tail:
            result = await db.scalars(
                select(Message)
                .where(Message.session_id == session_id, Message.is_committed.is_(True))
                .order_by(Message.sequence_num.desc())
                .offset(offset)
                .limit(limit)
            )
            return list(reversed(list(result.all())))
        result = await db.scalars(
            select(Message)
            .where(Message.session_id == session_id, Message.is_committed.is_(True))
            .order_by(Message.sequence_num.asc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.all())

    @staticmethod
    async def get_latest_state(
        db: AsyncSession, session_id: str, owner_id: str | None = None
    ) -> StoryState:
        await StoryService.get_session(db, session_id, owner_id=owner_id)
        state = await db.scalar(
            select(StoryState)
            .where(StoryState.session_id == session_id)
            .order_by(StoryState.version.desc())
            .limit(1)
        )
        if state is None:
            raise NotFoundError(f"State for session '{session_id}' not found")
        return state

    @staticmethod
    async def get_usage_records(
        db: AsyncSession, session_id: str, owner_id: str | None = None, limit: int = 20
    ) -> list[LLMUsageRecord]:
        await StoryService.get_session(db, session_id, owner_id=owner_id)
        result = await db.scalars(
            select(LLMUsageRecord)
            .where(LLMUsageRecord.session_id == session_id)
            .order_by(LLMUsageRecord.created_at.desc())
            .limit(limit)
        )
        return list(result.all())

    @staticmethod
    async def get_inspector(
        db: AsyncSession,
        session_id: str,
        settings: Settings,
        owner_id: str | None = None,
    ) -> SessionInspectorRead:
        session = await StoryService.get_session(db, session_id, owner_id=owner_id)
        state = await StoryService.get_latest_state(db, session_id, owner_id=owner_id)

        total_messages = (
            await db.scalar(
                select(func.count(Message.id)).where(
                    Message.session_id == session_id, Message.is_committed.is_(True)
                )
            )
            or 0
        )

        latest_summary = await db.scalar(
            select(ConversationSummary)
            .where(ConversationSummary.session_id == session_id)
            .order_by(ConversationSummary.version.desc())
            .limit(1)
        )

        events = (
            await db.scalars(
                select(StoryEvent)
                .where(StoryEvent.session_id == session_id)
                .order_by(StoryEvent.created_at.desc())
                .limit(10)
            )
        ).all()

        usage_records = await StoryService.get_usage_records(
            db, session_id, owner_id=owner_id, limit=15
        )

        agg = (
            await db.execute(
                select(
                    func.coalesce(func.sum(LLMUsageRecord.input_tokens), 0),
                    func.coalesce(func.sum(LLMUsageRecord.cached_input_tokens), 0),
                    func.coalesce(func.sum(LLMUsageRecord.output_tokens), 0),
                    func.sum(LLMUsageRecord.estimated_cost_usd),
                ).where(LLMUsageRecord.session_id == session_id)
            )
        ).one()

        all_usage = (
            await db.scalars(
                select(LLMUsageRecord).where(LLMUsageRecord.session_id == session_id)
            )
        ).all()
        # Locally computed costs from token counts + pricing table are always estimates;
        # billed_cost_usd is reserved strictly for explicit monetary charges reported by a provider.
        est_parts = [
            u.estimated_cost_usd
            for u in all_usage
            if u.estimated_cost_usd is not None
        ]
        has_estimated = any(u.is_estimated for u in all_usage)

        last_turn_usage = next(
            (u for u in usage_records if u.operation == "turn" and u.success),
            None,
        )

        last_completed_turn = await db.scalar(
            select(Turn)
            .where(Turn.session_id == session_id, Turn.status == TurnStatus.COMPLETED.value)
            .order_by(Turn.created_at.desc())
            .limit(1)
        )
        story = await StoryService.get_story(db, session.story_id, owner_id=owner_id)
        valid_char_names = {c.name for c in story.characters}
        raw_suggestions = (
            list(last_completed_turn.suggested_actions)
            if last_completed_turn and last_completed_turn.suggested_actions
            else []
        )
        last_suggested_actions = SuggestionValidator.filter_and_backfill(
            raw_suggestions=raw_suggestions,
            state_data=state.state_data,
            valid_character_names=valid_char_names,
        )

        return SessionInspectorRead(
            session_id=session.id,
            state_version=state.version,
            state_data=state.state_data,
            recent_events=[
                {
                    "id": e.id,
                    "event_type": e.event_type,
                    "description": e.description,
                    "created_at": e.created_at.isoformat(),
                }
                for e in events
            ],
            total_messages=int(total_messages),
            recent_context_window=settings.recent_message_window,
            summarized_message_count=(
                latest_summary.summarized_message_count if latest_summary else 0
            ),
            summary_text=latest_summary.summary_text if latest_summary else None,
            provider=settings.llm_provider,
            model=settings.llm_model if settings.llm_provider != "mock" else "storyverse-mock-v1",
            is_mock_mode=settings.llm_provider.lower() == "mock",
            total_input_tokens=int(agg[0] or 0),
            total_cached_input_tokens=int(agg[1] or 0),
            total_output_tokens=int(agg[2] or 0),
            last_ttft_ms=last_turn_usage.ttft_ms if last_turn_usage else None,
            last_latency_ms=last_turn_usage.latency_ms if last_turn_usage else None,
            total_estimated_cost_usd=float(agg[3]) if agg[3] is not None else None,
            billed_cost_usd=None,
            estimated_only_cost_usd=round(sum(est_parts), 8) if est_parts else None,
            has_estimated_usage=has_estimated,
            last_suggested_actions=last_suggested_actions,
            recent_usage=[UsageRecordRead.model_validate(u) for u in usage_records],
        )

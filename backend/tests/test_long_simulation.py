import pytest
from sqlalchemy import select

from app.config import Settings
from app.llm.mock_provider import MockLLMProvider
from app.memory.summarizer import SummarizationService
from app.models.session import ConversationSummary, LLMUsageRecord, Message
from app.schemas.story import SessionCreate
from app.schemas.turn import TurnSubmitPayload
from app.seed import DROWNED_ARCHIVE_ID
from app.services.story_service import StoryService
from app.services.turn_service import TurnService


async def _noop_emit(_ev: dict) -> None:
    return None


@pytest.mark.asyncio
async def test_100_turn_long_conversation_simulation(session_factory) -> None:
    """
    Repeatable 100-turn simulation verifying:
    - Bounded recent-message context window
    - Contiguous message sequence ordering
    - Monotonic state versioning
    - Rolling summarization without re-summarizing already compressed messages
    """
    settings = Settings(
        app_env="test",
        llm_provider="mock",
        recent_message_window=8,
        summary_trigger_threshold=6,
        context_token_budget=3500,
    )
    provider = MockLLMProvider(chunk_size=64, chunk_delay_s=0.0)
    turn_service = TurnService(
        session_factory=session_factory,
        settings=settings,
        provider=provider,
    )
    summarizer = SummarizationService(settings=settings, provider=provider)

    async with session_factory() as db:
        session = await StoryService.create_session(
            db, DROWNED_ARCHIVE_ID, SessionCreate(owner_id="sim_user", title="100-Turn Sim")
        )
        session_id = session.id

    for i in range(1, 101):
        prompt = (
            "Ask Mira about the inscription."
            if i % 2 == 0
            else "Ask Rowan about the tide."
        )
        turn = await turn_service.execute_turn(
            session_id=session_id,
            payload=TurnSubmitPayload(
                client_request_id=f"sim-req-{i}",
                user_input=f"Turn {i}: {prompt}",
            ),
            emit=_noop_emit,
        )
        assert turn.resulting_state_version == i + 1

        # Run summarizer deterministically in-line during simulation to verify thresholds
        async with session_factory() as db:
            await summarizer.maybe_summarize_session(db, session_id)

    async with session_factory() as db:
        msgs = (
            await db.scalars(
                select(Message)
                .where(Message.session_id == session_id)
                .order_by(Message.sequence_num.asc())
            )
        ).all()
        # 1 opening narration + 100 * (1 user + 1 AI speaker) = 201 messages
        assert len(msgs) == 201
        assert [m.sequence_num for m in msgs] == list(range(1, 202))

        latest_summary = await db.scalar(
            select(ConversationSummary)
            .where(ConversationSummary.session_id == session_id)
            .order_by(ConversationSummary.version.desc())
            .limit(1)
        )
        assert latest_summary is not None
        # Recent window of 8 must remain uncompressed
        assert latest_summary.summarized_up_to_seq <= 201 - settings.recent_message_window
        assert latest_summary.summarized_message_count == latest_summary.summarized_up_to_seq

        turn_usages = (
            await db.scalars(
                select(LLMUsageRecord).where(
                    LLMUsageRecord.session_id == session_id,
                    LLMUsageRecord.operation == "turn",
                )
            )
        ).all()
        assert len(turn_usages) == 100
        # Every turn's context_message_count remains bounded (recent window + unsummarized batch)
        max_expected_window = settings.recent_message_window + settings.summary_trigger_threshold
        assert all(u.context_message_count <= max_expected_window for u in turn_usages)

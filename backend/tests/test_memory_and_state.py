from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.config import Settings
from app.core.exceptions import ValidationError
from app.llm.base import LLMProvider, LLMStreamChunk, LLMUsage
from app.llm.mock_provider import MockLLMProvider
from app.memory.context_builder import ContextBuilder, ContextMessage
from app.memory.state_manager import StateManager
from app.memory.summarizer import SummarizationService
from app.models.session import ConversationSummary, Message, StorySession
from app.schemas.story import SessionCreate
from app.schemas.turn import ItemTransfer, StatePatch, TurnSubmitPayload
from app.seed import DROWNED_ARCHIVE_ID
from app.services.story_service import StoryService
from app.services.turn_service import TurnService


@pytest.mark.asyncio
async def test_context_builder_ordering_and_single_user_input(db) -> None:
    story = await StoryService.get_story(db, DROWNED_ARCHIVE_ID)
    builder = ContextBuilder(token_budget=3000, recent_window=3)

    # Provide 5 historical messages out of order; only latest 3 should be kept in ascending order
    recent = [
        ContextMessage(role="user", speaker_name="Player", content="Msg 5", sequence_num=5),
        ContextMessage(role="narrator", speaker_name="Narrator", content="Msg 2", sequence_num=2),
        ContextMessage(role="user", speaker_name="Player", content="Msg 1", sequence_num=1),
        ContextMessage(role="character", speaker_name="Mira", content="Msg 4", sequence_num=4),
        ContextMessage(role="user", speaker_name="Player", content="Msg 3", sequence_num=3),
    ]

    user_input = "CURRENT_UNIQUE_INPUT_XYZ"
    result = builder.build(
        story=story,
        characters=list(story.characters),
        state_data=story.initial_state,
        summary_text="Prior summary text.",
        recent_messages=recent,
        user_input=user_input,
        target_character=story.characters[0],
    )

    assert result.included_recent_count == 3
    # System + 3 recent + 1 current user input = 5 messages
    assert len(result.messages) == 5
    assert result.messages[1]["content"] == "Msg 3"
    assert result.messages[2]["content"] == "[Mira]: Msg 4"
    assert result.messages[3]["content"] == "Msg 5"
    assert result.messages[4] == {"role": "user", "content": user_input}

    # Current user input must appear exactly once
    occurrences = sum(1 for m in result.messages if user_input in m["content"])
    assert occurrences == 1


def test_state_manager_inventory_transfer_and_constraints() -> None:
    initial = {
        "chapter": 1,
        "location": "Archive Entrance",
        "inventory": ["Brass Key"],
        "item_owners": {"Brass Key": "Player"},
        "world_facts": [],
        "character_states": {"Mira": {"trust": 60, "alive": True}},
        "active_quests": [],
        "completed_events": [],
        "player_decisions": [],
        "flags": {"chamber_unlocked": False},
    }

    # Transfer Brass Key to Mira
    new_state, events = StateManager.apply_patch(
        initial,
        StatePatch(
            transfer_items=[ItemTransfer(item="Brass Key", to_owner="Mira")],
            trust_deltas={"Mira": 10},
            player_decision="Gave Brass Key to Mira",
        ),
        valid_character_names={"Mira", "Rowan"},
    )
    assert "Brass Key" not in new_state["inventory"]
    assert new_state["item_owners"]["Brass Key"] == "Mira"
    assert new_state["character_states"]["Mira"]["trust"] == 70
    assert "Gave Brass Key to Mira" in new_state["player_decisions"]
    assert any("Mira" in e for e in events)

    # Attempting to unlock chamber without Brass Key must fail validation
    with pytest.raises(ValidationError, match="without possessing the Brass Key"):
        StateManager.apply_patch(
            new_state,
            StatePatch(flags_set={"chamber_unlocked": True}),
            valid_character_names={"Mira", "Rowan"},
        )

    # Unknown character in trust_deltas must fail validation
    with pytest.raises(ValidationError, match="Unknown character"):
        StateManager.apply_patch(
            new_state,
            StatePatch(trust_deltas={"Ghost": 5}),
            valid_character_names={"Mira", "Rowan"},
        )


@pytest.mark.asyncio
async def test_summarizer_threshold_and_no_duplicate_summarization(db) -> None:
    session = await StoryService.create_session(
        db, DROWNED_ARCHIVE_ID, SessionCreate(owner_id="tester")
    )
    settings = Settings(
        llm_provider="mock",
        recent_message_window=4,
        summary_trigger_threshold=4,
    )
    summarizer = SummarizationService(settings=settings, provider=MockLLMProvider())

    # Add 6 more messages (total 7 including opening narration)
    # 7 - recent_window(4) = 3 eligible (< threshold 4) -> should NOT summarize
    for seq in range(2, 8):
        db.add(
            Message(
                session_id=session.id,
                sequence_num=seq,
                role="user" if seq % 2 == 0 else "narrator",
                speaker_name="Player" if seq % 2 == 0 else "Narrator",
                content=f"Turn content {seq}",
                is_committed=True,
            )
        )
    await db.commit()
    assert await summarizer.maybe_summarize_session(db, session.id) is False

    # Add 2 more messages (total 9; 9 - 4 = 5 eligible >= 4) -> triggers summary up to seq 5
    for seq in range(8, 10):
        db.add(
            Message(
                session_id=session.id,
                sequence_num=seq,
                role="user",
                speaker_name="Player",
                content=f"Turn content {seq}",
                is_committed=True,
            )
        )
    await db.commit()
    assert await summarizer.maybe_summarize_session(db, session.id) is True

    summary_v1 = await db.scalar(
        select(ConversationSummary).where(ConversationSummary.session_id == session.id)
    )
    assert summary_v1 is not None
    assert summary_v1.summarized_up_to_seq == 5
    assert summary_v1.summarized_message_count == 5

    # Calling again immediately must NOT re-summarize the same messages
    assert await summarizer.maybe_summarize_session(db, session.id) is False


@pytest.mark.asyncio
async def test_summarizer_preserves_previous_summary_on_failure(db) -> None:
    session = await StoryService.create_session(
        db, DROWNED_ARCHIVE_ID, SessionCreate(owner_id="tester")
    )
    db.add(
        ConversationSummary(
            session_id=session.id,
            version=1,
            summary_text="Valid earlier summary",
            summarized_up_to_seq=1,
            summarized_message_count=1,
        )
    )
    for seq in range(2, 12):
        db.add(
            Message(
                session_id=session.id,
                sequence_num=seq,
                role="user",
                speaker_name="Player",
                content=f"Event {seq}",
                is_committed=True,
            )
        )
    await db.commit()

    class FailingProvider(LLMProvider):
        provider_name = "failing"
        model_name = "fail-v1"
        is_mock = True

        async def stream_chat(self, messages, max_tokens, model_override=None):
            yield LLMStreamChunk()

        async def complete_chat(
            self, messages, max_tokens, model_override=None
        ) -> tuple[str, LLMUsage]:
            raise RuntimeError("Upstream summary failure")

    settings = Settings(llm_provider="mock", recent_message_window=4, summary_trigger_threshold=4)
    summarizer = SummarizationService(settings=settings, provider=FailingProvider())
    assert await summarizer.maybe_summarize_session(db, session.id) is False

    latest = await db.scalar(
        select(ConversationSummary)
        .where(ConversationSummary.session_id == session.id)
        .order_by(ConversationSummary.version.desc())
    )
    assert latest is not None
    assert latest.summary_text == "Valid earlier summary"


@pytest.mark.asyncio
async def test_no_memory_gap_before_first_summary_and_expired_reservation_recovery(
    session_factory, test_settings
) -> None:
    async with session_factory() as db:
        session = await StoryService.create_session(
            db, DROWNED_ARCHIVE_ID, SessionCreate(owner_id="gap_tester")
        )
        # Add 9 messages (total 10 > recent_message_window=6, but no summary exists yet)
        for seq in range(2, 11):
            db.add(
                Message(
                    session_id=session.id,
                    sequence_num=seq,
                    role="user",
                    speaker_name="Player",
                    content=f"Early clue {seq}",
                    is_committed=True,
                )
            )
        # Also simulate an expired reservation from a crashed worker
        await db.execute(
            update(StorySession)
            .where(StorySession.id == session.id)
            .values(
                active_turn_id="stale-worker-turn",
                reservation_expires_at=datetime.now(UTC) - timedelta(seconds=30),
            )
        )
        await db.commit()
        session_id = session.id

    service = TurnService(session_factory, test_settings, MockLLMProvider())
    prep = await service._reserve_and_prepare(
        session_id=session_id,
        payload=TurnSubmitPayload(client_request_id="rec-1", user_input="Check early clues"),
        user_input="Check early clues",
        owner_id="gap_tester",
    )
    assert prep["mode"] == "execute"
    # All 10 unsummarized messages must be included in context (no gap before first summary!)
    assert prep["context_result"].included_recent_count == 10

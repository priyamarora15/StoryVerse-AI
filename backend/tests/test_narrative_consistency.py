from collections.abc import AsyncIterator

import pytest

from app.core.exceptions import NarrativeConstraintError, ValidationError
from app.llm.base import LLMProvider, LLMStreamChunk, LLMUsage
from app.memory.state_manager import StateManager
from app.memory.suggestion_validator import SuggestionValidator
from app.models.session import TurnStatus
from app.schemas.turn import ItemTransfer, StatePatch, TurnSubmitPayload
from app.seed import DROWNED_ARCHIVE_ID, MIRA_ID
from app.services.turn_service import TurnService


async def _noop_emit(_ev: dict) -> None:
    return None


def test_suggestion_validator_filters_impossible_item_and_reseal_actions() -> None:
    state_mira_holds_key = {
        "inventory": [],
        "item_owners": {"Brass Key": "Mira"},
        "character_states": {"Mira": {"alive": True}, "Rowan": {"alive": True}},
        "flags": {"chamber_unlocked": False},
    }
    raw = [
        "Use the Brass Key to attempt opening the sealed chamber.",
        "Reseal the chamber before the tide rises.",
        "Search the archive vestibule for another entrance.",
    ]
    filtered = SuggestionValidator.filter_and_backfill(
        raw_suggestions=raw,
        state_data=state_mira_holds_key,
        valid_character_names={"Mira", "Rowan"},
    )
    assert all("Use the Brass Key" not in s for s in filtered)
    assert all("Reseal" not in s for s in filtered)
    assert "Search the archive vestibule for another entrance." in filtered
    assert any("Ask Mira" in s for s in filtered)


def test_suggestion_validator_supports_custom_story_items_generically() -> None:
    custom_state = {
        "inventory": [],
        "item_owners": {"Star Prism": "Lyra"},
        "character_states": {"Lyra": {"alive": True}},
        "flags": {},
    }
    raw = [
        {
            "label": "Insert the Star Prism into the astrolabe",
            "requires_player_items": ["Star Prism"],
        },
        "Use the Star Prism on the crystal lens",
        "Ask Lyra about the star charts",
    ]
    filtered = SuggestionValidator.filter_and_backfill(
        raw_suggestions=raw,
        state_data=custom_state,
        valid_character_names={"Lyra"},
    )
    assert all("Insert the Star Prism" not in s for s in filtered)
    assert all("Use the Star Prism" not in s for s in filtered)
    assert "Ask Lyra about the star charts" in filtered
    assert any("Ask Lyra to return the Star Prism" in s for s in filtered)


@pytest.mark.asyncio
async def test_narrative_constraint_returns_in_world_response_not_error(
    client, session_factory, test_settings
) -> None:
    hdr = {"X-Owner-Id": "constraint_tester"}
    s1 = (
        await client.post(
            f"/api/stories/{DROWNED_ARCHIVE_ID}/sessions",
            headers=hdr,
            json={"owner_id": "constraint_tester"},
        )
    ).json()

    class ContradictoryProvider(LLMProvider):
        provider_name = "mock"
        model_name = "contradictory-v1"
        is_mock = True

        async def stream_chat(
            self, messages, max_tokens, model_override=None
        ) -> AsyncIterator[LLMStreamChunk]:
            # First turn: legitimately give key to Mira
            last_user = messages[-1]["content"].lower()
            if "give" in last_user:
                text = (
                    "[[SPEAKER:Mira]]\n"
                    '"I will hold the key safely."\n'
                    '[[STATE]]\n{"transfer_items": [{"item": "Brass Key", "to_owner": "Mira"}]}\n'
                    "[[END_STATE]]\n"
                    '[[SUGGESTIONS]]\n["Use the Brass Key to unlock the chamber"]\n'
                    "[[END_SUGGESTIONS]]"
                )
            else:
                # Model hallucinates unlocking the chamber despite Mira holding the key
                text = (
                    "[[SPEAKER:Narrator]]\n"
                    "You unlock the door!\n"
                    '[[STATE]]\n{"flags_set": {"chamber_unlocked": true}}\n[[END_STATE]]'
                )
            yield LLMStreamChunk(
                text=text,
                usage=LLMUsage(
                    input_tokens=50, output_tokens=30, total_tokens=80, is_estimated=True
                ),
            )

        async def complete_chat(self, messages, max_tokens, model_override=None):
            return "Summary", LLMUsage(input_tokens=10, output_tokens=5, total_tokens=15)

    service = TurnService(session_factory, test_settings, ContradictoryProvider())
    t1 = await service.execute_turn(
        s1["id"],
        TurnSubmitPayload(client_request_id="c1", user_input="Give the Brass Key to Mira"),
        emit=_noop_emit,
    )
    assert t1.status == TurnStatus.COMPLETED.value
    assert all("Use the Brass Key" not in s for s in t1.suggested_actions)

    captured: list[dict] = []

    async def capture(ev: dict) -> None:
        captured.append(ev)

    t2 = await service.execute_turn(
        s1["id"],
        TurnSubmitPayload(client_request_id="c2", user_input="Unlock the chamber"),
        emit=capture,
    )
    assert t2.status == TurnStatus.COMPLETED.value
    assert any(e["type"] == "narrative_correction" for e in captured)
    assert not any(e["type"] == "turn_failed" for e in captured)

    state = (await client.get(f"/api/sessions/{s1['id']}/state", headers=hdr)).json()
    assert state["state_data"]["flags"]["chamber_unlocked"] is False
    assert state["state_data"]["item_owners"]["Brass Key"] == "Mira"


@pytest.mark.asyncio
async def test_full_12_step_key_transfer_return_and_unlock_scenario(
    client, turn_service: TurnService
) -> None:
    hdr = {"X-Owner-Id": "scenario_player"}
    s1 = (
        await client.post(
            f"/api/stories/{DROWNED_ARCHIVE_ID}/sessions",
            headers=hdr,
            json={"owner_id": "scenario_player"},
        )
    ).json()

    # 2. Ask Mira about the sealed chamber
    t1 = await turn_service.execute_turn(
        s1["id"],
        TurnSubmitPayload(
            client_request_id="s-1",
            user_input="Ask Mira about the sealed chamber",
            target_character_id=MIRA_ID,
        ),
        emit=_noop_emit,
    )
    assert t1.status == TurnStatus.COMPLETED.value

    # 3. Give Brass Key to Mira
    t2 = await turn_service.execute_turn(
        s1["id"],
        TurnSubmitPayload(client_request_id="s-2", user_input="Give the Brass Key to Mira"),
        emit=_noop_emit,
    )
    assert t2.status == TurnStatus.COMPLETED.value
    st2 = (await client.get(f"/api/sessions/{s1['id']}/state", headers=hdr)).json()
    assert "Brass Key" not in st2["state_data"]["inventory"]
    assert st2["state_data"]["item_owners"]["Brass Key"] == "Mira"
    assert all("Use the Brass Key" not in a for a in t2.suggested_actions)

    # 6. Attempt to unlock without key -> remains locked
    t3 = await turn_service.execute_turn(
        s1["id"],
        TurnSubmitPayload(client_request_id="s-3", user_input="Unlock the sealed chamber"),
        emit=_noop_emit,
    )
    assert t3.status == TurnStatus.COMPLETED.value
    st3 = (await client.get(f"/api/sessions/{s1['id']}/state", headers=hdr)).json()
    assert st3["state_data"]["flags"]["chamber_unlocked"] is False

    # 8. Ask Mira to return the key -> ownership restored
    t4 = await turn_service.execute_turn(
        s1["id"],
        TurnSubmitPayload(client_request_id="s-4", user_input="Ask Mira to return the Brass Key"),
        emit=_noop_emit,
    )
    assert t4.status == TurnStatus.COMPLETED.value
    st4 = (await client.get(f"/api/sessions/{s1['id']}/state", headers=hdr)).json()
    assert "Brass Key" in st4["state_data"]["inventory"]
    assert st4["state_data"]["item_owners"]["Brass Key"] == "Player"

    # 10. Unlock the chamber -> succeeds
    t5 = await turn_service.execute_turn(
        s1["id"],
        TurnSubmitPayload(client_request_id="s-5", user_input="Unlock the sealed chamber"),
        emit=_noop_emit,
    )
    assert t5.status == TurnStatus.COMPLETED.value
    st5 = (await client.get(f"/api/sessions/{s1['id']}/state", headers=hdr)).json()
    assert st5["state_data"]["flags"]["chamber_unlocked"] is True
    assert "Unlocked the sealed chamber" in st5["state_data"]["completed_events"]
    assert all("sealed chamber" not in q.lower() for q in st5["state_data"]["active_quests"])


def test_multi_item_transfer_single_return_and_atomic_rollback() -> None:
    initial = {
        "chapter": 1,
        "location": "Archive Entrance",
        "inventory": ["Brass Key", "Rusty Crowbar"],
        "item_owners": {"Brass Key": "Player", "Rusty Crowbar": "Player"},
        "world_facts": [],
        "character_states": {"Mira": {"trust": 60, "alive": True}},
        "active_quests": ["Unlock the sealed chamber"],
        "completed_events": [],
        "player_decisions": [],
        "flags": {"chamber_unlocked": False},
    }

    # 1. Transfer two items to Mira in one turn (even if model also puts them in remove_inventory)
    state_both_mira, _ = StateManager.apply_patch(
        initial,
        StatePatch(
            remove_inventory=["Brass Key", "Rusty Crowbar"],
            transfer_items=[
                ItemTransfer(item="Brass Key", to_owner="Mira"),
                ItemTransfer(item="Rusty Crowbar", to_owner="Mira"),
            ],
        ),
        valid_character_names={"Mira", "Rowan"},
    )
    assert state_both_mira["inventory"] == []
    assert state_both_mira["item_owners"]["Brass Key"] == "Mira"
    assert state_both_mira["item_owners"]["Rusty Crowbar"] == "Mira"

    # 2. Return ONLY Brass Key; Rusty Crowbar remains with Mira
    state_one_returned, _ = StateManager.apply_patch(
        state_both_mira,
        StatePatch(
            transfer_items=[
                ItemTransfer(item="Brass Key", to_owner="Player", from_owner="Mira"),
            ],
        ),
        valid_character_names={"Mira", "Rowan"},
    )
    assert state_one_returned["inventory"] == ["Brass Key"]
    assert state_one_returned["item_owners"]["Brass Key"] == "Player"
    assert state_one_returned["item_owners"]["Rusty Crowbar"] == "Mira"

    # 3. Reject returning an item that Mira does NOT possess (Brass Key is already with Player)
    with pytest.raises(NarrativeConstraintError):
        StateManager.apply_patch(
            state_one_returned,
            StatePatch(transfer_items=[ItemTransfer(item="Brass Key", to_owner="Player")]),
            valid_character_names={"Mira", "Rowan"},
        )

    # 4. Reject duplicate transfer of the same item in one turn
    with pytest.raises(ValidationError, match="Duplicate transfer"):
        StateManager.apply_patch(
            initial,
            StatePatch(
                transfer_items=[
                    ItemTransfer(item="Brass Key", to_owner="Mira"),
                    ItemTransfer(item="Brass Key", to_owner="Rowan"),
                ]
            ),
            valid_character_names={"Mira", "Rowan"},
        )

    # 5. Atomic failure: if second item in multi-item transfer is invalid, first is NOT transferred
    with pytest.raises(NarrativeConstraintError):
        StateManager.apply_patch(
            state_one_returned,
            StatePatch(
                transfer_items=[
                    ItemTransfer(item="Brass Key", to_owner="Mira"),
                    ItemTransfer(item="Rusty Crowbar", to_owner="Mira"),
                ]
            ),
            valid_character_names={"Mira", "Rowan"},
        )
    assert state_one_returned["inventory"] == ["Brass Key"]
    assert state_one_returned["item_owners"]["Brass Key"] == "Player"


def test_semantic_consistency_rejects_contradictory_unlock_claim() -> None:
    locked_state = {
        "inventory": [],
        "item_owners": {"Brass Key": "Mira"},
        "flags": {"chamber_unlocked": False},
    }
    with pytest.raises(NarrativeConstraintError):
        StateManager.validate_semantic_consistency(
            [("Narrator", "The heavy iron door swings open with a groan.")],
            locked_state,
        )


@pytest.mark.asyncio
async def test_incomplete_multi_item_transfer_and_contradiction_rejected(
    client, session_factory, test_settings
) -> None:
    hdr = {"X-Owner-Id": "incomp_tester"}
    story = (
        await client.post(
            "/api/stories",
            headers=hdr,
            json={
                "title": "Harbor Vault",
                "genre": "Mystery",
                "premise": "A flooded harbor vault holds records behind an iron door.",
                "opening_narration": "Waves lap at the stone floor beside Mira.",
                "starting_location": "Vault Gate",
                "starting_inventory": ["Brass Key", "Rusty Crowbar"],
                "starting_quests": ["Open the vault"],
                "characters": [
                    {
                        "name": "Mira",
                        "role": "Archivist",
                        "personality": "Calm",
                        "motivation": "Preserve records",
                        "speaking_style": "Measured",
                    }
                ],
            },
        )
    ).json()
    sess = (
        await client.post(
            f"/api/stories/{story['id']}/sessions",
            headers=hdr,
            json={"owner_id": "incomp_tester"},
        )
    ).json()

    class IncompletePatchProvider(LLMProvider):
        provider_name = "mock"
        model_name = "incomplete-v1"
        is_mock = True

        async def stream_chat(
            self, messages, max_tokens, model_override=None
        ) -> AsyncIterator[LLMStreamChunk]:
            # Dialogue claims Mira took both, but STATE only transfers Brass Key
            text = (
                "[[SPEAKER:Mira]]\n"
                '"I will keep both the Brass Key and Rusty Crowbar safe."\n'
                '[[STATE]]\n{"transfer_items": [{"item": "Brass Key", "to_owner": "Mira"}]}\n'
                "[[END_STATE]]"
            )
            yield LLMStreamChunk(
                text=text,
                usage=LLMUsage(
                    input_tokens=40, output_tokens=20, total_tokens=60, is_estimated=True
                ),
            )

        async def complete_chat(self, messages, max_tokens, model_override=None):
            return "Summary", LLMUsage(input_tokens=10, output_tokens=5, total_tokens=15)

    service = TurnService(session_factory, test_settings, IncompletePatchProvider())
    failed = await service.execute_turn(
        sess["id"],
        TurnSubmitPayload(
            client_request_id="inc-1",
            user_input="I give both my Brass Key and Rusty Crowbar to Mira for safekeeping.",
        ),
        emit=_noop_emit,
    )
    assert failed.status == TurnStatus.FAILED.value
    # Neither item should have been partially transferred
    st = (await client.get(f"/api/sessions/{sess['id']}/state", headers=hdr)).json()
    assert st["state_data"]["inventory"] == ["Brass Key", "Rusty Crowbar"]
    assert st["version"] == 1


@pytest.mark.asyncio
async def test_missing_owner_headers_template_protection_and_tail_messages(
    client, db
) -> None:
    # Missing or blank X-Owner-Id must be rejected with 401
    assert (await client.get("/api/sessions")).status_code == 401
    assert (await client.get("/api/sessions", headers={"X-Owner-Id": "   "})).status_code == 401
    assert (await client.get("/api/stories")).status_code == 401

    # Shared template cannot be modified via POST /characters
    mod_resp = await client.post(
        f"/api/stories/{DROWNED_ARCHIVE_ID}/characters",
        headers={"X-Owner-Id": "attacker"},
        json={
            "name": "Intruder",
            "role": "Hacker",
            "personality": "Sneaky",
            "motivation": "Corrupt template",
            "speaking_style": "Brief",
        },
    )
    assert mod_resp.status_code == 422

    # Custom story inspector must NOT return Mira/Rowan suggestions
    hdr = {"X-Owner-Id": "custom_owner"}
    custom_story = (
        await client.post(
            "/api/stories",
            headers=hdr,
            json={
                "title": "Clockwork Spire",
                "genre": "Steampunk",
                "premise": "A brass spire ticks above the clouds.",
                "opening_narration": "Gears whir beneath your boots.",
                "starting_location": "Gear Deck",
                "starting_inventory": ["Bronze Wrench"],
                "starting_quests": ["Inspect the main gear"],
                "characters": [
                    {
                        "name": "Vesper",
                        "role": "Engineer",
                        "personality": "Sharp",
                        "motivation": "Fix the spire",
                        "speaking_style": "Clipped",
                    }
                ],
            },
        )
    ).json()
    csess = (
        await client.post(
            f"/api/stories/{custom_story['id']}/sessions",
            headers=hdr,
            json={"owner_id": "custom_owner"},
        )
    ).json()
    insp = (
        await client.get(f"/api/sessions/{csess['id']}/inspector", headers=hdr)
    ).json()
    assert all("Mira" not in a and "Rowan" not in a for a in insp["last_suggested_actions"])

    # Tail pagination on >200 messages returns the newest 200 messages
    from app.models.session import Message

    for seq in range(2, 215):
        db.add(
            Message(
                session_id=csess["id"],
                sequence_num=seq,
                role="user",
                speaker_name="Player",
                content=f"Message #{seq}",
                is_committed=True,
            )
        )
    await db.commit()

    tail_msgs = (
        await client.get(
            f"/api/sessions/{csess['id']}/messages?limit=200&tail=true", headers=hdr
        )
    ).json()
    assert len(tail_msgs) == 200
    assert tail_msgs[0]["sequence_num"] == 15
    assert tail_msgs[-1]["sequence_num"] == 214

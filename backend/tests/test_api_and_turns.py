import asyncio

import pytest
from fastapi.testclient import TestClient

from app.core.exceptions import ConflictError
from app.database import get_db
from app.llm.mock_provider import MockLLMProvider
from app.main import create_app
from app.models.session import TurnStatus
from app.schemas.turn import TurnSubmitPayload
from app.seed import DROWNED_ARCHIVE_ID, MIRA_ID, ROWAN_ID
from app.services.turn_service import TurnService


async def _noop_emit(_event: dict) -> None:
    return None


@pytest.mark.asyncio
async def test_story_character_and_session_lifecycle_with_isolation(client) -> None:
    # 1. Create custom story scoped to user_alpha
    resp = await client.post(
        "/api/stories",
        headers={"X-Owner-Id": "user_alpha"},
        json={
            "title": "The Glass Observatory",
            "genre": "Arcane Mystery",
            "premise": (
                "A suspended observatory holds star charts that predict the fall of empires."
            ),
            "opening_narration": (
                "Starlight filters through fractured crystal domes above your head."
            ),
            "starting_location": "Astrolabe Deck",
            "starting_inventory": ["Star Prism"],
            "starting_quests": ["Align the astrolabe"],
            "characters": [
                {
                    "name": "Lyra",
                    "role": "Astronomer",
                    "personality": "Analytical and intense",
                    "motivation": "Decode the final eclipse",
                    "speaking_style": "Crisp and technical",
                    "knowledge_boundary": "Knows celestial mechanics",
                    "initial_trust": 55,
                    "accent_color": "#38bdf8",
                }
            ],
        },
    )
    assert resp.status_code == 201
    story = resp.json()
    assert story["title"] == "The Glass Observatory"
    assert len(story["characters"]) == 1

    # Owner isolation: user_beta cannot see user_alpha's private custom story
    beta_stories = (
        await client.get("/api/stories", headers={"X-Owner-Id": "user_beta"})
    ).json()
    assert all(s["id"] != story["id"] for s in beta_stories)
    assert any(s["id"] == DROWNED_ARCHIVE_ID for s in beta_stories)

    alpha_stories = (
        await client.get("/api/stories", headers={"X-Owner-Id": "user_alpha"})
    ).json()
    assert any(s["id"] == story["id"] for s in alpha_stories)

    # 2. Add another character
    char_resp = await client.post(
        f"/api/stories/{story['id']}/characters",
        headers={"X-Owner-Id": "user_alpha"},
        json={
            "name": "Orin",
            "role": "Clockmaker",
            "personality": "Patient and meticulous",
            "motivation": "Keep the gears turning",
            "speaking_style": "Quiet and measured",
        },
    )
    assert char_resp.status_code == 201

    # 3. user_beta cannot start a session on user_alpha's private custom story
    private_denied = await client.post(
        f"/api/stories/{story['id']}/sessions",
        headers={"X-Owner-Id": "user_beta"},
        json={"owner_id": "user_beta", "title": "Unauthorized"},
    )
    assert private_denied.status_code == 404

    # 4. Create session for owner A and owner B on the shared template (isolation check)
    sess_a = (
        await client.post(
            f"/api/stories/{story['id']}/sessions",
            headers={"X-Owner-Id": "user_alpha"},
            json={"owner_id": "user_alpha", "title": "Alpha Run"},
        )
    ).json()
    sess_b = (
        await client.post(
            f"/api/stories/{DROWNED_ARCHIVE_ID}/sessions",
            headers={"X-Owner-Id": "user_beta"},
            json={"owner_id": "user_beta", "title": "Beta Run"},
        )
    ).json()

    # Owner A cannot access Owner B's session
    forbidden = await client.get(
        f"/api/sessions/{sess_b['id']}", headers={"X-Owner-Id": "user_alpha"}
    )
    assert forbidden.status_code == 404

    # Owner A can resume their own session
    resumed = await client.get(
        f"/api/sessions/{sess_a['id']}", headers={"X-Owner-Id": "user_alpha"}
    )
    assert resumed.status_code == 200
    assert resumed.json()["title"] == "Alpha Run"


@pytest.mark.asyncio
async def test_drowned_archive_end_to_end_and_session_independence(
    client, turn_service: TurnService
) -> None:
    # Start two independent sessions of The Drowned Archive
    hdr = {"X-Owner-Id": "demo_player"}
    s1 = (
        await client.post(
            f"/api/stories/{DROWNED_ARCHIVE_ID}/sessions",
            headers=hdr,
            json={"owner_id": "demo_player", "title": "Run 1"},
        )
    ).json()
    s2 = (
        await client.post(
            f"/api/stories/{DROWNED_ARCHIVE_ID}/sessions",
            headers=hdr,
            json={"owner_id": "demo_player", "title": "Run 2"},
        )
    ).json()

    # Turn 1: Ask Mira about the sealed chamber
    t1 = await turn_service.execute_turn(
        s1["id"],
        TurnSubmitPayload(
            client_request_id="req-1",
            user_input="What do you know about the sealed chamber?",
            target_character_id=MIRA_ID,
        ),
        emit=_noop_emit,
    )
    assert t1.status == TurnStatus.COMPLETED.value

    # Turn 2: Give the Brass Key to Mira
    t2 = await turn_service.execute_turn(
        s1["id"],
        TurnSubmitPayload(
            client_request_id="req-2",
            user_input="I give the Brass Key to Mira for safekeeping.",
        ),
        emit=_noop_emit,
    )
    assert t2.status == TurnStatus.COMPLETED.value

    state1 = (await client.get(f"/api/sessions/{s1['id']}/state", headers=hdr)).json()
    assert "Brass Key" not in state1["state_data"]["inventory"]
    assert state1["state_data"]["item_owners"]["Brass Key"] == "Mira"
    assert state1["version"] == 3

    # Independent session s2 must still have the Brass Key!
    state2 = (await client.get(f"/api/sessions/{s2['id']}/state", headers=hdr)).json()
    assert "Brass Key" in state2["state_data"]["inventory"]
    assert state2["version"] == 1

    # Turn 3: Talk to Rowan
    t3 = await turn_service.execute_turn(
        s1["id"],
        TurnSubmitPayload(
            client_request_id="req-3",
            user_input="Rowan, how much time do we have before the tide rises?",
            target_character_id=ROWAN_ID,
        ),
        emit=_noop_emit,
    )
    assert t3.status == TurnStatus.COMPLETED.value

    # Turn 4: Attempt to unlock the chamber without the key -> must respect previous decision
    t4 = await turn_service.execute_turn(
        s1["id"],
        TurnSubmitPayload(
            client_request_id="req-4",
            user_input="I try to unlock the sealed chamber door.",
        ),
        emit=_noop_emit,
    )
    assert t4.status == TurnStatus.COMPLETED.value
    state1_after = (await client.get(f"/api/sessions/{s1['id']}/state", headers=hdr)).json()
    assert state1_after["state_data"]["flags"]["chamber_unlocked"] is False

    # Verify idempotency: repeating req-2 replays without creating duplicate messages
    msgs_before = (await client.get(f"/api/sessions/{s1['id']}/messages", headers=hdr)).json()
    replayed_events: list[dict] = []

    async def capture(ev: dict) -> None:
        replayed_events.append(ev)

    t2_replay = await turn_service.execute_turn(
        s1["id"],
        TurnSubmitPayload(
            client_request_id="req-2",
            user_input="I give the Brass Key to Mira for safekeeping.",
        ),
        emit=capture,
    )
    assert t2_replay.id == t2.id
    assert any(e.get("replayed") is True for e in replayed_events)
    msgs_after = (await client.get(f"/api/sessions/{s1['id']}/messages", headers=hdr)).json()
    assert len(msgs_after) == len(msgs_before)


@pytest.mark.asyncio
async def test_invalid_character_concurrent_turn_and_failure_recovery(
    client, session_factory, test_settings
) -> None:
    hdr = {"X-Owner-Id": "tester"}
    s1 = (
        await client.post(
            f"/api/stories/{DROWNED_ARCHIVE_ID}/sessions",
            headers=hdr,
            json={"owner_id": "tester"},
        )
    ).json()

    # Slow provider to test concurrent turn protection
    slow_provider = MockLLMProvider(chunk_size=10, chunk_delay_s=0.05)
    slow_service = TurnService(session_factory, test_settings, slow_provider)

    # 1. Invalid character ID
    with pytest.raises(Exception, match="does not belong to this story"):
        await slow_service.execute_turn(
            s1["id"],
            TurnSubmitPayload(
                client_request_id="bad-char",
                user_input="Hello",
                target_character_id="non-existent-char",
            ),
            emit=_noop_emit,
        )

    # 2. Concurrent requests targeting the same session
    task1 = asyncio.create_task(
        slow_service.execute_turn(
            s1["id"],
            TurnSubmitPayload(client_request_id="conc-1", user_input="Ask Mira about the plaque"),
            emit=_noop_emit,
        )
    )
    await asyncio.sleep(0.02)
    with pytest.raises(ConflictError):
        await slow_service.execute_turn(
            s1["id"],
            TurnSubmitPayload(client_request_id="conc-2", user_input="Ask Rowan about the tide"),
            emit=_noop_emit,
        )
    await task1

    # 3. Provider failure & timeout recovery + safe retry with same client_request_id
    state_before = (await client.get(f"/api/sessions/{s1['id']}/state", headers=hdr)).json()
    msgs_before = (await client.get(f"/api/sessions/{s1['id']}/messages", headers=hdr)).json()

    failed_events: list[dict] = []

    async def capture_fail(ev: dict) -> None:
        failed_events.append(ev)

    failed_turn = await slow_service.execute_turn(
        s1["id"],
        TurnSubmitPayload(client_request_id="retryable-req", user_input="__SIMULATE_ERROR__"),
        emit=capture_fail,
    )
    assert failed_turn.status == TurnStatus.FAILED.value
    assert any(e["type"] == "turn_failed" for e in failed_events)

    # Timeout simulation
    timeout_turn = await slow_service.execute_turn(
        s1["id"],
        TurnSubmitPayload(client_request_id="timeout-req", user_input="__SIMULATE_TIMEOUT__"),
        emit=_noop_emit,
    )
    assert timeout_turn.status == TurnStatus.FAILED.value

    # State and messages must remain uncorrupted
    state_after_fail = (await client.get(f"/api/sessions/{s1['id']}/state", headers=hdr)).json()
    msgs_after_fail = (await client.get(f"/api/sessions/{s1['id']}/messages", headers=hdr)).json()
    assert state_after_fail["version"] == state_before["version"]
    assert len(msgs_after_fail) == len(msgs_before)

    # Safe retry using the same client_request_id succeeds
    retried = await slow_service.execute_turn(
        s1["id"],
        TurnSubmitPayload(
            client_request_id="retryable-req", user_input="Ask Rowan about the storm"
        ),
        emit=_noop_emit,
    )
    assert retried.status == TurnStatus.COMPLETED.value


@pytest.mark.asyncio
async def test_websocket_streaming_and_reconnect_persistence(
    session_factory, turn_service: TurnService
) -> None:
    app = create_app()
    app.state.session_factory = session_factory
    app.state.turn_service = turn_service

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as sync_client:
        sess_resp = sync_client.post(
            f"/api/stories/{DROWNED_ARCHIVE_ID}/sessions",
            headers={"X-Owner-Id": "ws_user"},
            json={"owner_id": "ws_user"},
        )
        assert sess_resp.status_code == 201
        session_id = sess_resp.json()["id"]

        with sync_client.websocket_connect(
            f"/ws/sessions/{session_id}?owner_id=ws_user"
        ) as ws:
            connected = ws.receive_json()
            assert connected["type"] == "connected"
            assert connected["is_mock_mode"] is True

            ws.send_json(
                {
                    "type": "submit_turn",
                    "client_request_id": "ws-turn-1",
                    "user_input": "I ask Mira about the sealed chamber.",
                }
            )

            events = []
            while True:
                evt = ws.receive_json()
                events.append(evt)
                if evt["type"] in ("turn_completed", "turn_failed"):
                    break

            event_types = [e["type"] for e in events]
            assert "turn_started" in event_types
            assert "speaker_started" in event_types
            assert "token" in event_types
            assert "speaker_completed" in event_types
            assert "state_updated" in event_types
            assert event_types[-1] == "turn_completed"

        # Reconnect and verify committed conversation state is persisted
        msgs = sync_client.get(
            f"/api/sessions/{session_id}/messages",
            headers={"X-Owner-Id": "ws_user"},
        ).json()
        assert len(msgs) >= 3  # opening narration + user + Mira

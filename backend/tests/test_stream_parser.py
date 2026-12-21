import pytest

from app.llm.stream_parser import (
    SpeakerCompleted,
    SpeakerStarted,
    StreamProtocolParser,
    TextDelta,
)


def test_stream_parser_handles_arbitrarily_split_chunks() -> None:
    raw = (
        "[[SPEAKER:Narrator]]\n"
        "Rain lashes the stone causeway.\n"
        "[[SPEAKER:Mira]]\n"
        '"Hold the lantern steady."\n'
        '[[STATE]]\n{"location": "Flooded Hall", "trust_deltas": {"Mira": 5}}\n[[END_STATE]]\n'
        '[[SUGGESTIONS]]\n["Inspect plaque", "Talk to Rowan"]\n[[END_SUGGESTIONS]]'
    )

    # Feed 1 character at a time to stress-test every marker boundary
    parser = StreamProtocolParser()
    events = []
    for ch in raw:
        events.extend(parser.feed(ch))
    end_events, parsed = parser.finish()
    events.extend(end_events)

    speakers_started = [e.speaker for e in events if isinstance(e, SpeakerStarted)]
    assert speakers_started == ["Narrator", "Mira"]

    completed = {e.speaker: e.full_text for e in events if isinstance(e, SpeakerCompleted)}
    assert completed["Narrator"] == "Rain lashes the stone causeway."
    assert completed["Mira"] == '"Hold the lantern steady."'

    # Ensure raw markers or JSON never leaked into TextDelta
    all_streamed_text = "".join(e.text for e in events if isinstance(e, TextDelta))
    assert "[[" not in all_streamed_text
    assert "STATE" not in all_streamed_text
    assert "Flooded Hall" not in all_streamed_text

    assert parsed.state_patch.location == "Flooded Hall"
    assert parsed.state_patch.trust_deltas == {"Mira": 5}
    assert parsed.suggested_actions == ["Inspect plaque", "Talk to Rowan"]


def test_stream_parser_rejects_invalid_state_json() -> None:
    raw = (
        "[[SPEAKER:Narrator]]\n"
        "A wave crashes.\n"
        "[[STATE]]\n{not valid json}\n[[END_STATE]]"
    )
    parser = StreamProtocolParser()
    for i in range(0, len(raw), 3):
        parser.feed(raw[i : i + 3])

    with pytest.raises(ValueError, match="Invalid state patch JSON"):
        parser.finish()


def test_stream_parser_strips_leading_colons_and_suppresses_player_speaker() -> None:
    raw = (
        "[[SPEAKER:Player]]\n"
        ': "I hand over the key."\n'
        "[[SPEAKER:Mira]]\n"
        ': "Thank you. I will keep it safe."\n'
        "[[STATE]]\n{}\n[[END_STATE]]"
    )
    parser = StreamProtocolParser(valid_speakers={"Narrator", "Mira", "Rowan"})
    events = []
    for ch in raw:
        events.extend(parser.feed(ch))
    end_events, _ = parser.finish()
    events.extend(end_events)

    speakers = [e.speaker for e in events if isinstance(e, SpeakerStarted)]
    assert speakers == ["Mira"]
    completed = {e.speaker: e.full_text for e in events if isinstance(e, SpeakerCompleted)}
    assert completed["Mira"] == '"Thank you. I will keep it safe."'
    assert not completed["Mira"].startswith(":")


def test_stream_parser_rejects_incomplete_state_block() -> None:
    raw = "[[SPEAKER:Narrator]]\nPartial stream.\n[[STATE]]\n{\"location\": \"Hall\""
    parser = StreamProtocolParser()
    parser.feed(raw)
    with pytest.raises(ValueError, match="Incomplete AI stream"):
        parser.finish()


def test_stream_parser_never_leaks_stray_end_markers() -> None:
    raw = (
        "[[SPEAKER:Mira]]\n"
        '"Stay alert."\n'
        "[[END_STATE]]\n"
        "[[STATE]]\n{}\n[[END_STATE]]\n"
        "[[END_SUGGESTIONS]]"
    )
    parser = StreamProtocolParser(valid_speakers={"Narrator", "Mira"})
    events = parser.feed(raw)
    end_events, _ = parser.finish()
    all_text = "".join(e.text for e in [*events, *end_events] if isinstance(e, TextDelta))
    assert "END_STATE" not in all_text
    assert "END_SUGGESTIONS" not in all_text
    assert "[[" not in all_text

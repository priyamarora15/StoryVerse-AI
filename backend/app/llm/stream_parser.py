import json
import re
from dataclasses import dataclass
from typing import Any

from app.schemas.turn import StatePatch

_SPEAKER_TAG_RE = re.compile(r"\[\[SPEAKER:([^\]]+)\]\]")
_FORBIDDEN_PLAYER_SPEAKERS = {"player", "user", "you", "protagonist", "me"}


@dataclass(slots=True)
class SpeakerStarted:
    speaker: str


@dataclass(slots=True)
class TextDelta:
    speaker: str
    text: str


@dataclass(slots=True)
class SpeakerCompleted:
    speaker: str
    full_text: str


ParserEvent = SpeakerStarted | TextDelta | SpeakerCompleted


@dataclass(slots=True)
class ParsedTurnOutput:
    state_patch: StatePatch
    suggested_actions: list[str]
    raw_suggestions: list[Any]


class StreamProtocolParser:
    """
    Incremental parser for the StoryVerse streaming protocol:
      [[SPEAKER:Narrator]]
      ...
      [[SPEAKER:Mira]]
      ...
      [[STATE]] {...} [[END_STATE]]
      [[SUGGESTIONS]] [...] [[END_SUGGESTIONS]]

    - Safely handles control markers split arbitrarily across streaming chunks.
    - Strips leading colons/whitespace right after speaker tags (e.g. ': "Hello"').
    - Suppresses forbidden player-impersonation speaker blocks (e.g. [[SPEAKER:Player]]).
    """

    def __init__(self, valid_speakers: set[str] | None = None) -> None:
        self._buffer = ""
        self._mode = "narrative"  # narrative | state | suggestions
        self._current_speaker: str | None = None
        self._suppress_current_speaker = False
        self._awaiting_speaker_prefix = False
        self._current_speaker_text: list[str] = []
        self._state_chunks: list[str] = []
        self._suggestions_chunks: list[str] = []
        self._valid_speakers = (
            {s.strip().lower(): s.strip() for s in valid_speakers}
            if valid_speakers
            else None
        )
        self.saw_any_speaker = False

    def feed(self, chunk: str) -> list[ParserEvent]:
        if not chunk:
            return []
        self._buffer += chunk
        return self._drain(final=False)

    def finish(self) -> tuple[list[ParserEvent], ParsedTurnOutput]:
        events = self._drain(final=True)
        self._close_current_speaker(events)

        if self._mode == "state":
            raise ValueError("Incomplete AI stream: missing [[END_STATE]]")

        state_raw = "".join(self._state_chunks).strip()
        if state_raw:
            try:
                state_patch = StatePatch.model_validate_json(state_raw)
            except Exception as exc:
                raise ValueError(f"Invalid state patch JSON from model: {exc}") from exc
        else:
            state_patch = StatePatch()

        suggestions_raw = "".join(self._suggestions_chunks).strip()
        raw_suggestions: list[Any] = []
        suggested_actions: list[str] = []
        if suggestions_raw:
            try:
                parsed = json.loads(suggestions_raw)
                if isinstance(parsed, list):
                    raw_suggestions = parsed[:6]
                    for item in raw_suggestions:
                        if isinstance(item, dict):
                            label = str(item.get("label") or item.get("text") or "").strip()
                            if label:
                                suggested_actions.append(label)
                        else:
                            label = str(item).strip()
                            if label:
                                suggested_actions.append(label)
                    suggested_actions = suggested_actions[:4]
            except Exception:
                raw_suggestions = []
                suggested_actions = []

        return events, ParsedTurnOutput(
            state_patch=state_patch,
            suggested_actions=suggested_actions,
            raw_suggestions=raw_suggestions,
        )

    def _drain(self, *, final: bool) -> list[ParserEvent]:
        events: list[ParserEvent] = []
        while self._buffer:
            if self._mode == "state":
                end_idx = self._buffer.find("[[END_STATE]]")
                if end_idx != -1:
                    self._state_chunks.append(self._buffer[:end_idx])
                    self._buffer = self._buffer[end_idx + len("[[END_STATE]]") :]
                    self._mode = "narrative"
                    continue
                keep = 0 if final else self._partial_suffix_len(self._buffer, "[[END_STATE]]")
                emit_len = len(self._buffer) - keep
                if emit_len > 0:
                    self._state_chunks.append(self._buffer[:emit_len])
                    self._buffer = self._buffer[emit_len:]
                break

            if self._mode == "suggestions":
                end_idx = self._buffer.find("[[END_SUGGESTIONS]]")
                if end_idx != -1:
                    self._suggestions_chunks.append(self._buffer[:end_idx])
                    self._buffer = self._buffer[end_idx + len("[[END_SUGGESTIONS]]") :]
                    self._mode = "narrative"
                    continue
                keep = 0 if final else self._partial_suffix_len(
                    self._buffer, "[[END_SUGGESTIONS]]"
                )
                emit_len = len(self._buffer) - keep
                if emit_len > 0:
                    self._suggestions_chunks.append(self._buffer[:emit_len])
                    self._buffer = self._buffer[emit_len:]
                break

            bracket_idx = self._buffer.find("[[")
            if bracket_idx == -1:
                keep = 0 if final else (1 if self._buffer.endswith("[") else 0)
                emit_len = len(self._buffer) - keep
                if emit_len > 0:
                    self._emit_narrative(self._buffer[:emit_len], events, final=final)
                    self._buffer = self._buffer[emit_len:]
                break

            if bracket_idx > 0:
                self._emit_narrative(self._buffer[:bracket_idx], events, final=True)
                self._buffer = self._buffer[bracket_idx:]

            close_idx = self._buffer.find("]]")
            if close_idx == -1:
                if final:
                    self._emit_narrative(self._buffer, events, final=True)
                    self._buffer = ""
                break

            tag = self._buffer[: close_idx + 2]
            if tag == "[[STATE]]":
                self._close_current_speaker(events)
                self._buffer = self._buffer[len(tag) :]
                self._mode = "state"
                continue
            if tag == "[[SUGGESTIONS]]":
                self._close_current_speaker(events)
                self._buffer = self._buffer[len(tag) :]
                self._mode = "suggestions"
                continue
            if tag in ("[[END_STATE]]", "[[END_SUGGESTIONS]]"):
                # Stray closing control marker in narrative mode must never leak to UI
                self._buffer = self._buffer[len(tag) :]
                continue

            speaker_match = _SPEAKER_TAG_RE.fullmatch(tag)
            if speaker_match:
                self._close_current_speaker(events)
                raw_name = speaker_match.group(1).strip()
                self._buffer = self._buffer[len(tag) :]

                if not raw_name or raw_name.lower() in _FORBIDDEN_PLAYER_SPEAKERS:
                    # Suppress AI speaking on behalf of the player
                    self._current_speaker = "__SUPPRESSED__"
                    self._suppress_current_speaker = True
                    self._awaiting_speaker_prefix = True
                    continue

                resolved_name = raw_name
                if self._valid_speakers is not None:
                    resolved_name = self._valid_speakers.get(raw_name.lower(), "Narrator")

                self._current_speaker = resolved_name
                self._suppress_current_speaker = False
                self._awaiting_speaker_prefix = True
                self.saw_any_speaker = True
                events.append(SpeakerStarted(speaker=resolved_name))
                continue

            self._emit_narrative(tag, events, final=final)
            self._buffer = self._buffer[len(tag) :]

        return events

    def _close_current_speaker(self, events: list[ParserEvent]) -> None:
        if self._current_speaker is not None:
            if not self._suppress_current_speaker:
                full_text = "".join(self._current_speaker_text).strip()
                events.append(
                    SpeakerCompleted(speaker=self._current_speaker, full_text=full_text)
                )
            self._current_speaker = None
            self._suppress_current_speaker = False
            self._awaiting_speaker_prefix = False
            self._current_speaker_text.clear()

    def _emit_narrative(self, text: str, events: list[ParserEvent], *, final: bool) -> None:
        if not text:
            return
        if self._suppress_current_speaker:
            return

        if self._awaiting_speaker_prefix:
            # Strip leading whitespace and stray ':' right after [[SPEAKER:Name]]
            stripped = text.lstrip(" \t\r\n:")
            if not stripped:
                # Only whitespace/colons so far; keep waiting for actual content
                return
            text = stripped
            self._awaiting_speaker_prefix = False

        if self._current_speaker is None:
            if not text.strip():
                return
            self._current_speaker = "Narrator"
            self.saw_any_speaker = True
            events.append(SpeakerStarted(speaker="Narrator"))

        self._current_speaker_text.append(text)
        events.append(TextDelta(speaker=self._current_speaker, text=text))

    @staticmethod
    def _partial_suffix_len(buf: str, marker: str) -> int:
        max_check = min(len(buf), len(marker) - 1)
        for length in range(max_check, 0, -1):
            if marker.startswith(buf[-length:]):
                return length
        return 0

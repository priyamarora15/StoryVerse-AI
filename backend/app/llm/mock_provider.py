import asyncio
import json
import re
import time
from collections.abc import AsyncIterator

from app.core.exceptions import ProviderError, ProviderTimeoutError
from app.llm.base import LLMProvider, LLMStreamChunk, LLMUsage, estimate_tokens


class MockLLMProvider(LLMProvider):
    """
    Deterministic mock AI provider for development, offline demos, and automated tests.
    Inspects authoritative state and user input to produce realistic multi-character scenes
    and valid structured StatePatch blocks.
    """

    provider_name = "mock"
    model_name = "storyverse-mock-v1"
    is_mock = True

    def __init__(self, chunk_size: int = 14, chunk_delay_s: float = 0.0) -> None:
        self.chunk_size = chunk_size
        self.chunk_delay_s = chunk_delay_s

    async def stream_chat(
        self,
        messages: list[dict[str, str]],
        max_tokens: int,
        model_override: str | None = None,
    ) -> AsyncIterator[LLMStreamChunk]:
        started = time.perf_counter()
        user_msg = self._extract_last_user_message(messages)
        state_json = self._extract_state_json(messages)
        target_speaker = self._extract_target_speaker(messages)

        if "__SIMULATE_ERROR__" in user_msg:
            raise ProviderError("Simulated upstream provider failure")
        if "__SIMULATE_TIMEOUT__" in user_msg:
            raise ProviderTimeoutError("Simulated upstream provider timeout")

        scripted = self._build_scripted_response(user_msg, state_json, target_speaker)
        ttft_ms: int | None = None

        for i in range(0, len(scripted), self.chunk_size):
            if self.chunk_delay_s > 0:
                await asyncio.sleep(self.chunk_delay_s)
            if ttft_ms is None:
                ttft_ms = max(1, int((time.perf_counter() - started) * 1000))
            yield LLMStreamChunk(text=scripted[i : i + self.chunk_size])

        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        input_tokens = sum(estimate_tokens(m.get("content", "")) for m in messages)
        output_tokens = estimate_tokens(scripted)
        yield LLMStreamChunk(
            text="",
            usage=LLMUsage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=input_tokens + output_tokens,
                is_estimated=True,
                ttft_ms=ttft_ms or latency_ms,
                latency_ms=latency_ms,
            ),
        )

    async def complete_chat(
        self,
        messages: list[dict[str, str]],
        max_tokens: int,
        model_override: str | None = None,
    ) -> tuple[str, LLMUsage]:
        started = time.perf_counter()
        combined = "\n".join(m.get("content", "") for m in messages)
        lines = [ln.strip() for ln in combined.splitlines() if ln.strip()]
        snippet = " | ".join(lines[-4:])[:240]
        summary = (
            "Earlier events: The player explored the story world and interacted with "
            f"key characters. Recent highlights: {snippet}"
        )
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        in_tok = estimate_tokens(combined)
        out_tok = estimate_tokens(summary)
        return summary, LLMUsage(
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=in_tok + out_tok,
            is_estimated=True,
            ttft_ms=latency_ms,
            latency_ms=latency_ms,
        )

    @staticmethod
    def _extract_last_user_message(messages: list[dict[str, str]]) -> str:
        for msg in reversed(messages):
            if msg.get("role") == "user":
                return msg.get("content", "")
        return ""

    @staticmethod
    def _extract_state_json(messages: list[dict[str, str]]) -> dict:
        for msg in messages:
            content = msg.get("content", "")
            match = re.search(r"CURRENT_STATE_JSON:\s*(\{.*?\})\s*(?:\n|$)", content, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group(1))
                except json.JSONDecodeError:
                    return {}
        return {}

    @staticmethod
    def _extract_target_speaker(messages: list[dict[str, str]]) -> str | None:
        for msg in messages:
            content = msg.get("content", "")
            match = re.search(r"DIRECTED_TO:\s*(.+)", content)
            if match:
                return match.group(1).strip()
        return None

    def _build_scripted_response(
        self, user_msg: str, state: dict, target_speaker: str | None
    ) -> str:
        lower = user_msg.lower()
        inventory = [str(x) for x in state.get("inventory", [])]
        item_owners: dict[str, str] = {
            str(k): str(v) for k, v in (state.get("item_owners") or {}).items()
        }
        char_names = [str(k) for k in (state.get("character_states") or {}).keys()]
        has_brass_key = any(item.lower() == "brass key" for item in inventory)
        flags = state.get("flags", {})
        chamber_unlocked = bool(flags.get("chamber_unlocked", False))

        # Generic query: "who possesses / who has / where is <item>"
        if any(q in lower for q in ("who possesses", "who has", "who holds", "where is")):
            for item_name, owner in item_owners.items():
                short_name = item_name.lower().split()[-1]
                if item_name.lower() in lower or short_name in lower:
                    speaker = target_speaker or (char_names[0] if char_names else "Narrator")
                    if owner == "Player":
                        reply = f'"You still have the {item_name} in your own possession."'
                    else:
                        reply = f'"{owner} still holds the {item_name} right now."'
                    return (
                        f"[[SPEAKER:{speaker}]]\n{reply}\n"
                        "[[STATE]]\n{}\n[[END_STATE]]\n"
                        '[[SUGGESTIONS]]\n["Check your inventory", '
                        '"Continue exploring"]\n[[END_SUGGESTIONS]]'
                    )

        # Scenario 0: Returning one or more items from a character
        if "return" in lower or "give back" in lower:
            mentioned_char = next(
                (c for c in char_names if c.lower() in lower),
                target_speaker,
            )
            if mentioned_char:
                held_by_char = [
                    item for item, owner in item_owners.items() if owner == mentioned_char
                ]
                # Determine which items were requested to be returned vs kept
                keep_clause_idx = lower.find("keep")
                return_part = lower[:keep_clause_idx] if keep_clause_idx != -1 else lower
                to_return = [
                    item
                    for item in held_by_char
                    if item.lower() in return_part or item.lower().split()[-1] in return_part
                ]
                if to_return:
                    kept = [item for item in held_by_char if item not in to_return]
                    patch = {
                        "transfer_items": [
                            {"item": item, "to_owner": "Player", "from_owner": mentioned_char}
                            for item in to_return
                        ],
                        "player_decision": (
                            f"Retrieved {', '.join(to_return)} from {mentioned_char}"
                        ),
                        "completed_events_add": [
                            f"{mentioned_char} returned {', '.join(to_return)} to Player"
                        ],
                    }
                    kept_note = (
                        f" I will keep holding onto the {', '.join(kept)}." if kept else ""
                    )
                    return (
                        f"[[SPEAKER:{mentioned_char}]]\n"
                        f'"Here is the {", ".join(to_return)} back.{kept_note}"\n'
                        f"[[STATE]]\n{json.dumps(patch)}\n[[END_STATE]]\n"
                        '[[SUGGESTIONS]]\n["Inspect your surroundings", '
                        '"Speak with a companion"]\n[[END_SUGGESTIONS]]'
                    )

        # Scenario 1: Giving one or multiple items to a character
        if ("give" in lower or "hand" in lower or "entrust" in lower) and "return" not in lower:
            recipient = next((c for c in char_names if c.lower() in lower), target_speaker)
            if recipient:
                to_give = [
                    item
                    for item in inventory
                    if item.lower() in lower or item.lower().split()[-1] in lower
                ]
                if to_give:
                    patch = {
                        "transfer_items": [
                            {"item": item, "to_owner": recipient} for item in to_give
                        ],
                        "trust_deltas": {recipient: 5},
                        "player_decision": f"Entrusted {', '.join(to_give)} to {recipient}",
                        "completed_events_add": [
                            f"Handed {', '.join(to_give)} to {recipient}"
                        ],
                    }
                    return (
                        "[[SPEAKER:Narrator]]\n"
                        f"You hand the {', '.join(to_give)} over to {recipient} for safekeeping.\n"
                        f"[[SPEAKER:{recipient}]]\n"
                        f'"Thank you. I will keep the {", ".join(to_give)} safe."\n'
                        f"[[STATE]]\n{json.dumps(patch)}\n[[END_STATE]]\n"
                        f'[[SUGGESTIONS]]\n["Ask {recipient} to return the {to_give[0]}"]\n'
                        "[[END_SUGGESTIONS]]"
                    )
                if "key" in lower and not has_brass_key:
                    return (
                        "[[SPEAKER:Narrator]]\n"
                        "You reach into your coat pocket, but your fingers close on empty "
                        "lining—you no longer carry the Brass Key.\n"
                        "[[STATE]]\n{}\n[[END_STATE]]\n"
                        '[[SUGGESTIONS]]\n["Ask Mira about the key", '
                        '"Speak with Rowan"]\n[[END_SUGGESTIONS]]'
                    )

        # Scenario 2: Attempting to unlock the chamber
        if ("unlock" in lower or "open" in lower) and (
            "chamber" in lower or "door" in lower or "vault" in lower
        ):
            if chamber_unlocked:
                return (
                    "[[SPEAKER:Narrator]]\n"
                    "The iron-bound chamber door already stands ajar, revealing dry stone shelves "
                    "lined with salt-crusted ledgers.\n"
                    "[[STATE]]\n{}\n[[END_STATE]]\n"
                    '[[SUGGESTIONS]]\n["Examine the ledgers inside", "Ask Mira to translate"]\n'
                    "[[END_SUGGESTIONS]]"
                )
            if has_brass_key:
                patch = {
                    "chapter": 2,
                    "location": "Sealed Chamber Threshold",
                    "flags_set": {"chamber_unlocked": True},
                    "completed_events_add": ["Unlocked the sealed chamber with the Brass Key"],
                    "player_decision": "Unlocked the sealed chamber",
                    "trust_deltas": {"Mira": 5, "Rowan": -10},
                }
                return (
                    "[[SPEAKER:Narrator]]\n"
                    "You slide the Brass Key into the corroded lock. With a heavy metallic groan, "
                    "the bolt retracts and the sealed chamber swings inward.\n"
                    "[[SPEAKER:Mira]]\n"
                    '"Incredible... the air inside is completely dry. Look at those ledgers!"\n'
                    f"[[STATE]]\n{json.dumps(patch)}\n[[END_STATE]]\n"
                    '[[SUGGESTIONS]]\n["Step inside the chamber", "Read the nearest ledger"]\n'
                    "[[END_SUGGESTIONS]]"
                )
            # Player does NOT have the key!
            patch = {
                "world_facts_add": [
                    "Player tried to open the sealed chamber without possessing the Brass Key"
                ]
            }
            return (
                "[[SPEAKER:Narrator]]\n"
                "You press against the iron-bound door and reach for the lock, but your pocket "
                "is empty—you no longer have the Brass Key to turn the mechanism.\n"
                "[[SPEAKER:Rowan]]\n"
                '"Locked tight, and you gave away the one key that fits it. Maybe that\'s '
                'for the best—listen to that water rising."\n'
                f"[[STATE]]\n{json.dumps(patch)}\n[[END_STATE]]\n"
                '[[SUGGESTIONS]]\n["Ask Mira to unlock the door", "Inspect the causeway tide"]\n'
                "[[END_SUGGESTIONS]]"
            )

        # Scenario 3: Asking Mira about the sealed chamber
        if target_speaker == "Mira" or "mira" in lower or "chamber" in lower:
            patch = {
                "world_facts_add": [
                    "Mira believes the sealed chamber holds Oakhaven's final evacuation log"
                ],
                "trust_deltas": {"Mira": 2},
            }
            return (
                "[[SPEAKER:Mira]]\n"
                '"The bronze plaque mentions a sanctuary vault built beneath the tide line. '
                "If the settlement's final logbook survived inside, it will tell us why "
                'everyone vanished in a single night. Handle this carefully—salt air ruins '
                'vellum in minutes."\n'
                f"[[STATE]]\n{json.dumps(patch)}\n[[END_STATE]]\n"
                '[[SUGGESTIONS]]\n["Give the Brass Key to Mira", "Ask Rowan about the storm", '
                '"Unlock the sealed chamber"]\n[[END_SUGGESTIONS]]'
            )

        # Scenario 4: Talking to Rowan
        if target_speaker == "Rowan" or "rowan" in lower or "tide" in lower or "coast" in lower:
            patch = {"trust_deltas": {"Rowan": 2}}
            return (
                "[[SPEAKER:Rowan]]\n"
                '"Look at the waterline on those pilings. We have twenty minutes before the '
                "causeway floods again. Whatever's behind that iron door stayed submerged for "
                'thirty years for a reason. Keep your head."\n'
                f"[[STATE]]\n{json.dumps(patch)}\n[[END_STATE]]\n"
                '[[SUGGESTIONS]]\n["Try to unlock the sealed chamber", '
                '"Ask Mira about the plaque", '
                '"Check the exit causeway"]\n[[END_SUGGESTIONS]]'
            )

        # Generic fallback for custom stories or open-ended input
        speaker = target_speaker or "Narrator"
        return (
            f"[[SPEAKER:{speaker}]]\n"
            f'The scene shifts in response to your action: "{user_msg[:120]}". '
            "The air is tense as everyone weighs what comes next.\n"
            "[[STATE]]\n{}\n[[END_STATE]]\n"
            '[[SUGGESTIONS]]\n["Look closer at your surroundings", "Question a companion"]\n'
            "[[END_SUGGESTIONS]]"
        )

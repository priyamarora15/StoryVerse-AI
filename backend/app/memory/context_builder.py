import json
from dataclasses import dataclass
from typing import Any

from app.llm.base import estimate_tokens
from app.models.story import Character, Story


@dataclass(slots=True)
class ContextMessage:
    role: str  # user | narrator | character
    speaker_name: str
    content: str
    sequence_num: int


@dataclass(slots=True)
class ContextBuildResult:
    messages: list[dict[str, str]]
    included_recent_count: int
    estimated_input_tokens: int


class ContextBuilder:
    """
    Constructs the 4-tier prompt within a configurable input token budget:
      Tier 1: Authoritative structured story state (JSON)
      Tier 2: Rolling long-term summary of older turns
      Tier 3: Recent conversation window (newest messages prioritized)
      Tier 4: Current user input (included exactly once)
    """

    def __init__(self, token_budget: int = 3500, recent_window: int = 10) -> None:
        self.token_budget = token_budget
        self.recent_window = recent_window

    def build(
        self,
        *,
        story: Story,
        characters: list[Character],
        state_data: dict[str, Any],
        summary_text: str | None,
        recent_messages: list[ContextMessage],
        user_input: str,
        target_character: Character | None = None,
        preserve_all_unsummarized: bool = False,
    ) -> ContextBuildResult:
        system_prompt = self._build_system_prompt(
            story=story,
            characters=characters,
            state_data=state_data,
            summary_text=summary_text,
            target_character=target_character,
        )
        system_tokens = estimate_tokens(system_prompt)
        user_tokens = estimate_tokens(user_input)
        remaining_budget = max(200, self.token_budget - system_tokens - user_tokens)

        # Tier 3: keep newest messages; when preserve_all_unsummarized is True,
        # include all messages after summarized_up_to_seq so no memory gap occurs.
        sorted_msgs = sorted(recent_messages, key=lambda m: m.sequence_num)
        windowed = sorted_msgs if preserve_all_unsummarized else sorted_msgs[-self.recent_window :]
        selected_reversed: list[dict[str, str]] = []
        used_tokens = 0

        for msg in reversed(windowed):
            formatted = (
                msg.content
                if msg.role == "user"
                else f"[{msg.speaker_name}]: {msg.content}"
            )
            msg_tokens = estimate_tokens(formatted)
            if used_tokens + msg_tokens > remaining_budget and selected_reversed:
                break
            role = "user" if msg.role == "user" else "assistant"
            selected_reversed.append({"role": role, "content": formatted})
            used_tokens += msg_tokens

        selected_history = list(reversed(selected_reversed))

        # Tier 4: Current user input included exactly once at the end
        final_messages: list[dict[str, str]] = [
            {"role": "system", "content": system_prompt},
            *selected_history,
            {"role": "user", "content": user_input},
        ]
        total_est = sum(estimate_tokens(m["content"]) for m in final_messages)
        return ContextBuildResult(
            messages=final_messages,
            included_recent_count=len(selected_history),
            estimated_input_tokens=total_est,
        )

    @staticmethod
    def _build_system_prompt(
        *,
        story: Story,
        characters: list[Character],
        state_data: dict[str, Any],
        summary_text: str | None,
        target_character: Character | None,
    ) -> str:
        char_lines = []
        for c in characters:
            char_lines.append(
                f"- {c.name} ({c.role}): Personality: {c.personality} | "
                f"Motivation: {c.motivation} | Style: {c.speaking_style} | "
                f"Knowledge boundary: {c.knowledge_boundary or 'Standard world knowledge'}"
            )
        characters_block = "\n".join(char_lines)
        directed_line = (
            f"DIRECTED_TO: {target_character.name}\n"
            if target_character is not None
            else "DIRECTED_TO: Scene (choose only the most relevant 1-2 speakers)\n"
        )
        summary_block = (
            f"LONG_TERM_MEMORY_SUMMARY:\n{summary_text}\n"
            if summary_text
            else "LONG_TERM_MEMORY_SUMMARY: None yet (early in story).\n"
        )

        return (
            f"You are the StoryVerse AI Narrative Engine for '{story.title}' ({story.genre}).\n"
            f"PREMISE: {story.premise}\n\n"
            "CHARACTERS:\n"
            f"{characters_block}\n\n"
            f"{directed_line}\n"
            "TIER 1 — AUTHORITATIVE STORY STATE (HIGHEST AUTHORITY — ALWAYS overrides past "
            "dialogue or summaries if they conflict):\n"
            f"CURRENT_STATE_JSON: {json.dumps(state_data, ensure_ascii=False)}\n\n"
            f"TIER 2 — {summary_block}\n"
            "STORYTELLING RULES:\n"
            "1. Preserve player agency: NEVER invent player dialogue, decisions, or actions the "
            "player did not take, and NEVER output [[SPEAKER:Player]] or [[SPEAKER:User]].\n"
            "2. Respect inventory, ownership, and flags: check CURRENT_STATE_JSON.inventory and "
            "item_owners before narrating item use. If an item is held by another character, the "
            "player CANNOT use it directly. If flags.chamber_unlocked is false, the chamber has "
            "NEVER been opened—never describe or suggest resealing it.\n"
            "3. Keep characters distinct in voice, motivation, and knowledge boundaries—"
            "never let a character know secrets outside their knowledge boundary, and only shift "
            "opinions when supported by events.\n"
            "4. Dynamic speaker selection: only include 1–2 relevant speakers per turn. Do not "
            "force every character into every turn.\n"
            "5. Pacing & tone: write natural, emotionally believable dialogue and concise, "
            "atmospheric narration for routine turns (2–4 sentences per speaker). Avoid "
            "repetitive phrasing.\n"
            "6. Never output internal reasoning, chain-of-thought, or raw JSON inside dialogue.\n\n"
            "OUTPUT PROTOCOL (strictly required):\n"
            "Write each speaker segment starting with [[SPEAKER:Name]] on its own line (e.g. "
            "[[SPEAKER:Narrator]] or [[SPEAKER:Mira]]) followed immediately by their text with NO "
            "leading colon (:). Then output [[STATE]] followed by a single JSON object of ONLY "
            "the changed fields (omit unchanged fields). Valid keys: chapter (int), location "
            "(str), add_inventory ([str]), remove_inventory ([str]), transfer_items "
            '([{"item": "Item Name", "to_owner": "Character Name or Player"}]), '
            "trust_deltas ({Character: int}), world_facts_add ([str]), "
            "completed_events_add ([str]), "
            "active_quests_add ([str]), active_quests_remove ([str]), player_decision (str), "
            "flags_set ({flag: bool|str|int}), character_locations ({Character: str}). "
            "Example when giving multiple items: "
            '{"transfer_items": [{"item": "Brass Key", "to_owner": "Mira"}, '
            '{"item": "Rusty Crowbar", "to_owner": "Mira"}], '
            '"player_decision": "Entrusted items to Mira"}. '
            "IMPORTANT: When transferring an item to or from a character, use ONLY "
            "transfer_items (do NOT also put that item in remove_inventory). "
            "When returning an item to the player, set to_owner to \"Player\". "
            "End with [[END_STATE]]. Finally output [[SUGGESTIONS]] followed by "
            "a JSON array of 2-3 short suggested player actions that are strictly valid given "
            "the NEW post-turn inventory, ownership, and flags (e.g. if an item was just given "
            "to Mira, do NOT suggest using it yourself; suggest asking Mira to return or use it), "
            "and [[END_SUGGESTIONS]]."
        )

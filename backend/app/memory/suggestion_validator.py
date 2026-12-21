import re
from typing import Any


class SuggestionValidator:
    """
    Validates and filters AI-generated action suggestions against the latest
    authoritative story state so impossible actions (e.g., using an item held
    by another character, or resealing an unopened chamber) are never shown.
    Works generically for any story, character, and inventory item.
    """

    @staticmethod
    def filter_and_backfill(
        raw_suggestions: list[Any],
        state_data: dict[str, Any],
        valid_character_names: set[str],
        limit: int = 3,
    ) -> list[str]:
        inventory = [str(i).strip() for i in state_data.get("inventory", []) if str(i).strip()]
        inventory_lower = {i.lower() for i in inventory}
        item_owners: dict[str, str] = {
            str(k).strip(): str(v).strip()
            for k, v in (state_data.get("item_owners") or {}).items()
            if str(k).strip()
        }
        flags: dict[str, Any] = state_data.get("flags") or {}
        char_states: dict[str, Any] = state_data.get("character_states") or {}
        alive_chars = {
            name
            for name in valid_character_names
            if char_states.get(name, {}).get("alive", True)
        }

        non_player_items = {
            item: owner
            for item, owner in item_owners.items()
            if owner != "Player" and item.lower() not in inventory_lower
        }

        validated: list[str] = []
        seen_lower: set[str] = set()

        for entry in raw_suggestions:
            label = SuggestionValidator._extract_label(entry)
            if not label:
                continue
            if not SuggestionValidator._is_valid_entry(
                entry=entry,
                label=label,
                inventory_lower=inventory_lower,
                non_player_items=non_player_items,
                alive_chars=alive_chars,
                flags=flags,
            ):
                continue
            key = label.lower()
            if key not in seen_lower:
                seen_lower.add(key)
                validated.append(label)
            if len(validated) >= limit:
                break

        if len(validated) < limit:
            fallbacks = SuggestionValidator._build_state_aware_fallbacks(
                non_player_items=non_player_items,
                inventory=inventory,
                alive_chars=sorted(alive_chars),
                flags=flags,
            )
            for fb in fallbacks:
                if fb.lower() not in seen_lower:
                    seen_lower.add(fb.lower())
                    validated.append(fb)
                if len(validated) >= limit:
                    break

        return validated[:limit]

    @staticmethod
    def _extract_label(entry: Any) -> str:
        if isinstance(entry, dict):
            return str(entry.get("label") or entry.get("text") or "").strip()
        return str(entry).strip()

    @staticmethod
    def _is_valid_entry(
        *,
        entry: Any,
        label: str,
        inventory_lower: set[str],
        non_player_items: dict[str, str],
        alive_chars: set[str],
        flags: dict[str, Any],
    ) -> bool:
        # 1. Check structured metadata if provided by the model
        if isinstance(entry, dict):
            req_items = entry.get("requires_player_items") or []
            for req in req_items:
                if str(req).strip().lower() not in inventory_lower:
                    return False

            req_char = entry.get("requires_character")
            if req_char and str(req_char).strip() not in alive_chars:
                return False

            req_flags = entry.get("requires_flags") or {}
            if isinstance(req_flags, dict):
                for fk, fv in req_flags.items():
                    if flags.get(fk) != fv:
                        return False

        lower = label.lower()

        # 2. Generic check: reject direct-use / give / unlock suggestions for items
        #    not held by the player (unless explicitly asking the current holder)
        asking_holder = any(
            lower.startswith(prefix)
            for prefix in ("ask ", "request ", "persuade ", "tell ", "convince ")
        )
        direct_use_pattern = re.compile(
            r"\b(use|unlock|open|give|hand|offer|present|insert|turn)\b"
        )
        for item_name in non_player_items:
            if item_name.lower() in lower and direct_use_pattern.search(lower):
                if not asking_holder:
                    return False

        # 3. Consistency with open/locked flags
        chamber_unlocked = flags.get("chamber_unlocked")
        if chamber_unlocked is False:
            if any(
                w in lower
                for w in ("reseal", "re-seal", "close the chamber", "lock the chamber")
            ):
                return False
            # If chamber is locked and Brass Key is held by someone else, don't suggest
            # directly unlocking it yourself
            if any("key" in item.lower() for item in non_player_items):
                wants_open = (
                    "unlock" in lower
                    or "open the chamber" in lower
                    or "open the sealed" in lower
                )
                if wants_open and not asking_holder:
                    return False
        elif chamber_unlocked is True:
            if "unlock" in lower and ("chamber" in lower or "door" in lower):
                return False

        return True

    @staticmethod
    def _build_state_aware_fallbacks(
        *,
        non_player_items: dict[str, str],
        inventory: list[str],
        alive_chars: list[str],
        flags: dict[str, Any],
    ) -> list[str]:
        candidates: list[str] = []
        for item, owner in non_player_items.items():
            candidates.append(f"Ask {owner} to return the {item}")
            if "key" in item.lower() and flags.get("chamber_unlocked") is False:
                candidates.append(f"Ask {owner} to unlock the chamber")

        if flags.get("chamber_unlocked") is False:
            for item in inventory:
                if "key" in item.lower():
                    candidates.append(f"Use the {item} to unlock the sealed chamber")

        if alive_chars:
            candidates.append(f"Speak with {alive_chars[0]} about your next move")
        candidates.append("Search the surroundings for another path or clue")
        return candidates

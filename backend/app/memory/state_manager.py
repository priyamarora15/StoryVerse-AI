import copy
import re
from typing import Any

from app.core.exceptions import (
    NarrativeConstraintError,
    SemanticConsistencyError,
    ValidationError,
)
from app.schemas.turn import StatePatch


class StateManager:
    """Validates and applies restricted StatePatch updates to authoritative story state."""

    @staticmethod
    def apply_patch(
        current_state: dict[str, Any],
        patch: StatePatch,
        valid_character_names: set[str],
    ) -> tuple[dict[str, Any], list[str]]:
        next_state = copy.deepcopy(current_state)
        events: list[str] = []

        # Canonical single-owner map: every item has exactly one owner ("Player" or character).
        raw_inventory: list[str] = list(next_state.get("inventory", []))
        item_owners: dict[str, str] = {}
        for k, v in (next_state.get("item_owners") or {}).items():
            clean_k = str(k).strip()
            clean_v = str(v).strip()
            if clean_k:
                item_owners[clean_k] = clean_v or "Player"
        for item in raw_inventory:
            clean_item = str(item).strip()
            if clean_item and _find_owner_key_ci(item_owners, clean_item) is None:
                item_owners[clean_item] = "Player"

        char_states: dict[str, dict[str, Any]] = dict(next_state.get("character_states", {}))
        world_facts: list[str] = list(next_state.get("world_facts", []))
        completed_events: list[str] = list(next_state.get("completed_events", []))
        active_quests: list[str] = list(next_state.get("active_quests", []))
        player_decisions: list[str] = list(next_state.get("player_decisions", []))
        flags: dict[str, Any] = dict(next_state.get("flags", {}))

        if patch.chapter is not None:
            current_chapter = int(next_state.get("chapter", 1))
            if patch.chapter < current_chapter:
                raise ValidationError("Story chapter cannot move backwards")
            if patch.chapter != current_chapter:
                next_state["chapter"] = patch.chapter
                events.append(f"Advanced to Chapter {patch.chapter}")

        if patch.location is not None and patch.location != next_state.get("location"):
            next_state["location"] = patch.location
            events.append(f"Moved to {patch.location}")

        # 1. Additions to player inventory (reject duplicating items already owned by a character)
        for item in patch.add_inventory:
            clean = item.strip()
            if not clean:
                continue
            existing_key = _find_owner_key_ci(item_owners, clean)
            if existing_key is not None and item_owners[existing_key] != "Player":
                raise NarrativeConstraintError(
                    f"Cannot acquire '{clean}': already held by {item_owners[existing_key]}",
                    missing_item=existing_key,
                    held_by=item_owners[existing_key],
                )
            if existing_key is None:
                item_owners[clean] = "Player"
                events.append(f"Acquired {clean}")

        # Items being transferred to a character in this patch should not be double-removed
        # if the model also listed them in remove_inventory.
        transferred_to_char_ci = {
            t.item.strip().lower()
            for t in patch.transfer_items
            if t.to_owner.strip() != "Player"
        }

        # 2. Validate & apply explicit inventory removals (consumed/destroyed/lost)
        for item in patch.remove_inventory:
            clean = item.strip()
            if clean.lower() in transferred_to_char_ci:
                continue
            matched_key = _find_owner_key_ci(item_owners, clean)
            if matched_key is None or item_owners[matched_key] != "Player":
                held_by = item_owners.get(matched_key) if matched_key else None
                raise NarrativeConstraintError(
                    f"Cannot remove '{item}': not in player inventory",
                    missing_item=item,
                    held_by=held_by if held_by != "Player" else None,
                )
            item_owners.pop(matched_key, None)
            events.append(f"Removed {matched_key} from inventory")

        # 3. Validate & apply multi-item transfers atomically against current ownership
        seen_transfers_ci: set[str] = set()
        for transfer in patch.transfer_items:
            item_raw = transfer.item.strip()
            item_ci = item_raw.lower()
            if item_ci in seen_transfers_ci:
                raise ValidationError(f"Duplicate transfer for item '{item_raw}' in single turn")
            seen_transfers_ci.add(item_ci)

            target = transfer.to_owner.strip()
            if target != "Player" and target not in valid_character_names:
                raise ValidationError(f"Invalid item recipient '{target}'")

            matched_key = _find_owner_key_ci(item_owners, item_raw)

            if target == "Player":
                # Character returning an item to the player: character MUST actually possess it
                if matched_key is None or item_owners[matched_key] == "Player":
                    raise NarrativeConstraintError(
                        f"No companion possesses '{item_raw}' to return it",
                        missing_item=item_raw,
                        held_by=None,
                    )
                prev_owner = item_owners[matched_key]
                if transfer.from_owner and transfer.from_owner.strip() != prev_owner:
                    raise NarrativeConstraintError(
                        f"{transfer.from_owner.strip()} does not possess '{matched_key}'",
                        missing_item=matched_key,
                        held_by=prev_owner,
                    )
                item_owners[matched_key] = "Player"
                events.append(f"Received {matched_key} from {prev_owner}")
            else:
                # Player giving an item to a character: player MUST possess it
                if matched_key is None or item_owners[matched_key] != "Player":
                    held_by = item_owners.get(matched_key) if matched_key else None
                    raise NarrativeConstraintError(
                        f"Cannot give '{item_raw}' to {target}: not in player inventory",
                        missing_item=item_raw,
                        held_by=held_by if held_by != "Player" else None,
                    )
                item_owners[matched_key] = target
                events.append(f"Gave {matched_key} to {target}")

        # Derive player inventory strictly from single-owner map
        inventory = [k for k, owner in item_owners.items() if owner == "Player"]

        # 4. Validate & apply flags (enforce key ownership rule for chamber_unlocked)
        was_unlocked = bool(flags.get("chamber_unlocked", False))
        for key, value in patch.flags_set.items():
            if key == "chamber_unlocked" and value is True and not was_unlocked:
                if _find_ci(inventory, "Brass Key") is None:
                    held_by = _find_owner_ci(item_owners, "Brass Key")
                    raise NarrativeConstraintError(
                        "Cannot unlock the sealed chamber without possessing the Brass Key",
                        missing_item="Brass Key",
                        held_by=held_by,
                    )
            flags[key] = value

        # 5. Validate & apply trust deltas
        for char_name, delta in patch.trust_deltas.items():
            if char_name not in valid_character_names:
                raise ValidationError(f"Unknown character '{char_name}' in trust_deltas")
            clamped_delta = max(-25, min(25, int(delta)))
            entry = dict(char_states.get(char_name, {"trust": 50, "alive": True}))
            entry["trust"] = max(0, min(100, int(entry.get("trust", 50)) + clamped_delta))
            char_states[char_name] = entry

        for char_name, loc in patch.character_locations.items():
            if char_name not in valid_character_names:
                raise ValidationError(f"Unknown character '{char_name}' in character_locations")
            entry = dict(char_states.get(char_name, {"trust": 50, "alive": True}))
            entry["location"] = loc
            char_states[char_name] = entry

        for fact in patch.world_facts_add:
            clean = fact.strip()
            if clean and clean not in world_facts:
                world_facts.append(clean)

        for evt in patch.completed_events_add:
            clean = evt.strip()
            if clean and clean not in completed_events:
                completed_events.append(clean)
                events.append(clean)

        for quest in patch.active_quests_add:
            clean = quest.strip()
            if clean and clean not in active_quests:
                active_quests.append(clean)

        for quest in patch.active_quests_remove:
            if quest in active_quests:
                active_quests.remove(quest)

        # Automatically retire completed chamber/key objectives when chamber unlocks
        if not was_unlocked and bool(flags.get("chamber_unlocked", False)):
            active_quests = [
                q
                for q in active_quests
                if "sealed chamber" not in q.lower() and "brass key" not in q.lower()
            ]
            unlock_evt = "Unlocked the sealed chamber"
            if unlock_evt not in completed_events:
                completed_events.append(unlock_evt)
                events.append(unlock_evt)

        if patch.player_decision:
            clean_dec = patch.player_decision.strip()
            if clean_dec and clean_dec not in player_decisions:
                player_decisions.append(clean_dec)
                events.append(f"Decision: {clean_dec}")

        next_state["inventory"] = inventory
        next_state["item_owners"] = item_owners
        next_state["character_states"] = char_states
        next_state["world_facts"] = world_facts[-30:]
        next_state["completed_events"] = completed_events[-30:]
        next_state["active_quests"] = active_quests
        next_state["player_decisions"] = player_decisions[-20:]
        next_state["flags"] = flags

        return next_state, events

    @staticmethod
    def validate_semantic_consistency(
        generated_segments: list[tuple[str, str]],
        new_state: dict[str, Any],
        *,
        pre_turn_state: dict[str, Any] | None = None,
        user_input: str = "",
    ) -> None:
        """
        Verify that generated narrative does not contradict the authoritative post-turn
        state (e.g. claiming a locked chamber swung open while chamber_unlocked is false,
        or claiming a character kept/took an item that remains in player inventory).
        """
        flags = new_state.get("flags") or {}
        item_owners: dict[str, str] = new_state.get("item_owners") or {}
        combined = " ".join(text.lower() for _, text in generated_segments)

        if flags.get("chamber_unlocked") is False:
            unlock_claim = re.search(
                r"\b(door|chamber|vault)\s+(swings?|creaks?|slides?)\s+open\b"
                r"|\bthe\s+bolt\s+retracts\b"
                r"|\byou\s+unlock\s+the\s+(sealed\s+)?(chamber|door)\b",
                combined,
            )
            if unlock_claim:
                held_by = _find_owner_ci(item_owners, "Brass Key")
                raise NarrativeConstraintError(
                    "Generated narrative claimed the chamber unlocked while it remains locked",
                    missing_item="Brass Key",
                    held_by=held_by,
                )

        # Detect incomplete multi-item transfer or contradictory item-retention claims:
        # if an item is still owned by Player in new_state, a character must not claim
        # they are keeping/holding it, nor should an explicit multi-item give leave items behind
        # when the narrative confirms taking them.
        for item_name, owner in item_owners.items():
            item_lower = item_name.lower()
            if owner == "Player":
                keep_claim = re.search(
                    rf"\b(keep|keeping|hold(?:ing)?\s+onto|retain(?:ing)?|safekeeping)\b[^.!?]*\b{re.escape(item_lower)}\b"
                    rf"|\b{re.escape(item_lower)}\b[^.!?]*\b(stays?\s+with\s+me|in\s+my\s+keeping|i['’]?ll\s+keep)\b",
                    combined,
                )
                if keep_claim:
                    raise SemanticConsistencyError(
                        f"Narrative claimed a companion kept '{item_name}', "
                        "but state patch left ownership with Player"
                    )

        if pre_turn_state and user_input:
            lower_in = user_input.lower()
            pre_inv = [str(i) for i in pre_turn_state.get("inventory", [])]
            if any(w in lower_in for w in ("give", "hand", "entrust")) and "return" not in lower_in:
                mentioned = [it for it in pre_inv if it.lower() in lower_in]
                if len(mentioned) >= 2:
                    still_with_player = [
                        it
                        for it in mentioned
                        if item_owners.get(_find_owner_key_ci(item_owners, it) or "", "Player")
                        == "Player"
                    ]
                    if still_with_player and len(still_with_player) < len(mentioned):
                        raise SemanticConsistencyError(
                            f"Incomplete multi-item transfer: {still_with_player} remained "
                            "in player inventory"
                        )


def _find_ci(items: list[str], target: str) -> str | None:
    target_lower = target.strip().lower()
    for item in items:
        if item.strip().lower() == target_lower:
            return item
    return None


def _find_owner_key_ci(item_owners: dict[str, str], target: str) -> str | None:
    target_lower = target.strip().lower()
    for key in item_owners:
        if key.strip().lower() == target_lower:
            return key
    return None


def _find_owner_ci(item_owners: dict[str, str], target: str) -> str | None:
    key = _find_owner_key_ci(item_owners, target)
    if key is None:
        return None
    owner = item_owners[key]
    return owner if owner != "Player" else None

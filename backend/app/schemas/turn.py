from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator


class ItemTransfer(BaseModel):
    item: str = Field(min_length=1, max_length=120)
    to_owner: str = Field(min_length=1, max_length=120)
    from_owner: str | None = Field(default=None, max_length=120)


class StatePatch(BaseModel):
    """Validated, restricted state changes emitted by the AI engine."""

    chapter: int | None = Field(default=None, ge=1, le=100)
    location: str | None = Field(default=None, min_length=1, max_length=160)
    add_inventory: list[str] = Field(default_factory=list)
    remove_inventory: list[str] = Field(default_factory=list)
    transfer_items: list[ItemTransfer] = Field(default_factory=list)
    trust_deltas: dict[str, int] = Field(default_factory=dict)
    world_facts_add: list[str] = Field(default_factory=list)
    completed_events_add: list[str] = Field(default_factory=list)
    active_quests_add: list[str] = Field(default_factory=list)
    active_quests_remove: list[str] = Field(default_factory=list)
    player_decision: str | None = Field(default=None, max_length=400)
    flags_set: dict[str, bool | str | int] = Field(default_factory=dict)
    character_locations: dict[str, str] = Field(default_factory=dict)

    @field_validator(
        "add_inventory",
        "remove_inventory",
        "transfer_items",
        "world_facts_add",
        "completed_events_add",
        "active_quests_add",
        "active_quests_remove",
        mode="before",
    )
    @classmethod
    def _none_to_empty_list(cls, v: Any) -> Any:
        return [] if v is None else v

    @field_validator("trust_deltas", "flags_set", "character_locations", mode="before")
    @classmethod
    def _none_to_empty_dict(cls, v: Any) -> Any:
        return {} if v is None else v


class TurnSubmitPayload(BaseModel):
    client_request_id: str = Field(min_length=1, max_length=120)
    user_input: str = Field(min_length=1, max_length=2000)
    target_character_id: str | None = None


class TurnRead(BaseModel):
    id: str
    session_id: str
    client_request_id: str
    user_input: str
    target_character_id: str | None
    status: str
    expected_state_version: int
    resulting_state_version: int | None
    error_message: str | None
    suggested_actions: list[str]
    created_at: datetime
    completed_at: datetime | None

    model_config = {"from_attributes": True}


class UsageRecordRead(BaseModel):
    id: str
    operation: str
    provider: str
    model: str
    input_tokens: int
    cached_input_tokens: int = 0
    output_tokens: int
    total_tokens: int
    is_estimated: bool
    ttft_ms: int | None
    latency_ms: int
    estimated_cost_usd: float | None
    context_message_count: int
    summarized_message_count: int
    success: bool
    error_code: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class SessionInspectorRead(BaseModel):
    session_id: str
    state_version: int
    state_data: dict[str, Any]
    recent_events: list[dict[str, Any]]
    total_messages: int
    recent_context_window: int
    summarized_message_count: int
    summary_text: str | None
    provider: str
    model: str
    is_mock_mode: bool
    total_input_tokens: int
    total_cached_input_tokens: int = 0
    total_output_tokens: int
    last_ttft_ms: int | None
    last_latency_ms: int | None
    total_estimated_cost_usd: float | None
    billed_cost_usd: float | None = None
    estimated_only_cost_usd: float | None = None
    has_estimated_usage: bool = False
    last_suggested_actions: list[str] = Field(default_factory=list)
    recent_usage: list[UsageRecordRead]

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class CharacterCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    role: str = Field(min_length=1, max_length=120)
    personality: str = Field(min_length=1, max_length=1000)
    motivation: str = Field(min_length=1, max_length=1000)
    speaking_style: str = Field(min_length=1, max_length=500)
    knowledge_boundary: str = Field(default="", max_length=1000)
    initial_trust: int = Field(default=50, ge=0, le=100)
    accent_color: str = Field(default="#818cf8", max_length=32)


class CharacterRead(BaseModel):
    id: str
    story_id: str
    name: str
    role: str
    personality: str
    motivation: str
    speaking_style: str
    knowledge_boundary: str
    initial_trust: int
    accent_color: str
    created_at: datetime

    model_config = {"from_attributes": True}


class StoryCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    genre: str = Field(default="Dark Fantasy", min_length=1, max_length=100)
    premise: str = Field(min_length=10, max_length=3000)
    opening_narration: str = Field(min_length=10, max_length=3000)
    starting_location: str = Field(default="Opening Scene", min_length=1, max_length=120)
    starting_inventory: list[str] = Field(default_factory=list)
    starting_quests: list[str] = Field(default_factory=list)
    characters: list[CharacterCreate] = Field(min_length=1, max_length=8)
    owner_id: str = Field(default="anonymous", min_length=1, max_length=120)


class StoryRead(BaseModel):
    id: str
    title: str
    genre: str
    premise: str
    opening_narration: str
    initial_state: dict[str, Any]
    is_template: bool
    owner_id: str = "anonymous"
    created_at: datetime
    characters: list[CharacterRead] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class SessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    owner_id: str = Field(default="anonymous", min_length=1, max_length=120)


class SessionRead(BaseModel):
    id: str
    story_id: str
    owner_id: str
    title: str
    current_state_version: int
    last_played_at: datetime
    created_at: datetime
    story_title: str | None = None
    story_genre: str | None = None

    model_config = {"from_attributes": True}


class MessageRead(BaseModel):
    id: str
    session_id: str
    turn_id: str | None
    sequence_num: int
    role: str
    character_id: str | None
    speaker_name: str
    content: str
    created_at: datetime

    model_config = {"from_attributes": True}


class StoryStateRead(BaseModel):
    id: str
    session_id: str
    version: int
    turn_id: str | None
    state_data: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}

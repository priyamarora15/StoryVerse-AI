import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

JSONB_COMPAT = JSONB().with_variant(JSON(), "sqlite")


def utcnow() -> datetime:
    return datetime.now(UTC)


class Story(Base):
    """A story template or user-created story world."""

    __tablename__ = "stories"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    genre: Mapped[str] = mapped_column(String(100), nullable=False, default="Dark Fantasy")
    premise: Mapped[str] = mapped_column(Text, nullable=False)
    opening_narration: Mapped[str] = mapped_column(Text, nullable=False)
    initial_state: Mapped[dict[str, Any]] = mapped_column(
        JSONB_COMPAT, nullable=False, default=dict
    )
    is_template: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    owner_id: Mapped[str] = mapped_column(
        String(120), nullable=False, default="anonymous", index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    characters: Mapped[list["Character"]] = relationship(
        back_populates="story",
        cascade="all, delete-orphan",
        order_by="Character.created_at",
    )


class Character(Base):
    """An AI-driven character belonging to a story."""

    __tablename__ = "characters"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    story_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    role: Mapped[str] = mapped_column(String(120), nullable=False)
    personality: Mapped[str] = mapped_column(Text, nullable=False)
    motivation: Mapped[str] = mapped_column(Text, nullable=False)
    speaking_style: Mapped[str] = mapped_column(Text, nullable=False)
    knowledge_boundary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    initial_trust: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    accent_color: Mapped[str] = mapped_column(String(32), nullable=False, default="#818cf8")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    story: Mapped["Story"] = relationship(back_populates="characters")

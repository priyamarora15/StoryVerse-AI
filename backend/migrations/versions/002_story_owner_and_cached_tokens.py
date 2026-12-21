"""Add story owner_id and cached_input_tokens

Revision ID: 002_story_owner_cached
Revises: 001_initial
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "002_story_owner_cached"
down_revision: str | None = "001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "stories",
        sa.Column(
            "owner_id",
            sa.String(length=120),
            nullable=False,
            server_default="anonymous",
        ),
    )
    op.create_index("ix_stories_owner_id", "stories", ["owner_id"])

    # Backfill custom stories' owner_id from their originating session so existing
    # custom stories remain scoped to their creator without losing data.
    op.execute(
        """
        UPDATE stories s
        SET owner_id = sub.owner_id
        FROM (
            SELECT DISTINCT ON (story_id) story_id, owner_id
            FROM story_sessions
            ORDER BY story_id, created_at ASC
        ) sub
        WHERE s.id = sub.story_id AND s.is_template = false
        """
    )

    op.add_column(
        "llm_usage_records",
        sa.Column(
            "cached_input_tokens",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )


def downgrade() -> None:
    op.drop_column("llm_usage_records", "cached_input_tokens")
    op.drop_index("ix_stories_owner_id", table_name="stories")
    op.drop_column("stories", "owner_id")

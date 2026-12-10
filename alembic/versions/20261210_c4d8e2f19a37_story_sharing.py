"""Heritage stories can be shared publicly.

A completed story session's notes appear on the producer's page and in Stories of Al Dhafra
only when the student chose to share them and the business hasn't hidden them.

Revision ID: c4d8e2f19a37
Revises: b1e5c0a7d2f4
Create Date: 2026-12-10
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4d8e2f19a37"
down_revision: str | None = "b1e5c0a7d2f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("story_sessions", sa.Column("shared_publicly", sa.Boolean(), nullable=False,
                                              server_default=sa.false()))
    op.add_column("story_sessions", sa.Column("hidden_by_business_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_story_sessions_public", "story_sessions", ["status"],
                    postgresql_where=sa.text("shared_publicly AND hidden_by_business_at IS NULL"))


def downgrade() -> None:
    op.drop_index("ix_story_sessions_public", table_name="story_sessions")
    op.drop_column("story_sessions", "hidden_by_business_at")
    op.drop_column("story_sessions", "shared_publicly")

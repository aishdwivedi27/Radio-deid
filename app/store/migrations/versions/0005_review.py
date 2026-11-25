"""review decisions: checkboxes, approval note, reject/exclude reason; full-size image views (Phase 5)

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-25 10:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

_VERSION_COLUMNS = (
    "checks_json TEXT NOT NULL DEFAULT '{}'",
    "approval_note TEXT",
    "decision_reason VARCHAR(40)",
    "decision_note TEXT",
)


def upgrade() -> None:
    for column in _VERSION_COLUMNS:
        op.execute(f"ALTER TABLE record_versions ADD COLUMN {column}")
    op.create_table(
        "review_views",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("record_id", sa.String(13), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("image_id", sa.String(32), nullable=False),
        sa.Column("user_id", sa.String(40), nullable=False),
        sa.Column("viewed_at", sa.String(32), nullable=False),
        sa.UniqueConstraint("record_id", "version", "image_id", "user_id"),
    )
    op.create_index("ix_review_views_record", "review_views", ["record_id", "version"])


def downgrade() -> None:
    op.drop_index("ix_review_views_record", table_name="review_views")
    op.drop_table("review_views")
    for column in reversed(_VERSION_COLUMNS):
        op.execute(f"ALTER TABLE record_versions DROP COLUMN {column.split()[0]}")

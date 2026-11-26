"""releases: package checksum, counts, cohort filter and failure reason (Phase 5)

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-26 12:00:00
"""

from __future__ import annotations

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

_RELEASE_COLUMNS = (
    "zip_sha256 VARCHAR(64)",
    "record_count INTEGER NOT NULL DEFAULT 0",
    "image_count INTEGER NOT NULL DEFAULT 0",
    "filter_json TEXT NOT NULL DEFAULT '{}'",
    "failure_json TEXT",
    "completed_at VARCHAR(32)",
)


def upgrade() -> None:
    for column in _RELEASE_COLUMNS:
        op.execute(f"ALTER TABLE releases ADD COLUMN {column}")


def downgrade() -> None:
    for column in reversed(_RELEASE_COLUMNS):
        op.execute(f"ALTER TABLE releases DROP COLUMN {column.split()[0]}")

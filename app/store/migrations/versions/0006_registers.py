"""registers: who opened a breach and who paused releases, and when (Phase 5)

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-26 10:00:00
"""

from __future__ import annotations

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

_BREACH_COLUMNS = (
    "opened_by VARCHAR(40) NOT NULL DEFAULT ''",
    "paused_by VARCHAR(40)",
    "paused_at VARCHAR(32)",
    "closed_by VARCHAR(40)",
)


def upgrade() -> None:
    for column in _BREACH_COLUMNS:
        op.execute(f"ALTER TABLE breaches ADD COLUMN {column}")
    op.execute("ALTER TABLE licensees ADD COLUMN updated_at VARCHAR(32)")


def downgrade() -> None:
    op.execute("ALTER TABLE licensees DROP COLUMN updated_at")
    for column in reversed(_BREACH_COLUMNS):
        op.execute(f"ALTER TABLE breaches DROP COLUMN {column.split()[0]}")

"""record_versions: the Custodian's decision on a face-near MR (rules 1.3, D-068)

Head-region CT/MR is no longer defaced. MR of the face-near regions waits for the Custodian, who accepts
it as scanned (then a reviewer may approve it) or excludes it.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-07 18:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("centre_decision", sa.String(length=10)),
    ("centre_decided_by", sa.String(length=40)),
    ("centre_decided_at", sa.String(length=32)),
)


def upgrade() -> None:
    with op.batch_alter_table("record_versions", schema=None) as batch_op:
        for name, kind in _COLUMNS:
            batch_op.add_column(sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("record_versions", schema=None) as batch_op:
        for name, _ in reversed(_COLUMNS):
            batch_op.drop_column(name)

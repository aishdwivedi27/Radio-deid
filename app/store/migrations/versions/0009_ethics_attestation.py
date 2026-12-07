"""ethics_approval: recorded by attestation (CR-02, D-065)

The Custodian attests that the approval letter has been read and is held on file as a hard copy, and enters
only its reference number and approval date. The other columns stay for approvals recorded before CR-02 and
are NULL from now on (SQLite CHECK constraints pass on NULL).

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-07 12:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

_NOW_OPTIONAL = (
    ("committee_name", sa.String(length=200)),
    ("protocol_version", sa.String(length=40)),
    ("expiry_date", sa.String(length=10)),
    ("archive_start", sa.String(length=10)),
    ("waiver_cutoff", sa.String(length=10)),
    ("cohort_cap", sa.Integer()),
    ("cap_unit", sa.String(length=8)),
    ("notice_start", sa.String(length=10)),
    ("optout_window_days", sa.Integer()),
)


def upgrade() -> None:
    with op.batch_alter_table("ethics_approval", schema=None) as batch_op:
        for name, kind in _NOW_OPTIONAL:
            batch_op.alter_column(name, existing_type=kind, nullable=True)
        batch_op.add_column(sa.Column("attested", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.execute("DELETE FROM ethics_approval WHERE attested = 1")
    with op.batch_alter_table("ethics_approval", schema=None) as batch_op:
        batch_op.drop_column("attested")
        for name, kind in _NOW_OPTIONAL:
            batch_op.alter_column(name, existing_type=kind, nullable=False)

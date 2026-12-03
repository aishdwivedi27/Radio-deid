"""withdrawals: reason DEFECT under a breach, without a list version (Phase 7 inc9, D-061)

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-03 18:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("withdrawals", schema=None) as batch_op:
        batch_op.alter_column("list_version_id", existing_type=sa.Integer(), nullable=True)
        batch_op.add_column(sa.Column("breach_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key("fk_withdrawals_breach_id", "breaches", ["breach_id"], ["id"])


def downgrade() -> None:
    op.execute("DELETE FROM withdrawals WHERE list_version_id IS NULL")
    with op.batch_alter_table("withdrawals", schema=None) as batch_op:
        batch_op.drop_constraint("fk_withdrawals_breach_id", type_="foreignkey")
        batch_op.drop_column("breach_id")
        batch_op.alter_column("list_version_id", existing_type=sa.Integer(), nullable=False)

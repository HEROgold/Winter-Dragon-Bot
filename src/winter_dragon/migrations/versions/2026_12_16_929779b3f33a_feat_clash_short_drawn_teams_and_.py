"""feat(clash): short drawn teams and members left over.

Revision ID: 929779b3f33a
Revises: 45e507ad3a3e
Create Date: 2026-12-16 00:02:10.740792
"""

import sqlalchemy as sa
from alembic import op


revision: str = "929779b3f33a"
down_revision: str | None = "45e507ad3a3e"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Add whether a drawn team played together, and which entry a member was left over from."""
    op.add_column("clashentry", sa.Column("played_together", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("clashentry", "played_together", server_default=None)
    op.add_column("clashpoolmember", sa.Column("left_entry_id", sa.Integer(), nullable=True))
    op.create_foreign_key(op.f("fk_clashpoolmember_left_entry_id"), "clashpoolmember", "clashentry", ["left_entry_id"], ["id"])


def downgrade() -> None:
    """Drop both."""
    op.drop_constraint(op.f("fk_clashpoolmember_left_entry_id"), "clashpoolmember", type_="foreignkey")
    op.drop_column("clashpoolmember", "left_entry_id")
    op.drop_column("clashentry", "played_together")

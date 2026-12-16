"""feat(clash): abandoned Clashes.

Revision ID: 774d10366611
Revises: 57f82792fc0c
Create Date: 2026-12-16 00:17:13.377344
"""

import sqlalchemy as sa
from alembic import op


revision: str = "774d10366611"
down_revision: str | None = "57f82792fc0c"
branch_labels: str | None = None
depends_on: str | None = None

TABLES = ("clashpost", "clashregistration")


def upgrade() -> None:
    """Add whether a Clash's message was deleted; those stored before were not."""
    for table in TABLES:
        op.add_column(table, sa.Column("abandoned", sa.Boolean(), nullable=False, server_default=sa.false()))
        op.alter_column(table, "abandoned", server_default=None)


def downgrade() -> None:
    """Drop whether a Clash's message was deleted."""
    for table in TABLES:
        op.drop_column(table, "abandoned")

"""feat(clash): follow Clash teams in the client and remind captains before lock-in (#571).

Revision ID: 01c572f18ce8
Revises: fb6f101d4b78
Create Date: 2026-12-08 12:00:00.000000
"""

import sqlalchemy as sa
from alembic import op


revision: str = "01c572f18ce8"
down_revision: str | None = "fb6f101d4b78"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "clashreminder",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("registration_id", sa.Integer(), nullable=False),
        sa.Column("day_id", sa.Integer(), nullable=False),
        sa.Column("channel_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["day_id"], ["clashday.id"], name=op.f("fk_clashreminder_day_id")),
        sa.ForeignKeyConstraint(["registration_id"], ["clashregistration.id"], name=op.f("fk_clashreminder_registration_id")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_clashreminder_alive_only",
        "clashreminder",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_clashreminder_day_id"), "clashreminder", ["day_id"], unique=False)
    op.create_index(op.f("ix_clashreminder_id"), "clashreminder", ["id"], unique=True)
    op.create_index(op.f("ix_clashreminder_registration_id"), "clashreminder", ["registration_id"], unique=False)
    op.create_index("uq_clashreminder_natural_key", "clashreminder", ["registration_id", "day_id"], unique=True)
    op.add_column("clashentryplayer", sa.Column("in_client", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    """Undo this revision."""
    op.drop_column("clashentryplayer", "in_client")
    op.drop_table("clashreminder")

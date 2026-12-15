"""feat(clash): remove /clash schedule and skipping a Clash.

Revision ID: 1f027d8f3c00
Revises: 2fdeee4a77a7
Create Date: 2026-12-15 23:10:20.419080
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "1f027d8f3c00"
down_revision: str | None = "2fdeee4a77a7"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Drop the table of skipped Clashes, with its rows: skipping was removed."""
    op.drop_table("skippedclash")


def downgrade() -> None:
    """Bring the empty table back."""
    op.create_table(
        "skippedclash",
        sa.Column("id", sa.BIGINT(), autoincrement=True, nullable=False),
        sa.Column("created_at", postgresql.TIMESTAMP(timezone=True), autoincrement=False, nullable=False),
        sa.Column("updated_at", postgresql.TIMESTAMP(timezone=True), autoincrement=False, nullable=False),
        sa.Column("deleted_at", postgresql.TIMESTAMP(timezone=True), autoincrement=False, nullable=True),
        sa.Column("guild_id", sa.BIGINT(), autoincrement=False, nullable=False),
        sa.Column("first_day_id", sa.INTEGER(), autoincrement=False, nullable=False),
        sa.ForeignKeyConstraint(["first_day_id"], ["clashday.id"], name=op.f("fk_skippedclash_first_day_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("skippedclash_pkey")),
    )
    op.create_index(op.f("uq_skippedclash_natural_key"), "skippedclash", ["guild_id", "first_day_id"], unique=True)
    op.create_index(op.f("ix_skippedclash_id"), "skippedclash", ["id"], unique=True)
    op.create_index(op.f("ix_skippedclash_guild_id"), "skippedclash", ["guild_id"], unique=False)
    op.create_index(op.f("ix_skippedclash_first_day_id"), "skippedclash", ["first_day_id"], unique=False)
    op.create_index(
        op.f("idx_skippedclash_alive_only"),
        "skippedclash",
        ["id"],
        unique=False,
        postgresql_where="(deleted_at IS NULL)",
    )

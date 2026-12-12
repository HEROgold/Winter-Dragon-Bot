"""feat(clash): /clash schedule lists the season and organisers can skip a Clash (#567).

Revision ID: 13a994f9a06f
Revises: 2f430ad20d48
Create Date: 2026-12-08 12:00:00.000000
"""

import sqlalchemy as sa
from alembic import op


revision: str = "13a994f9a06f"
down_revision: str | None = "2f430ad20d48"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "skippedclash",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("guild_id", sa.BigInteger(), nullable=False),
        sa.Column("first_day_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["first_day_id"], ["clashday.id"], name=op.f("fk_skippedclash_first_day_id")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_skippedclash_alive_only",
        "skippedclash",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_skippedclash_first_day_id"), "skippedclash", ["first_day_id"], unique=False)
    op.create_index(op.f("ix_skippedclash_guild_id"), "skippedclash", ["guild_id"], unique=False)
    op.create_index(op.f("ix_skippedclash_id"), "skippedclash", ["id"], unique=True)
    op.create_index("uq_skippedclash_natural_key", "skippedclash", ["guild_id", "first_day_id"], unique=True)


def downgrade() -> None:
    """Undo this revision."""
    op.drop_table("skippedclash")

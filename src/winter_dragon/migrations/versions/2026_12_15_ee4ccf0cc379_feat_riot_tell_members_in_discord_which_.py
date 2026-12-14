"""feat(riot): tell members in Discord which Riot account they linked.

Revision ID: ee4ccf0cc379
Revises: 83722e88c125
Create Date: 2026-12-15 00:21:28.090992
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "ee4ccf0cc379"
down_revision: str | None = "83722e88c125"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "linknotice",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("puuid", sa.String(), nullable=False),
        sa.Column("game_name", sa.String(), nullable=False),
        sa.Column("tag_line", sa.String(), nullable=False),
        sa.Column("platform", postgresql.ENUM(name="platform", create_type=False), nullable=False),
        sa.Column("proven_by", postgresql.ENUM(name="provenby", create_type=False), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_linknotice_alive_only",
        "linknotice",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_linknotice_id"), "linknotice", ["id"], unique=True)
    op.create_index(op.f("ix_linknotice_puuid"), "linknotice", ["puuid"], unique=False)
    op.create_index(op.f("ix_linknotice_user_id"), "linknotice", ["user_id"], unique=False)
    op.create_index("uq_linknotice_natural_key", "linknotice", ["user_id", "puuid"], unique=True)


def downgrade() -> None:
    """Undo this revision."""
    op.drop_index("uq_linknotice_natural_key", table_name="linknotice")
    op.drop_index(op.f("ix_linknotice_user_id"), table_name="linknotice")
    op.drop_index(op.f("ix_linknotice_puuid"), table_name="linknotice")
    op.drop_index(op.f("ix_linknotice_id"), table_name="linknotice")
    op.drop_index(
        "idx_linknotice_alive_only",
        table_name="linknotice",
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.drop_table("linknotice")

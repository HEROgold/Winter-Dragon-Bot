"""feat(clash): post each Clash and make its Discord events (#566).

Revision ID: 2f430ad20d48
Revises: 9ac8047727fa
Create Date: 2026-12-08 12:00:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "2f430ad20d48"
down_revision: str | None = "9ac8047727fa"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "clashday",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("riot_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "platform",
            postgresql.ENUM(name="platform", create_type=False),
            nullable=False,
        ),
        sa.Column("theme_id", sa.Integer(), nullable=False),
        sa.Column("name_key", sa.String(), nullable=False),
        sa.Column("name_key_secondary", sa.String(), nullable=False),
        sa.Column("lock_in_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cancelled", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_clashday_alive_only",
        "clashday",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_clashday_id"), "clashday", ["id"], unique=True)
    op.create_index(op.f("ix_clashday_starts_at"), "clashday", ["starts_at"], unique=False)
    op.create_index("uq_clashday_natural_key", "clashday", ["riot_id", "platform"], unique=True)
    op.create_table(
        "clashpost",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("guild_id", sa.BigInteger(), nullable=False),
        sa.Column("first_day_id", sa.Integer(), nullable=False),
        sa.Column("channel_id", sa.BigInteger(), nullable=False),
        sa.Column("message_id", sa.BigInteger(), nullable=False),
        sa.Column("signature", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["first_day_id"], ["clashday.id"], name=op.f("fk_clashpost_first_day_id")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_clashpost_alive_only",
        "clashpost",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_clashpost_first_day_id"), "clashpost", ["first_day_id"], unique=False)
    op.create_index(op.f("ix_clashpost_guild_id"), "clashpost", ["guild_id"], unique=False)
    op.create_index(op.f("ix_clashpost_id"), "clashpost", ["id"], unique=True)
    op.create_index("uq_clashpost_natural_key", "clashpost", ["guild_id", "first_day_id"], unique=True)
    op.create_table(
        "scheduledeventlink",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("guild_id", sa.BigInteger(), nullable=False),
        sa.Column("day_id", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.BigInteger(), nullable=False),
        sa.Column("closed", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["day_id"], ["clashday.id"], name=op.f("fk_scheduledeventlink_day_id")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_scheduledeventlink_alive_only",
        "scheduledeventlink",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_scheduledeventlink_day_id"), "scheduledeventlink", ["day_id"], unique=False)
    op.create_index(op.f("ix_scheduledeventlink_guild_id"), "scheduledeventlink", ["guild_id"], unique=False)
    op.create_index(op.f("ix_scheduledeventlink_id"), "scheduledeventlink", ["id"], unique=True)
    op.create_index("uq_scheduledeventlink_natural_key", "scheduledeventlink", ["guild_id", "day_id"], unique=True)


def downgrade() -> None:
    """Undo this revision."""
    op.drop_table("scheduledeventlink")
    op.drop_table("clashpost")
    op.drop_table("clashday")

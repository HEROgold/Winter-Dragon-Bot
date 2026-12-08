"""feat(clash): registration board where captains enter teams and members confirm each day (#568).

Revision ID: 7065c6b82ed7
Revises: 13a994f9a06f
Create Date: 2026-12-08 12:00:00.000000
"""

import sqlalchemy as sa
from alembic import op


revision: str = "7065c6b82ed7"
down_revision: str | None = "13a994f9a06f"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "clashregistration",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("guild_id", sa.BigInteger(), nullable=False),
        sa.Column("first_day_id", sa.Integer(), nullable=False),
        sa.Column("channel_id", sa.BigInteger(), nullable=False),
        sa.Column("message_id", sa.BigInteger(), nullable=False),
        sa.Column("signature", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["first_day_id"], ["clashday.id"], name=op.f("fk_clashregistration_first_day_id")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_clashregistration_alive_only",
        "clashregistration",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_clashregistration_first_day_id"), "clashregistration", ["first_day_id"], unique=False)
    op.create_index(op.f("ix_clashregistration_guild_id"), "clashregistration", ["guild_id"], unique=False)
    op.create_index(op.f("ix_clashregistration_id"), "clashregistration", ["id"], unique=True)
    op.create_index("uq_clashregistration_natural_key", "clashregistration", ["guild_id", "first_day_id"], unique=True)
    op.create_table(
        "clashentry",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("registration_id", sa.Integer(), nullable=False),
        sa.Column("day_id", sa.Integer(), nullable=False),
        sa.Column("team_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["day_id"], ["clashday.id"], name=op.f("fk_clashentry_day_id")),
        sa.ForeignKeyConstraint(["registration_id"], ["clashregistration.id"], name=op.f("fk_clashentry_registration_id")),
        sa.ForeignKeyConstraint(["team_id"], ["team.id"], name=op.f("fk_clashentry_team_id")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_clashentry_alive_only",
        "clashentry",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_clashentry_day_id"), "clashentry", ["day_id"], unique=False)
    op.create_index(op.f("ix_clashentry_id"), "clashentry", ["id"], unique=True)
    op.create_index(op.f("ix_clashentry_registration_id"), "clashentry", ["registration_id"], unique=False)
    op.create_index(op.f("ix_clashentry_team_id"), "clashentry", ["team_id"], unique=False)
    op.create_index("uq_clashentry_natural_key", "clashentry", ["registration_id", "day_id", "team_id"], unique=True)
    op.create_table(
        "clashentryplayer",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("entry_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("confirmation", sa.Enum("PENDING", "CONFIRMED", "DECLINED", name="confirmation"), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["account_id"], ["linkedaccount.id"], name=op.f("fk_clashentryplayer_account_id")),
        sa.ForeignKeyConstraint(["entry_id"], ["clashentry.id"], name=op.f("fk_clashentryplayer_entry_id")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_clashentryplayer_alive_only",
        "clashentryplayer",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_clashentryplayer_entry_id"), "clashentryplayer", ["entry_id"], unique=False)
    op.create_index(op.f("ix_clashentryplayer_id"), "clashentryplayer", ["id"], unique=True)
    op.create_index(op.f("ix_clashentryplayer_user_id"), "clashentryplayer", ["user_id"], unique=False)
    op.create_index("uq_clashentryplayer_natural_key", "clashentryplayer", ["entry_id", "user_id"], unique=True)


def downgrade() -> None:
    """Undo this revision."""
    op.drop_table("clashentryplayer")
    op.drop_table("clashentry")
    op.drop_table("clashregistration")
    sa.Enum(name="confirmation").drop(op.get_bind(), checkfirst=True)

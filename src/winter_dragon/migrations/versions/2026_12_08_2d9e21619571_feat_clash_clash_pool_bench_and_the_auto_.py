"""feat(clash): clash pool, bench and the automatic draw (#569).

Revision ID: 2d9e21619571
Revises: 7065c6b82ed7
Create Date: 2026-12-08 12:00:00.000000
"""

import sqlalchemy as sa
from alembic import op


revision: str = "2d9e21619571"
down_revision: str | None = "7065c6b82ed7"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "clashdraw",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("registration_id", sa.Integer(), nullable=False),
        sa.Column("day_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["day_id"], ["clashday.id"], name=op.f("fk_clashdraw_day_id")),
        sa.ForeignKeyConstraint(["registration_id"], ["clashregistration.id"], name=op.f("fk_clashdraw_registration_id")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_clashdraw_alive_only",
        "clashdraw",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_clashdraw_day_id"), "clashdraw", ["day_id"], unique=False)
    op.create_index(op.f("ix_clashdraw_id"), "clashdraw", ["id"], unique=True)
    op.create_index(op.f("ix_clashdraw_registration_id"), "clashdraw", ["registration_id"], unique=False)
    op.create_index("uq_clashdraw_natural_key", "clashdraw", ["registration_id", "day_id"], unique=True)
    op.create_table(
        "clashpoolmember",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("registration_id", sa.Integer(), nullable=False),
        sa.Column("day_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["account_id"], ["linkedaccount.id"], name=op.f("fk_clashpoolmember_account_id")),
        sa.ForeignKeyConstraint(["day_id"], ["clashday.id"], name=op.f("fk_clashpoolmember_day_id")),
        sa.ForeignKeyConstraint(["registration_id"], ["clashregistration.id"], name=op.f("fk_clashpoolmember_registration_id")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_clashpoolmember_alive_only",
        "clashpoolmember",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_clashpoolmember_day_id"), "clashpoolmember", ["day_id"], unique=False)
    op.create_index(op.f("ix_clashpoolmember_id"), "clashpoolmember", ["id"], unique=True)
    op.create_index(op.f("ix_clashpoolmember_registration_id"), "clashpoolmember", ["registration_id"], unique=False)
    op.create_index(op.f("ix_clashpoolmember_user_id"), "clashpoolmember", ["user_id"], unique=False)
    op.create_index("uq_clashpoolmember_natural_key", "clashpoolmember", ["registration_id", "day_id", "user_id"], unique=True)
    op.add_column("guildclashsettings", sa.Column("keep_teams", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column("guildclashsettings", sa.Column("bench_first", sa.Boolean(), server_default=sa.true(), nullable=False))


def downgrade() -> None:
    """Undo this revision."""
    op.drop_column("guildclashsettings", "bench_first")
    op.drop_column("guildclashsettings", "keep_teams")
    op.drop_table("clashpoolmember")
    op.drop_table("clashdraw")

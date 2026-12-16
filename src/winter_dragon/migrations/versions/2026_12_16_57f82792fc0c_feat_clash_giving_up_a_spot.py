"""feat(clash): giving up a spot.

Revision ID: 57f82792fc0c
Revises: 929779b3f33a
Create Date: 2026-12-16 00:07:40.439774
"""

import sqlalchemy as sa
from alembic import op


revision: str = "57f82792fc0c"
down_revision: str | None = "929779b3f33a"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Add captains who gave up their spot, and whether a captain was asked to."""
    op.create_table(
        "clashgaveup",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("registration_id", sa.Integer(), nullable=False),
        sa.Column("day_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["day_id"], ["clashday.id"], name=op.f("fk_clashgaveup_day_id")),
        sa.ForeignKeyConstraint(["registration_id"], ["clashregistration.id"], name=op.f("fk_clashgaveup_registration_id")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_clashgaveup_alive_only",
        "clashgaveup",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_clashgaveup_day_id"), "clashgaveup", ["day_id"], unique=False)
    op.create_index(op.f("ix_clashgaveup_id"), "clashgaveup", ["id"], unique=True)
    op.create_index(op.f("ix_clashgaveup_registration_id"), "clashgaveup", ["registration_id"], unique=False)
    op.create_index(op.f("ix_clashgaveup_user_id"), "clashgaveup", ["user_id"], unique=False)
    op.create_index("uq_clashgaveup_natural_key", "clashgaveup", ["registration_id", "day_id", "user_id"], unique=True)
    op.add_column("clashentry", sa.Column("captain_asked", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("clashentry", "captain_asked", server_default=None)


def downgrade() -> None:
    """Drop both."""
    op.drop_column("clashentry", "captain_asked")
    op.drop_index("uq_clashgaveup_natural_key", table_name="clashgaveup")
    op.drop_index(op.f("ix_clashgaveup_user_id"), table_name="clashgaveup")
    op.drop_index(op.f("ix_clashgaveup_registration_id"), table_name="clashgaveup")
    op.drop_index(op.f("ix_clashgaveup_id"), table_name="clashgaveup")
    op.drop_index(op.f("ix_clashgaveup_day_id"), table_name="clashgaveup")
    op.drop_index(
        "idx_clashgaveup_alive_only",
        table_name="clashgaveup",
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.drop_table("clashgaveup")

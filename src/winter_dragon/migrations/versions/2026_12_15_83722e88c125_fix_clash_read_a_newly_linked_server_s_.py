"""fix(clash): read a newly linked server's Clash schedule within 15 minutes.

Revision ID: 83722e88c125
Revises: e4d36c3f55ff
Create Date: 2026-12-15 00:15:34.778279
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "83722e88c125"
down_revision: str | None = "e4d36c3f55ff"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "schedulefetch",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("platform", postgresql.ENUM(name="platform", create_type=False), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_schedulefetch_alive_only",
        "schedulefetch",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_schedulefetch_id"), "schedulefetch", ["id"], unique=True)
    op.create_index("uq_schedulefetch_natural_key", "schedulefetch", ["platform"], unique=True)


def downgrade() -> None:
    """Undo this revision."""
    op.drop_index("uq_schedulefetch_natural_key", table_name="schedulefetch")
    op.drop_index(op.f("ix_schedulefetch_id"), table_name="schedulefetch")
    op.drop_index(
        "idx_schedulefetch_alive_only",
        table_name="schedulefetch",
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.drop_table("schedulefetch")

"""feat(riot): let bot owners trust typed Riot IDs for a while.

Revision ID: 2fdeee4a77a7
Revises: 22f8a95aed7b
Create Date: 2026-12-15 00:28:15.541426

Autogenerate doesn't see a new enum member, so this adds ``TRUSTED`` to ``provenby`` by hand. Postgres can't drop an
enum value, so the downgrade leaves it; no row uses it once the trusted links are gone.
"""

import sqlalchemy as sa
from alembic import op


revision: str = "2fdeee4a77a7"
down_revision: str | None = "22f8a95aed7b"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Apply this revision."""
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TYPE provenby ADD VALUE IF NOT EXISTS 'TRUSTED'")
    op.create_table(
        "riottrust",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_by", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_riottrust_alive_only",
        "riottrust",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_riottrust_id"), "riottrust", ["id"], unique=True)


def downgrade() -> None:
    """Undo this revision, except the enum value Postgres can't drop."""
    op.drop_index(op.f("ix_riottrust_id"), table_name="riottrust")
    op.drop_index(
        "idx_riottrust_alive_only",
        table_name="riottrust",
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.drop_table("riottrust")

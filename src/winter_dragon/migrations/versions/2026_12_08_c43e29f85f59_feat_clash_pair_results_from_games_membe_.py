"""feat(clash): pair results from games members played together (#573).

Revision ID: c43e29f85f59
Revises: c2843a8d99e2
Create Date: 2026-12-08 12:00:00.000000
"""

import sqlalchemy as sa
from alembic import op


revision: str = "c43e29f85f59"
down_revision: str | None = "c2843a8d99e2"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "collectionoptout",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_collectionoptout_alive_only",
        "collectionoptout",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_collectionoptout_id"), "collectionoptout", ["id"], unique=True)
    op.create_index("uq_collectionoptout_natural_key", "collectionoptout", ["user_id"], unique=True)
    op.create_table(
        "pairresult",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_a", sa.BigInteger(), nullable=False),
        sa.Column("user_b", sa.BigInteger(), nullable=False),
        sa.Column("queue", sa.Enum("CLASH", "RANKED_5S", "FLEX", "SOLO_DUO", name="pairqueue"), nullable=False),
        sa.Column("games", sa.Integer(), nullable=False),
        sa.Column("wins", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_pairresult_alive_only",
        "pairresult",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_pairresult_id"), "pairresult", ["id"], unique=True)
    op.create_index(op.f("ix_pairresult_user_a"), "pairresult", ["user_a"], unique=False)
    op.create_index(op.f("ix_pairresult_user_b"), "pairresult", ["user_b"], unique=False)


def downgrade() -> None:
    """Undo this revision."""
    op.drop_table("pairresult")
    op.drop_table("collectionoptout")
    sa.Enum(name="pairqueue").drop(op.get_bind(), checkfirst=True)

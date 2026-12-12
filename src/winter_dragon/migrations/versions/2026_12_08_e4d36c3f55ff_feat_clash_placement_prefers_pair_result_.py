"""feat(clash): placement prefers pair results and official rank (#574).

Revision ID: e4d36c3f55ff
Revises: c43e29f85f59
Create Date: 2026-12-08 12:00:00.000000
"""

import sqlalchemy as sa
from alembic import op


revision: str = "e4d36c3f55ff"
down_revision: str | None = "c43e29f85f59"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "officialrank",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("tier", sa.String(), nullable=False),
        sa.Column("division", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_officialrank_alive_only",
        "officialrank",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_officialrank_id"), "officialrank", ["id"], unique=True)
    op.create_index("uq_officialrank_natural_key", "officialrank", ["user_id"], unique=True)
    op.add_column("guildclashsettings", sa.Column("pair_results", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column("guildclashsettings", sa.Column("official_rank", sa.Boolean(), server_default=sa.true(), nullable=False))


def downgrade() -> None:
    """Undo this revision."""
    op.drop_column("guildclashsettings", "official_rank")
    op.drop_column("guildclashsettings", "pair_results")
    op.drop_table("officialrank")

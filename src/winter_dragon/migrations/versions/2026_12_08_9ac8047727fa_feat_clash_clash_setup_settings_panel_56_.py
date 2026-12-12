"""feat(clash): /clash setup settings panel (#565).

Revision ID: 9ac8047727fa
Revises: d4fbb0e37420
Create Date: 2026-12-08 12:00:00.000000
"""

import sqlalchemy as sa
from alembic import op


revision: str = "9ac8047727fa"
down_revision: str | None = "d4fbb0e37420"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "guildclashsettings",
        sa.Column("id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("schedule_enabled", sa.Boolean(), nullable=False),
        sa.Column("registration_enabled", sa.Boolean(), nullable=False),
        sa.Column("tracking_enabled", sa.Boolean(), nullable=False),
        sa.Column("channel_id", sa.BigInteger(), nullable=True),
        sa.Column("organiser_role_id", sa.BigInteger(), nullable=True),
        sa.Column("ping_role_id", sa.BigInteger(), nullable=True),
        sa.Column("placement", sa.Enum("AUTOMATIC", "APPROVAL", "CAPTAINS_PICK", name="placementstrategy"), nullable=False),
        sa.Column("deadline_hours_before", sa.Integer(), nullable=True),
        sa.Column("timestamps", sa.Boolean(), nullable=False),
        sa.Column("banner_url", sa.String(), nullable=True),
        sa.Column("naming_pattern", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_guildclashsettings_alive_only",
        "guildclashsettings",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )


def downgrade() -> None:
    """Undo this revision."""
    op.drop_table("guildclashsettings")
    sa.Enum(name="placementstrategy").drop(op.get_bind(), checkfirst=True)

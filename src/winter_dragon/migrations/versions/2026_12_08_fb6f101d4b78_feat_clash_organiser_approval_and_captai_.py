"""feat(clash): organiser approval and captains pick placement (#570).

Revision ID: fb6f101d4b78
Revises: 2d9e21619571
Create Date: 2026-12-08 12:00:00.000000
"""

import sqlalchemy as sa
from alembic import op


revision: str = "fb6f101d4b78"
down_revision: str | None = "2d9e21619571"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Apply this revision."""
    op.add_column("clashdraw", sa.Column("approved", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.execute("ALTER TYPE confirmation ADD VALUE IF NOT EXISTS 'PROPOSED' BEFORE 'CONFIRMED'")


def downgrade() -> None:
    """Undo this revision."""
    # Postgres can't drop an enum value, so rebuild the type without PROPOSED.
    op.execute("UPDATE clashentryplayer SET confirmation = 'PENDING' WHERE confirmation = 'PROPOSED'")
    op.execute("ALTER TYPE confirmation RENAME TO confirmation_old")
    op.execute("CREATE TYPE confirmation AS ENUM ('PENDING', 'CONFIRMED', 'DECLINED')")
    op.execute(
        "ALTER TABLE clashentryplayer ALTER COLUMN confirmation TYPE confirmation USING confirmation::text::confirmation",
    )
    op.execute("DROP TYPE confirmation_old")
    op.drop_column("clashdraw", "approved")

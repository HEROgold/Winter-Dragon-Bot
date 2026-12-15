"""feat(riot): check icon challenges in the bot.

Revision ID: 22f8a95aed7b
Revises: ee4ccf0cc379
Create Date: 2026-12-15 00:25:27.167295

``started_at`` defaults to now in the database: open challenges start their check schedule at the upgrade, and
the previous image, which doesn't set it, can still make challenges while the deploy rolls out.
"""

import sqlalchemy as sa
from alembic import op


revision: str = "22f8a95aed7b"
down_revision: str | None = "ee4ccf0cc379"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Apply this revision."""
    op.add_column(
        "iconchallenge",
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    """Undo this revision."""
    op.drop_column("iconchallenge", "started_at")

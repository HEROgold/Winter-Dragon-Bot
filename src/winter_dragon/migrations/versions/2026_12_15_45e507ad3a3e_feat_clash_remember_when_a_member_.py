"""feat(clash): remember when a member confirmed.

Revision ID: 45e507ad3a3e
Revises: 661f60fdbfda
Create Date: 2026-12-15 23:45:38.811495
"""

import sqlalchemy as sa
from alembic import op


revision: str = "45e507ad3a3e"
down_revision: str | None = "661f60fdbfda"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Add the time of confirming; a member who confirmed before gets the time their row last changed."""
    op.add_column("clashentryplayer", sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE clashentryplayer SET answered_at = updated_at WHERE confirmation = 'CONFIRMED'")


def downgrade() -> None:
    """Drop the time of confirming."""
    op.drop_column("clashentryplayer", "answered_at")

"""feat(clash): one setting for what the bot posts.

Revision ID: 661f60fdbfda
Revises: 1f027d8f3c00
Create Date: 2026-12-15 23:24:34.345649
"""

import sqlalchemy as sa
from alembic import op


revision: str = "661f60fdbfda"
down_revision: str | None = "1f027d8f3c00"
branch_labels: str | None = None
depends_on: str | None = None


POSTING = sa.Enum("OFF", "SCHEDULE", "REGISTRATION", name="posting")


def upgrade() -> None:
    """Merge the schedule and registration switches into one setting, and keep which boards take answers."""
    POSTING.create(op.get_bind(), checkfirst=True)
    op.add_column("guildclashsettings", sa.Column("posting", POSTING, nullable=False, server_default="OFF"))
    op.execute("UPDATE guildclashsettings SET posting = 'SCHEDULE' WHERE schedule_enabled")
    op.execute("UPDATE guildclashsettings SET posting = 'REGISTRATION' WHERE registration_enabled")
    op.alter_column("guildclashsettings", "posting", server_default=None)

    op.add_column("clashregistration", sa.Column("takes_answers", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute(
        "UPDATE clashregistration SET takes_answers = true "
        "WHERE guild_id IN (SELECT id FROM guildclashsettings WHERE registration_enabled)",
    )
    op.alter_column("clashregistration", "takes_answers", server_default=None)

    op.drop_column("guildclashsettings", "registration_enabled")
    op.drop_column("guildclashsettings", "schedule_enabled")


def downgrade() -> None:
    """Split the setting back into the two switches."""
    for column in ("schedule_enabled", "registration_enabled"):
        op.add_column("guildclashsettings", sa.Column(column, sa.Boolean(), nullable=False, server_default=sa.false()))
        op.alter_column("guildclashsettings", column, server_default=None)
    op.execute("UPDATE guildclashsettings SET schedule_enabled = true WHERE posting IN ('SCHEDULE', 'REGISTRATION')")
    op.execute("UPDATE guildclashsettings SET registration_enabled = true WHERE posting = 'REGISTRATION'")
    op.drop_column("guildclashsettings", "posting")
    POSTING.drop(op.get_bind(), checkfirst=True)
    op.drop_column("clashregistration", "takes_answers")

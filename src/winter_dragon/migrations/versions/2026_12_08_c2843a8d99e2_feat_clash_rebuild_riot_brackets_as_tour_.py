"""feat(clash): rebuild Riot brackets as tournaments and show results (#572).

Revision ID: c2843a8d99e2
Revises: 01c572f18ce8
Create Date: 2026-12-08 12:00:00.000000
"""

import sqlalchemy as sa
from alembic import op


revision: str = "c2843a8d99e2"
down_revision: str | None = "01c572f18ce8"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "clashbracket",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tournament_id", sa.Integer(), nullable=False),
        sa.Column("day_id", sa.Integer(), nullable=False),
        sa.Column("registration_id", sa.Integer(), nullable=False),
        sa.Column("consolation", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["day_id"], ["clashday.id"], name=op.f("fk_clashbracket_day_id")),
        sa.ForeignKeyConstraint(["registration_id"], ["clashregistration.id"], name=op.f("fk_clashbracket_registration_id")),
        sa.ForeignKeyConstraint(["tournament_id"], ["tournament.id"], name=op.f("fk_clashbracket_tournament_id")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_clashbracket_alive_only",
        "clashbracket",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_clashbracket_day_id"), "clashbracket", ["day_id"], unique=False)
    op.create_index(op.f("ix_clashbracket_id"), "clashbracket", ["id"], unique=True)
    op.create_index(op.f("ix_clashbracket_registration_id"), "clashbracket", ["registration_id"], unique=False)
    op.create_index(op.f("ix_clashbracket_tournament_id"), "clashbracket", ["tournament_id"], unique=False)
    op.create_index("uq_clashbracket_natural_key", "clashbracket", ["tournament_id"], unique=True)
    op.create_table(
        "clashteam",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("bracket_id", sa.Integer(), nullable=False),
        sa.Column("team_id", sa.Integer(), nullable=False),
        sa.Column("riot_team_id", sa.String(), nullable=False),
        sa.Column("tier", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["bracket_id"], ["clashbracket.id"], name=op.f("fk_clashteam_bracket_id")),
        sa.ForeignKeyConstraint(["team_id"], ["team.id"], name=op.f("fk_clashteam_team_id")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_clashteam_alive_only",
        "clashteam",
        ["id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(op.f("ix_clashteam_bracket_id"), "clashteam", ["bracket_id"], unique=False)
    op.create_index(op.f("ix_clashteam_id"), "clashteam", ["id"], unique=True)
    op.create_index(op.f("ix_clashteam_riot_team_id"), "clashteam", ["riot_team_id"], unique=False)
    op.create_index(op.f("ix_clashteam_team_id"), "clashteam", ["team_id"], unique=False)
    op.create_index("uq_clashteam_natural_key", "clashteam", ["bracket_id", "team_id"], unique=True)


def downgrade() -> None:
    """Undo this revision."""
    op.drop_table("clashteam")
    op.drop_table("clashbracket")

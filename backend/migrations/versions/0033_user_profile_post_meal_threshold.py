"""Sprint 14 FIX-2: user_profiles.post_meal_threshold

Per-user "high" threshold (mmol/L) for the Sprint 11 post-meal CGM
monitor. Default 10.0 matches the previously hardcoded value — users
who want a more conservative alert (e.g. 7.5) can dial it down via
Settings → "Kontrola po jídle". Hypo (<3.9) and low (<4.5) thresholds
remain fixed as clinical boundaries.

Revision ID: 0033
Revises: 0032
Create Date: 2026-04-17
"""
from alembic import op
import sqlalchemy as sa

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_profiles",
        sa.Column(
            "post_meal_threshold",
            sa.Float(),
            nullable=True,
            server_default=sa.text("10.0"),
        ),
    )


def downgrade() -> None:
    op.drop_column("user_profiles", "post_meal_threshold")

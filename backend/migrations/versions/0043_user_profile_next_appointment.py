"""user_profiles.next_appointment_at — termín příští kontroly u lékaře.

Per-user datum a čas příští návštěvy u diabetologa. Slouží k odpočtu na
dashboardu (mobil) a k naplánování připomínek (14 dní / 2 dny předem).

Sloupec je `TIMESTAMP WITH TIME ZONE` (chceme uložit i čas návštěvy, ne jen
datum) a je nullable — vyplnění je dobrovolné, mirror ostatních profilových
polí. Žádná data se nemigrují, jen se přidává sloupec.

Revision ID: 0043
Revises: 0042
Create Date: 2026-07-10
"""
from alembic import op
import sqlalchemy as sa

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_profiles",
        sa.Column("next_appointment_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("user_profiles", "next_appointment_at")

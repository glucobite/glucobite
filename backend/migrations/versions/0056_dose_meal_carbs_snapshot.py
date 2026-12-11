"""insulin_doses: meal_carbs_snapshot + meal_carbs_snapshot_at (Model B point-in-time carbs)

Additivní (jen 2 nullable sloupce na insulin_doses). Snapshot sacharidů jídla
uložený NA dávce v čase navázání → pozdější editace meal_events (onupdate bump
na updated_at) už nezmění, co Model B kontrakt vidí jako "carbs známé v čase
dávky". Forward-only: historické řádky zůstávají NULL (nezachraňujeme je).

Plní services/dose_enrichment.set_dose_meal_link ze VŠECH linkovacích cest.

Revision ID: 0056
Revises: 0055
Create Date: 2026-07-18
"""
from alembic import op
import sqlalchemy as sa

revision = "0056"
down_revision = "0055"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "insulin_doses",
        sa.Column("meal_carbs_snapshot", sa.Float(), nullable=True),
    )
    op.add_column(
        "insulin_doses",
        sa.Column(
            "meal_carbs_snapshot_at", sa.DateTime(timezone=True), nullable=True
        ),
    )


def downgrade() -> None:
    op.drop_column("insulin_doses", "meal_carbs_snapshot_at")
    op.drop_column("insulin_doses", "meal_carbs_snapshot")

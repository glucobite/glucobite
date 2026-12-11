"""0061 rescue_events sync polia (updated_at + is_deleted) + change-feed indexy

M3-003 Vlna C:
- `rescue_events` neměly `updated_at` ani `is_deleted` → nemohly jet přes v2
  change-feed a `DELETE /rescue/{id}` byl HARD delete (smazání na zařízení A se
  na zařízení B nikdy nepropsalo). Přidáváme obojí + backfill
  `updated_at = created_at`, ať existující řádky mají smysluplný change-time
  (kdyby zůstalo `now()`, první pull po migraci by je vyzvedl všechny — což je
  bezpečné, ale zbytečně drahé a rozbilo by to řazení dle historie).

M3-003 Vlna B (jen indexy, sloupce už existují):
- `blood_pressure_readings`, `hba1c_readings`, `weight_readings` vstupují do v2
  change-feedu s keyset paginací dle `(updated_at, id)` → composite index
  `(user_id, updated_at, id)`, ať dotaz nekončí seq scanem + sortem.

Aditivní migrace: žádná změna existujících sloupců, žádný drop.

Revision ID: 0061
Revises: 0060
"""
from alembic import op
import sqlalchemy as sa

revision = "0061"
down_revision = "0060"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── rescue_events: sync polia ────────────────────────────────────────────
    op.add_column(
        "rescue_events",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.add_column(
        "rescue_events",
        sa.Column(
            "is_deleted",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    # Backfill: change-time existujících řádků = čas jejich vzniku.
    op.execute(
        "UPDATE rescue_events SET updated_at = created_at "
        "WHERE created_at IS NOT NULL"
    )

    # ── change-feed indexy (keyset dle (updated_at, id) v rámci uživatele) ───
    op.create_index(
        "ix_rescue_events_user_updated",
        "rescue_events",
        ["user_id", "updated_at", "id"],
    )
    op.create_index(
        "ix_bp_readings_user_updated",
        "blood_pressure_readings",
        ["user_id", "updated_at", "id"],
    )
    op.create_index(
        "ix_hba1c_user_updated",
        "hba1c_readings",
        ["user_id", "updated_at", "id"],
    )
    op.create_index(
        "ix_weight_user_updated",
        "weight_readings",
        ["user_id", "updated_at", "id"],
    )


def downgrade() -> None:
    op.drop_index("ix_weight_user_updated", table_name="weight_readings")
    op.drop_index("ix_hba1c_user_updated", table_name="hba1c_readings")
    op.drop_index("ix_bp_readings_user_updated", table_name="blood_pressure_readings")
    op.drop_index("ix_rescue_events_user_updated", table_name="rescue_events")
    op.drop_column("rescue_events", "is_deleted")
    op.drop_column("rescue_events", "updated_at")

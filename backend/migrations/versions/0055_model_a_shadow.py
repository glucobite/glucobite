"""Model A SHADOW predictions — izolovaný sběr predikce↔realita (jen user_id=1)

Nová (a jediná nová) tabulka pro SHADOW deployment „Modelu A". Model počítá
CGM(t+30), uživateli NIC neukazuje, jen se loguje „predikoval jsem X → realita
byla Y". Nulová změna existujících tabulek / klinických funkcí — čistě aditivní.

Řádky vkládá tasks/model_shadow_sync (přes services/model_shadow_service) jen pro
user_id=1 a jen když je MODEL_SHADOW_ENABLED=true (jinak subsystém spí).

Revision ID: 0055
Revises: 0054
Create Date: 2026-07-17
"""
from alembic import op
import sqlalchemy as sa

revision = "0055"
down_revision = "0054"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "model_a_shadow_predictions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("model_id", sa.String(length=100), nullable=True),
        sa.Column("contract_version", sa.String(length=50), nullable=True),
        sa.Column("sensor_source", sa.String(length=50), nullable=True),
        sa.Column("decision_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("target_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("predicted_value", sa.Float(), nullable=True),
        sa.Column("interval_low", sa.Float(), nullable=True),
        sa.Column("interval_high", sa.Float(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.String(length=255), server_default="", nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column("actual_cgm", sa.Float(), nullable=True),
        sa.Column("actual_filled_at", sa.DateTime(timezone=True), nullable=True),
        # Idempotence INSERTu (ON CONFLICT DO NOTHING). Backing unique index
        # obsluhuje i view dotaz routeru (equality user_id + order decision_at) →
        # samostatný ne-unikátní (user_id, decision_at) index by byl redundantní.
        sa.UniqueConstraint(
            "user_id", "decision_at", name="uq_model_a_shadow_user_decision"
        ),
    )
    # Actual-fill job čte jen nedoplněné řádky → parciální index šetří i zápis.
    op.create_index(
        "ix_model_a_shadow_fill",
        "model_a_shadow_predictions",
        ["user_id", "target_at"],
        postgresql_where=sa.text("actual_filled_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_model_a_shadow_fill", table_name="model_a_shadow_predictions")
    op.drop_table("model_a_shadow_predictions")

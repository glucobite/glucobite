"""M261: meal_protocols + bolus_suggestions — Insulin Assistant infrastructure

Revision ID: 0020
Revises: 0019
Create Date: 2026-04-12

Две новые таблицы для V2.0 Insulin Assistant (Bolus Calculator):
- meal_protocols: kompletní "příběh" jednoho jídelního eventu s kontextem a výsledkem
- bolus_suggestions: loguje každé doporučení kalkulátoru

Ref: docs/phase4/PERSONA-INSULIN-ASSISTANT.md
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "meal_protocols",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("meal_id", sa.Integer(), nullable=True),
        sa.Column("meal_event_id", sa.Integer(), nullable=True),
        # Kontext před jídlem
        sa.Column("cgm_before", sa.Float(), nullable=True),
        sa.Column("cgm_trend", sa.String(20), nullable=True),
        sa.Column("cgm_trend_rate", sa.Float(), nullable=True),
        sa.Column("iob_before", sa.Float(), nullable=True),
        sa.Column("time_of_day", sa.String(20), nullable=True),
        sa.Column("stress_level", sa.Integer(), nullable=True),
        sa.Column("heart_rate", sa.Integer(), nullable=True),
        sa.Column("body_battery", sa.Integer(), nullable=True),
        sa.Column("steps_today", sa.Integer(), nullable=True),
        sa.Column("hours_since_last_meal", sa.Float(), nullable=True),
        sa.Column("day_type", sa.String(20), nullable=True),
        # Actions (JSON array)
        sa.Column("actions", postgresql.JSONB(), nullable=False, server_default="[]"),
        # Outcome
        sa.Column("peak_cgm", sa.Float(), nullable=True),
        sa.Column("peak_time_min", sa.Integer(), nullable=True),
        sa.Column("nadir_cgm", sa.Float(), nullable=True),
        sa.Column("time_in_range_pct", sa.Float(), nullable=True),
        sa.Column("auc", sa.Float(), nullable=True),
        sa.Column("tar_episode", sa.Boolean(), server_default="false", nullable=True),
        sa.Column("tbr_episode", sa.Boolean(), server_default="false", nullable=True),
        sa.Column("rescue_needed", sa.Boolean(), server_default="false", nullable=True),
        sa.Column("second_rise_detected", sa.Boolean(), server_default="false", nullable=True),
        sa.Column("second_rise_time_min", sa.Integer(), nullable=True),
        sa.Column("success", sa.Boolean(), nullable=True),
        sa.Column("success_score", sa.Float(), nullable=True),
        # Flags
        sa.Column("shared_bolus", sa.Boolean(), server_default="false", nullable=True),
        sa.Column("outcome_evaluated", sa.Boolean(), server_default="false", nullable=True),
        # Timestamps
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        # Constraints
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["meal_id"], ["meals.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["meal_event_id"], ["meal_events.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_meal_protocols_user_meal", "meal_protocols", ["user_id", "meal_id"])
    op.create_index("ix_meal_protocols_user_created", "meal_protocols", ["user_id", "created_at"])
    op.create_index("uq_meal_protocols_meal_event", "meal_protocols", ["meal_event_id"], unique=True)

    op.create_table(
        "bolus_suggestions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("meal_protocol_id", sa.Integer(), nullable=True),
        sa.Column("meal_id", sa.Integer(), nullable=True),
        # Input
        sa.Column("current_cgm", sa.Float(), nullable=True),
        sa.Column("current_iob", sa.Float(), nullable=True),
        sa.Column("current_trend", sa.String(20), nullable=True),
        # Calculation
        sa.Column("midi_avg", sa.Float(), nullable=True),
        sa.Column("midi_count", sa.Integer(), nullable=True),
        sa.Column("correction_dose", sa.Float(), nullable=True),
        sa.Column("iob_adjustment", sa.Float(), nullable=True),
        sa.Column("trend_adjustment", sa.Float(), nullable=True),
        # Output
        sa.Column("suggested_dose", sa.Float(), nullable=False),
        sa.Column("actual_dose", sa.Float(), nullable=True),
        sa.Column("override_amount", sa.Float(), nullable=True),
        # Pizza
        sa.Column("delayed_absorption", sa.Boolean(), server_default="false", nullable=True),
        sa.Column("suggested_second_dose", sa.Float(), nullable=True),
        sa.Column("suggested_second_delay_min", sa.Integer(), nullable=True),
        sa.Column("actual_second_dose", sa.Float(), nullable=True),
        # Metadata
        sa.Column("confidence", sa.String(20), nullable=True),
        sa.Column("guardrails_triggered", postgresql.JSONB(), server_default="[]", nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        # Constraints
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["meal_protocol_id"], ["meal_protocols.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["meal_id"], ["meals.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_bolus_suggestions_user", "bolus_suggestions", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_bolus_suggestions_user", table_name="bolus_suggestions")
    op.drop_table("bolus_suggestions")
    op.drop_index("uq_meal_protocols_meal_event", table_name="meal_protocols")
    op.drop_index("ix_meal_protocols_user_created", table_name="meal_protocols")
    op.drop_index("ix_meal_protocols_user_meal", table_name="meal_protocols")
    op.drop_table("meal_protocols")

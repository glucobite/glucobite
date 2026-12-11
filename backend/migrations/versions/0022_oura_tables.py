"""M284: Oura Ring — oura_tokens, oura_daily_sleep, oura_daily_readiness, oura_heartrate

Revision ID: 0022
Revises: 0021
Create Date: 2026-04-13

Ref: docs/phase4/OURA-RING-INTEGRATION.md, D-OURA-001
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. oura_tokens
    op.create_table(
        "oura_tokens",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("access_token", sa.Text(), nullable=False),
        sa.Column("refresh_token", sa.Text(), nullable=False),
        sa.Column("token_type", sa.String(50), server_default="bearer"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scopes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", name="uq_oura_tokens_user"),
    )

    # 2. oura_daily_sleep
    op.create_table(
        "oura_daily_sleep",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("oura_id", sa.String(100), nullable=True),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("total_sleep_seconds", sa.Integer(), nullable=True),
        sa.Column("deep_sleep_seconds", sa.Integer(), nullable=True),
        sa.Column("rem_sleep_seconds", sa.Integer(), nullable=True),
        sa.Column("light_sleep_seconds", sa.Integer(), nullable=True),
        sa.Column("awake_seconds", sa.Integer(), nullable=True),
        sa.Column("bedtime_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("bedtime_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("average_heart_rate", sa.Float(), nullable=True),
        sa.Column("lowest_heart_rate", sa.Integer(), nullable=True),
        sa.Column("average_hrv", sa.Float(), nullable=True),
        sa.Column("temperature_deviation", sa.Float(), nullable=True),
        sa.Column("temperature_trend_deviation", sa.Float(), nullable=True),
        sa.Column("spo2_average", sa.Float(), nullable=True),
        sa.Column("raw_json", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "date", name="uq_oura_sleep_user_date"),
    )
    op.create_index("ix_oura_sleep_user_date", "oura_daily_sleep", ["user_id", "date"])

    # 3. oura_daily_readiness
    op.create_table(
        "oura_daily_readiness",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("oura_id", sa.String(100), nullable=True),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("temperature_deviation", sa.Float(), nullable=True),
        sa.Column("temperature_trend_deviation", sa.Float(), nullable=True),
        sa.Column("activity_balance", sa.Float(), nullable=True),
        sa.Column("body_temperature", sa.Float(), nullable=True),
        sa.Column("hrv_balance", sa.Float(), nullable=True),
        sa.Column("previous_day_activity", sa.Float(), nullable=True),
        sa.Column("previous_night", sa.Float(), nullable=True),
        sa.Column("recovery_index", sa.Float(), nullable=True),
        sa.Column("resting_heart_rate", sa.Float(), nullable=True),
        sa.Column("sleep_balance", sa.Float(), nullable=True),
        sa.Column("raw_json", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "date", name="uq_oura_readiness_user_date"),
    )
    op.create_index("ix_oura_readiness_user_date", "oura_daily_readiness", ["user_id", "date"])

    # 4. oura_heartrate
    op.create_table(
        "oura_heartrate",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("bpm", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(50), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "timestamp", name="uq_oura_hr_user_ts"),
    )
    op.create_index("ix_oura_hr_user_ts", "oura_heartrate", ["user_id", "timestamp"])


def downgrade() -> None:
    op.drop_index("ix_oura_hr_user_ts", table_name="oura_heartrate")
    op.drop_table("oura_heartrate")
    op.drop_index("ix_oura_readiness_user_date", table_name="oura_daily_readiness")
    op.drop_table("oura_daily_readiness")
    op.drop_index("ix_oura_sleep_user_date", table_name="oura_daily_sleep")
    op.drop_table("oura_daily_sleep")
    op.drop_table("oura_tokens")

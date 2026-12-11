"""Historical HbA1c + weight time-series tables

Mirrors 0025_blood_pressure.py. Creates hba1c_readings + weight_readings
(soft-deletable, idempotent per user), their (user_id, measured_at) indexes,
then seeds one initial reading per user from the user_profiles "latest cache"
(lab_hba1c / weight_kg). The seed is re-runnable (ON CONFLICT DO NOTHING).

Revision ID: 0036
Revises: 0035
Create Date: 2026-07-03
"""
from alembic import op
import sqlalchemy as sa

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hba1c_readings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("idempotency_key", sa.String(36), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.CheckConstraint("value >= 3.0 AND value <= 20.0", name="ck_hba1c_value_range"),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_hba1c_user_ikey"),
    )
    op.create_index("ix_hba1c_user_measured", "hba1c_readings", ["user_id", "measured_at"])

    op.create_table(
        "weight_readings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("idempotency_key", sa.String(36), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.CheckConstraint("value >= 20 AND value <= 300", name="ck_weight_value_range"),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_weight_user_ikey"),
    )
    op.create_index("ix_weight_user_measured", "weight_readings", ["user_id", "measured_at"])

    # --- idempotent data-seed from the user_profiles "latest cache" -----------
    # HbA1c: measured_at = lab_hba1c_date (as timestamptz) or created_at fallback.
    op.execute(
        """
        INSERT INTO hba1c_readings (user_id, measured_at, value, idempotency_key)
        SELECT
            user_id,
            COALESCE(lab_hba1c_date::timestamptz, created_at),
            lab_hba1c,
            'seed-hba1c-' || user_id
        FROM user_profiles
        WHERE lab_hba1c IS NOT NULL
        ON CONFLICT (user_id, idempotency_key) DO NOTHING
        """
    )
    # Weight: measured_at = updated_at (no dedicated weight date column).
    op.execute(
        """
        INSERT INTO weight_readings (user_id, measured_at, value, idempotency_key)
        SELECT
            user_id,
            updated_at,
            weight_kg,
            'seed-weight-' || user_id
        FROM user_profiles
        WHERE weight_kg IS NOT NULL
        ON CONFLICT (user_id, idempotency_key) DO NOTHING
        """
    )


def downgrade() -> None:
    op.drop_index("ix_weight_user_measured", table_name="weight_readings")
    op.drop_table("weight_readings")
    op.drop_index("ix_hba1c_user_measured", table_name="hba1c_readings")
    op.drop_table("hba1c_readings")

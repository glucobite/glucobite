"""Add glucose_readings and insulin_doses tables

Revision ID: 0002
Revises: 0001
Create Date: 2026-03-24

Creates tables: glucose_readings, insulin_doses.
All new columns are nullable or have defaults — safe for existing production DB.
Reversible: downgrade drops both tables (no data in production yet).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # --------------------------------------------------------- glucose_readings
    op.create_table(
        "glucose_readings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),  # mmol/L always
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(50), nullable=False),  # libre3|libre2|manual|dexcom_g7|mock
        sa.Column("sensor_serial", sa.String(100), nullable=True),
        sa.Column("raw_value", sa.Integer(), nullable=True),
        sa.Column("is_calibration", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("idempotency_key", sa.String(36), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("value >= 0.5 AND value <= 40.0", name="ck_glucose_value_range"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_glucose_readings_idempotency"),
    )
    op.create_index("ix_glucose_readings_user_id", "glucose_readings", ["user_id"])
    op.create_index("ix_glucose_readings_timestamp", "glucose_readings", ["timestamp"])
    op.create_index(
        "ix_glucose_readings_user_timestamp",
        "glucose_readings",
        ["user_id", "timestamp"],
    )

    # ---------------------------------------------------------- insulin_doses
    op.create_table(
        "insulin_doses",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Float(), nullable=False),  # units (IU)
        sa.Column("insulin_type", sa.String(50), nullable=False),  # rapid|long|mixed
        sa.Column("insulin_name", sa.String(100), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(50), nullable=False),  # novopen6|manual|mock
        sa.Column("pen_serial", sa.String(100), nullable=True),
        sa.Column("idempotency_key", sa.String(36), nullable=False),
        sa.Column("note", sa.String(1000), nullable=True),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("amount >= 0.1 AND amount <= 300", name="ck_insulin_amount_range"),
        sa.CheckConstraint("char_length(note) <= 1000", name="ck_insulin_note_max"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_insulin_doses_idempotency"),
    )
    op.create_index("ix_insulin_doses_user_id", "insulin_doses", ["user_id"])
    op.create_index("ix_insulin_doses_timestamp", "insulin_doses", ["timestamp"])
    op.create_index(
        "ix_insulin_doses_user_timestamp",
        "insulin_doses",
        ["user_id", "timestamp"],
    )


def downgrade() -> None:
    op.drop_table("insulin_doses")
    op.drop_table("glucose_readings")

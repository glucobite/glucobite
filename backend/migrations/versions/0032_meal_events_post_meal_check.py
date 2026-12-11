"""Sprint 11: post-meal check columns on meal_events

Adds three nullable columns the PostMealMonitor task writes into once
a meal_event passes the 1.5–2.5h review window:

  post_meal_notified  — set to true once the task has evaluated this
                        event so we never evaluate twice
  post_meal_alert_level — 'high' | 'hypo' | 'low' | NULL (in-range)
  post_meal_cgm_at_check — the CGM value that decision was based on

An index on (user_id, post_meal_notified) keeps the per-user query
"events still needing a review" cheap when the table grows.

Revision ID: 0032
Revises: 0031
Create Date: 2026-04-17
"""
from alembic import op
import sqlalchemy as sa

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "meal_events",
        sa.Column(
            "post_meal_notified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "meal_events",
        sa.Column("post_meal_alert_level", sa.String(16), nullable=True),
    )
    op.add_column(
        "meal_events",
        sa.Column("post_meal_cgm_at_check", sa.Float(), nullable=True),
    )
    # Partial-ish index — the task pages through unnotified events per user.
    op.create_index(
        "ix_meal_events_post_meal_pending",
        "meal_events",
        ["user_id", "post_meal_notified"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_meal_events_post_meal_pending", table_name="meal_events"
    )
    op.drop_column("meal_events", "post_meal_cgm_at_check")
    op.drop_column("meal_events", "post_meal_alert_level")
    op.drop_column("meal_events", "post_meal_notified")

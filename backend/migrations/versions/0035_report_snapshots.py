"""M320 (Uloha 5.2): report_snapshots table

Revision ID: 0035
Revises: 0034
Create Date: 2026-07-02
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "report_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("generated_at", sa.Date(), nullable=False),
        sa.Column("period_days", sa.Integer(), nullable=False),
        sa.Column("metrics", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.UniqueConstraint(
            "user_id", "generated_at", "period_days",
            name="uq_report_snapshots_user_date_period",
        ),
    )
    op.create_index(
        "ix_report_snapshots_user_generated", "report_snapshots",
        ["user_id", "generated_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_report_snapshots_user_generated", table_name="report_snapshots")
    op.drop_table("report_snapshots")

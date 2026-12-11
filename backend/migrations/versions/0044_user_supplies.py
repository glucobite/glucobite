"""user_supplies — hlídání zásob (insulin + senzory).

Per-user zásoba spotřebního materiálu (počet per / počet senzorů) + kind-specific
parametry (IU na pero, dny na senzor) a práh „dochází". Server z ní počítá dny do
dojití (pro insulin z avg TDD) a příznak is_low; mobil zrcadlí stav a fíruje
low-stock notifikace. Multi-user: user_id FK CASCADE + index.

Revision ID: 0044
Revises: 0043
Create Date: 2026-07-10
"""
from alembic import op
import sqlalchemy as sa

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_supplies",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("label", sa.String(length=100), nullable=True),
        sa.Column(
            "quantity", sa.Float(), nullable=False, server_default="0",
        ),
        sa.Column("units_per_item", sa.Float(), nullable=True),
        sa.Column("days_per_item", sa.Integer(), nullable=True),
        sa.Column(
            "low_threshold", sa.Float(), nullable=False, server_default="2",
        ),
        sa.Column(
            "auto_track", sa.Boolean(), nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
    )
    op.create_index(
        "ix_user_supplies_user_id", "user_supplies", ["user_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_user_supplies_user_id", table_name="user_supplies")
    op.drop_table("user_supplies")

"""Add is_prime flag to insulin_doses (pen priming / "průtok pera")

Priming doses (e.g. 8 U when swapping a pen cartridge) are NOT therapeutic
insulin. The mobile app already tracks is_prime locally and excludes it from its
own stats; this adds the server column so the flag syncs and the report / TDD /
IOB / correction analytics exclude it too.

Column is NOT NULL DEFAULT false → all existing rows become "not priming", the
safe assumption. Only the mobile knows which historical doses were primes; those
get corrected on re-push via the sync idempotency-update path (push_insulin).

Revision ID: 0037
Revises: 0036
Create Date: 2026-07-04
"""
from alembic import op
import sqlalchemy as sa

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "insulin_doses",
        sa.Column("is_prime", sa.Boolean(), server_default="false", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("insulin_doses", "is_prime")

"""0060 study_invites — jednorázové zvací kódy pro studijní režim (invite-only)

Uzavřená klinická studie: admin vydá kód, účastník se s ním JEDNOU zaregistruje
(`POST /auth/register` v `study_mode`). Kód JEN jako SHA-256 hash. Aditivní tabulka,
žádná změna existujících. Nesouvisí s consentem (krytí = papírový souhlas).

Revision ID: 0060
Revises: 0059
"""
from alembic import op
import sqlalchemy as sa

revision = "0060"
down_revision = "0059"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "study_invites",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("note", sa.String(length=120), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("used_by_user_id", sa.Integer(), nullable=True),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
    )
    # Unikátní lookup kódu při registraci; hash → žádný plaintext v DB.
    op.create_index(
        "ix_study_invites_code_hash", "study_invites", ["code_hash"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_study_invites_code_hash", table_name="study_invites")
    op.drop_table("study_invites")

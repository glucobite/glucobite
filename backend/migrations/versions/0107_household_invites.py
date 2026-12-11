"""VV-R1 B (28. 10. 2026): pozvánky „člen domácnosti".

Revision ID: 0107
Revises: 0106

PROČ
----
Majitel 28. 10. 2026: *„ohledne registrace a domacnosti -> prosim B -> jednoznacne“*.
Správce vydá jednorázovou pozvánku (7 dní, lze zrušit), pozvaný si s ní založí
vlastní účet. Návrh ``docs/NAVRH-VV-R1-REGISTRACE-DOMACNOST-2026-10-28.md``.

CO DĚLÁ
-------
⭐ Jen PŘIDÁVÁ novou tabulku ``household_invites`` (⛔ změna existujících
tabulek, ⛔ backfill). Kód jen jako otisk (``code_hash``, unikátní index).
⛔ Výpočet dávky / IOB / alarmy se nemění. Idempotentní oběma směry.
"""
from alembic import op
import sqlalchemy as sa

revision = "0107"
down_revision = "0106"
branch_labels = None
depends_on = None

TABLE = "household_invites"
INDEX = "ix_household_invites_code_hash"


def _has_table() -> bool:
    return sa.inspect(op.get_bind()).has_table(TABLE)


def upgrade() -> None:
    if _has_table():
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("note", sa.String(length=120), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("used_by_user_id", sa.Integer(), nullable=True),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by", sa.Integer(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
    )
    op.create_index(INDEX, TABLE, ["code_hash"], unique=True)


def downgrade() -> None:
    if not _has_table():
        return
    op.drop_index(INDEX, table_name=TABLE)
    op.drop_table(TABLE)

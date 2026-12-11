"""RUN8 B8 (5. 11. 2026): darování dat — výchozí interval v databázi 1 den (jako kód).

Revision ID: 0109
Revises: 0107

PROČ
----
KONTROLA-F9-S §4: ``donation_settings.interval_days`` má v ORM (model, schémata,
služba) výchozí **1 den**, ale v databázi ``server_default="7"`` (migrace 0105).
Řádky dnes zakládá vždy kód s 1 ⇒ nic se neděje, ale řádek vložený mimo ORM
(ruční SQL, budoucí migrace) by dostal 7. Majitel 5. 11. 2026: *„B8 a“* —
sjednotit podle kódu (1 den).

⭐ Číslo 0109 navazuje přímo na 0107 (jinak KeyError '0108' při startu).
⛔ 0108 se NEPOUŽIJE — rezervace zrušena (R8-E2, KONTROLA-RUN8 6. 11. 2026: „0108 za
0109“ mátlo). Další migrace = **0110** s ``down_revision = "0109"`` (jedna hlava).

CO DĚLÁ
-------
⭐ JEN výchozí hodnota sloupce (``ALTER COLUMN … SET DEFAULT 1``).
⛔ Stávající řádky se NEMĚNÍ — interval, který si dárce zvolil (1 / 7 / 30), zůstává.
⛔ ``DONATION_ENABLED`` zůstává vypnuté; výpočet dávky / IOB / alarmy beze změny.
Idempotentní oběma směry (bez tabulky nic nedělá); downgrade vrátí ``7``.
"""
from alembic import op
import sqlalchemy as sa

revision = "0109"
down_revision = "0107"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if _has_table("donation_settings"):
        op.alter_column("donation_settings", "interval_days", server_default="1")


def downgrade() -> None:
    if _has_table("donation_settings"):
        op.alter_column("donation_settings", "interval_days", server_default="7")

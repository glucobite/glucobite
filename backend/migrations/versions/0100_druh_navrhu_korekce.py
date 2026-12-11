"""B10 (medicínský audit 2026-10, kolo 10 „O9 ano"): kalkulačka korekce bez jídla.

Revision ID: 0100
Revises: 0099

PROČ
----
Téměř všechny korekce ve zkušebních datech vznikly bez návrhu appky (dotaz 6) — appka
samostatnou korekci nepočítala. B10 přidává tlačítko „Korekce" a endpoint
``POST /bolus-calculator/korekce``. Návrh korekce se ukládá do STEJNÉ tabulky
``bolus_suggestions`` (``meal_id`` NULL) a podaná korekce jde přes stávající
``/confirm`` (NOC-OTAZKY B15). Aby dotaz 6 uměl rozlišit, kolik korekcí šlo
podle appky, potřebuje návrh **druh**.

CO DĚLÁ
-------
⭐ Jen PŘIDÁVÁ sloupec (runbook kap. 0 bod 9: aditivní, nullable, s výchozí
hodnotou):

``bolus_suggestions``
  * ``druh VARCHAR(16) NULL DEFAULT 'jidlo'`` — 'jidlo' | 'korekce'.
    Stávající řádky dostanou 'jidlo' (server_default; PostgreSQL 11+ bez
    přepisu tabulky). Do výpočtu ⛔ nevstupuje.

⚠️ ČÍSLO: 0099 = B6 ⇒ B10 = **0100**; B7 dostane další volné (0101+).

Idempotentní oběma směry.
"""
from alembic import op
import sqlalchemy as sa

revision = "0100"
down_revision = "0099"
branch_labels = None
depends_on = None

_TABULKA = "bolus_suggestions"
_SLOUPEC = "druh"


def _column_exists(table: str, column: str) -> bool:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(table):
        return False
    return any(c["name"] == column for c in insp.get_columns(table))


def upgrade() -> None:
    if not _column_exists(_TABULKA, _SLOUPEC):
        op.add_column(
            _TABULKA,
            sa.Column(
                _SLOUPEC, sa.String(16), nullable=True,
                server_default=sa.text("'jidlo'"),
                comment="B10: druh navrhu jidlo | korekce; do davky nevstupuje",
            ),
        )


def downgrade() -> None:
    if _column_exists(_TABULKA, _SLOUPEC):
        op.drop_column(_TABULKA, _SLOUPEC)


# EOF buffer for OneDrive integrity.
# ..............................................

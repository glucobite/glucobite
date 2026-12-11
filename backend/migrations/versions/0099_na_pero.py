"""B6 (medicínský audit 2026-10, M-014): karta dávky „Na pero".

Revision ID: 0099
Revises: 0098

PROČ
----
Kalkulačka počítá na 0,1 U, pero dá jen celé kroky (1 U NovoPen 6, 0,5 U
Echo Plus). B6 ukáže „Na pero: N U" (jen ZOBRAZENÍ, ``suggested_dose`` se
nemění) a uloží zobrazenou hodnotu pro pozdější rozbory.

CO DĚLÁ
-------
⭐ Jen PŘIDÁVÁ sloupce (runbook kap. 0 bod 9: aditivní, nullable, bez
backfillu):

``bolus_suggestions``
  * ``pen_dose_u FLOAT`` — zobrazené „na pero" k hlavnímu návrhu
    (NULL = nezobrazilo se / starší záznam).

``user_pen_configs``
  * ``dose_step_u FLOAT`` — krok pera, jen ZÁLOHA nastavení z mobilu.
    ⚠️ Runbook psal ``NOT NULL DEFAULT 1.0``; tady nullable bez defaultu
    (pravidlo 0.9 + NULL = „mobil krok nenahlásil", ⛔ ne tichá 1,0).
    Server ho pro výpočet ⛔ nečte (NOC-OTAZKY B18: krok jde v ``/suggest``).

⚠️ ČÍSLO: 0098 = B3 ⇒ B6 = **0099**; B7 dostane další volné (0100+).

Idempotentní oběma směry.
"""
from alembic import op
import sqlalchemy as sa

revision = "0099"
down_revision = "0098"
branch_labels = None
depends_on = None

_SLOUPCE = (
    ("bolus_suggestions", "pen_dose_u", sa.Float(),
     "B6: zobrazena davka Na pero (zaokrouhleni zobrazeni); do davky nevstupuje"),
    ("user_pen_configs", "dose_step_u", sa.Float(),
     "B6: krok pera v U (0.5 / 1.0), jen zaloha z mobilu"),
)


def _column_exists(table: str, column: str) -> bool:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(table):
        return False
    return any(c["name"] == column for c in insp.get_columns(table))


def upgrade() -> None:
    for tabulka, sloupec, typ, komentar in _SLOUPCE:
        if not _column_exists(tabulka, sloupec):
            op.add_column(
                tabulka,
                sa.Column(sloupec, typ, nullable=True, comment=komentar),
            )


def downgrade() -> None:
    for tabulka, sloupec, _typ, _komentar in reversed(_SLOUPCE):
        if _column_exists(tabulka, sloupec):
            op.drop_column(tabulka, sloupec)


# EOF buffer for OneDrive integrity.
# ..............................................

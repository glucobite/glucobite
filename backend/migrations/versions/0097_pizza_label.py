"""B8.2 (medicínský audit 2026-10, M-041): odpověď „Byla to pizza dávka?"
u dávky inzulinu.

Revision ID: 0097
Revises: 0096

PROČ
----
Druhá (pizza) dávka se dosud poznávala jen podle času (bolus > 30 min po
jídle). Korekce po jídle se tak počítala do velikosti i četnosti druhé dávky.
Appka se nově zeptá „Byla to pizza dávka?" (runbook B8.2, rozhodnutí majitele
kola 1–2, 6; NOC-OTAZKY B23, B26) a odpověď uloží k dávce. 'ne' ⇒ dávka se
z pizza detekce i z velikosti druhé dávky vyřadí; neoznačené dávky se počítají
jako dřív (O50).

CO DĚLÁ
-------
⭐ Jen PŘIDÁVÁ sloupec ``insulin_doses.pizza_label VARCHAR(4) NULL``
(runbook kap. 0 bod 9: aditivní, nullable, bez defaultu, bez backfillu).
NULL = neoznačeno / starší APK. Do IOB, TDD ani výpočtu první dávky
⛔ nevstupuje.

⚠️ ČÍSLO: runbook rezervoval čísla po 0095 jinak — majitel (NOC-OTAZKY B1,
1. 10. 2026) rozhodl číslovat další volná: 0096 = B2.1, 0097 = B8; B3 a B7
dostanou další volná (0098+). Zapsáno v runbooku.

Idempotentní oběma směry (sloupec se přidá / odebere jen když (ne)existuje).
"""
from alembic import op
import sqlalchemy as sa

revision = "0097"
down_revision = "0096"
branch_labels = None
depends_on = None

TABLE = "insulin_doses"
COLUMN = "pizza_label"


def _column_exists(table: str, column: str) -> bool:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(table):
        return False
    return any(c["name"] == column for c in insp.get_columns(table))


def upgrade() -> None:
    if not _column_exists(TABLE, COLUMN):
        op.add_column(
            TABLE,
            sa.Column(
                COLUMN, sa.String(4), nullable=True,
                comment=(
                    "B8.2: Byla to pizza davka? 'ano' / 'ne' / NULL = "
                    "neoznaceno (pocita se jako drive)."
                ),
            ),
        )


def downgrade() -> None:
    if _column_exists(TABLE, COLUMN):
        op.drop_column(TABLE, COLUMN)


# EOF buffer for OneDrive integrity.
# ..............................................

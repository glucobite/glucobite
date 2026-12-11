"""B2.1 (medicínský audit 2026-10, O7): záznam „uživatel si odkryl dávku bez
stropu aktivního inzulinu".

Revision ID: 0096
Revises: 0095

PROČ
----
Strop aktivního inzulinu (G2, IOB + dávka ≤ 40 % denní dávky) dávku dál
stahuje, ale číslo spočtené BEZ stropu appka nově ukáže jen po vědomém
klepnutí „Ukázat spočtenou dávku (bez stropu)" (rozhodnutí majitele, kolo 9).
Pro rozbory („kolikrát uživatel chtěl víc než strop") se zapíše čas PRVNÍHO
klepnutí (NOC-OTAZKY B9). ⛔ Nic dalšího to neovlivní, do výpočtu dávky
⛔ nevstupuje.

CO DĚLÁ
-------
⭐ Jen PŘIDÁVÁ sloupec ``bolus_suggestions.strop_odkryt_at TIMESTAMPTZ NULL``
(runbook kap. 0 bod 9: aditivní, nullable, bez defaultu, bez backfillu).
NULL = neklepl / starší APK.

⚠️ ČÍSLO: runbook si 0096 původně rezervoval pro B7 — 0095 obsadila T2-B,
majitel (NOC-OTAZKY B1, 1. 10. 2026) rozhodl číslovat další volná. 0096 tedy
použil B2.1; B3 a B7 dostanou další volná (0097+). Zapsáno v runbooku.

Idempotentní oběma směry (sloupec se přidá / odebere jen když (ne)existuje).
"""
from alembic import op
import sqlalchemy as sa

revision = "0096"
down_revision = "0095"
branch_labels = None
depends_on = None

TABLE = "bolus_suggestions"
COLUMN = "strop_odkryt_at"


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
                COLUMN, sa.DateTime(timezone=True), nullable=True,
                comment=(
                    "B2.1: kdy uzivatel poprve odkryl davku bez stropu "
                    "aktivniho inzulinu (G2); NULL = neklepl. Jen rozbory."
                ),
            ),
        )


def downgrade() -> None:
    if _column_exists(TABLE, COLUMN):
        op.drop_column(TABLE, COLUMN)


# EOF buffer for OneDrive integrity.
# ..............................................

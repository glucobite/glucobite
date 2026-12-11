"""U7-9 (2026-10-15): 90% interval u shadow predikcí Modelu A.

Revision ID: 0103
Revises: 0102

PROČ
----
Formální brána M4 (``services.model_a_m4_evaluation``) potřebuje pokrytí
90% intervalu. Shadow dosud ukládal jen 80% interval, takže verdikt M4 byl
vždy ``NOT_EVALUATED`` (kontrola 15. 10. 2026,
``docs/MODEL-A-M4-KONTROLA-2026-10-15.md``). Majitel 15. 10. 2026:
„jednoznačně začneme okamžitě ukládat ten 90% interval".

CO DĚLÁ
-------
⭐ Jen PŘIDÁVÁ dva sloupce (DK9), oba nullable, bez defaultu, ⛔ bez backfillu:
staré řádky zůstanou NULL = „90 % tehdy nebylo uloženo" (⛔ nic se zpětně
nedopočítává). NULL i u nových řádků, když model 90 % nedodá (conformal
bundle) nebo není platný (neobsahuje 80% interval). Bod, 80% interval ani
brány abstence se nemění. Idempotentní oběma směry.
"""
from alembic import op
import sqlalchemy as sa

revision = "0103"
down_revision = "0102"
branch_labels = None
depends_on = None

TABLE = "model_a_shadow_predictions"

#: (sloupec, typ, komentář)
COLUMNS = (
    ("interval_90_low", sa.Float(),
     "U7-9: dolni mez 90% intervalu; NULL = model 90 % nedodal / stary radek."),
    ("interval_90_high", sa.Float(),
     "U7-9: horni mez 90% intervalu; NULL = model 90 % nedodal / stary radek."),
)


def _column_exists(table: str, column: str) -> bool:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(table):
        return False
    return any(c["name"] == column for c in insp.get_columns(table))


def upgrade() -> None:
    for column, type_, comment in COLUMNS:
        if not _column_exists(TABLE, column):
            op.add_column(
                TABLE,
                sa.Column(column, type_, nullable=True, comment=comment),
            )


def downgrade() -> None:
    for column, _type, _comment in reversed(COLUMNS):
        if _column_exists(TABLE, column):
            op.drop_column(TABLE, column)


# EOF buffer for OneDrive integrity.
# ..............................................

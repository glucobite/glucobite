"""INT06 (V6-C, 2026-09-26): kotva rozhodnutí u shadow predikcí Modelu A.

Revision ID: 0094
Revises: 0093

PROČ
----
Actual-fill (``services.model_shadow_service.run_actual_fill``) dřív při
doplňování reality ZNOVU vybíral CGM zdroj nad daty, která mezitím dorazila.
Pozdě dorazivší Libre tak umělo přepsat label predikce postavené z Dexcomu
(modelově: Dexcom po 30 min 5,0 mmol/l, pozdní Libre 20,0 ⇒ uloženo 20,0).
Nově se v okamžiku predikce uloží, KTERÝ bod kontrakt vybral, a fill hledá
realitu jen v jeho session.

CO DĚLÁ
-------
⭐ Jen PŘIDÁVÁ sloupce (DK9), všechny nullable, bez defaultu, bez backfillu:
staré řádky zůstanou NULL = „kotva neznámá" ⇒ fill je uzavře bez vymyšlené
reality. Sériové číslo senzoru se neukládá (jen SHA-256 klíče senzoru).
Idempotentní oběma směry (sloupec se přidá / odebere jen když (ne)existuje).

⚠️ Číslo: zadání vlny uvádělo předběžně 0093, to už obsadila V4-20
(``0093_o111_o112_zaloha_skore_a_senzor_neni``) ⇒ 0094 navazuje na 0093.
Potvrdí koordinátor.
"""
from alembic import op
import sqlalchemy as sa

revision = "0094"
down_revision = "0093"
branch_labels = None
depends_on = None

TABLE = "model_a_shadow_predictions"

#: (sloupec, typ, komentář)
COLUMNS = (
    ("anchor_decision", sa.String(64),
     "INT06: duvod vyberu zdroje v okamziku predikce; NULL = stary radek bez kotvy."),
    ("anchor_reading_id", sa.String(64),
     "INT06: id vybraneho CGM bodu (glucose_readings.id); NULL = abstence / bez kotvy."),
    ("anchor_source", sa.String(50),
     "INT06: zdroj vybraneho CGM bodu."),
    ("anchor_timestamp", sa.DateTime(timezone=True),
     "INT06: cas mereni vybraneho CGM bodu."),
    ("anchor_available_at", sa.DateTime(timezone=True),
     "INT06: kdy bod dorazil na server = max(timestamp, created_at); NULL = nevime."),
    ("anchor_sensor_key_sha256", sa.String(64),
     "INT06: SHA-256 klice senzoru (ne seriove cislo)."),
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

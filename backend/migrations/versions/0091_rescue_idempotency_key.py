"""0091 — ``rescue_events.idempotency_key`` + unikátní index (user_id, klíč)

⭐⭐ ČISTĚ PŘIDÁVAJÍCÍ (DK9): jeden NULLABLE sloupec + jeden index. Na žádná
existující data ⛔ nesahá, nic nemaže, nepřejmenovává, ⛔ nemá backfill —
všechny stávající řádky mají klíč NULL.

PROČ (M20, balík V4-F1, audit 2026-09-23)
-----------------------------------------
Hypo 3,2 mmol/l, zapíšeš 15 g hroznového cukru, síť vypadne těsně po
odeslání. Server záznam uloží, telefon odpověď nedostane ⇒ příští sync pošle
totéž znovu ⇒ server má 2× 15 g a deník i report léčby hypoglykémie ukazují
30 g. Nově mobil posílá ``idempotency_key`` (stabilní klíč lokálního řádku)
a ``POST /rescue/log`` při existujícím klíči vrátí PŮVODNÍ záznam.

UNIKÁTNOST
----------
``UNIQUE (user_id, idempotency_key)`` — klíč platí jen v rámci uživatele.
PostgreSQL NULL neporovnává ⇒ řádků bez klíče (stará APK 1.15.0) může být
libovolně mnoho, jejich chování se nemění. Index se staví nad malou tabulkou
se samými NULL ⇒ ⛔ žádný konflikt, rychlé.

POŘADÍ NASAZENÍ
---------------
⭐ **Migrovat PŘED nasazením kódu** (jako 0079–0090): nový kód sloupec čte
i zapisuje ⇒ bez migrace by ``/rescue/log`` i ``/rescue/list`` padaly na
``UndefinedColumn`` (⚠️ zápis léčby hypa!). Starý kód sloupec nezná a nevadí
mu ⇒ migrace je bezpečná i samostatně.

IDEMPOTENCE / ROLLBACK
----------------------
``upgrade`` nic nepřidá, co už existuje; ``downgrade`` nic nemaže, co
neexistuje. ``downgrade`` zahodí jen klíče (ODVOZENÁ identita, ⛔ žádný
zdravotní údaj) — záznamy léčby zůstanou. ⚠️ Po rollbacku kódu i migrace se
vrací jen původní riziko zdvojení při ztracené odpovědi.

Revision ID: 0091
Revises: 0090
"""
from alembic import op
import sqlalchemy as sa

revision = "0091"
down_revision = "0090"
branch_labels = None
depends_on = None


TABLE = "rescue_events"
COLUMN = "idempotency_key"
INDEX = "uq_rescue_events_user_idempotency_key"


def _insp():
    return sa.inspect(op.get_bind())


def _column_exists() -> bool:
    insp = _insp()
    if not insp.has_table(TABLE):
        return False
    return any(c["name"] == COLUMN for c in insp.get_columns(TABLE))


def _index_exists() -> bool:
    insp = _insp()
    if not insp.has_table(TABLE):
        return False
    return any(i["name"] == INDEX for i in insp.get_indexes(TABLE))


def upgrade() -> None:
    if not _column_exists():
        op.add_column(
            TABLE,
            sa.Column(
                COLUMN,
                sa.String(100),
                nullable=True,
                comment="M20: identita udalosti od klienta; NULL = stara APK.",
            ),
        )
    if not _index_exists():
        op.create_index(INDEX, TABLE, ["user_id", COLUMN], unique=True)


def downgrade() -> None:
    if _index_exists():
        op.drop_index(INDEX, table_name=TABLE)
    if _column_exists():
        op.drop_column(TABLE, COLUMN)


# EOF buffer for OneDrive integrity.
# ..............................................

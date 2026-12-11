"""0092 — tabulka ``supply_operation_receipts`` (účtenky odečtu / doplnění zásob)

⭐⭐ ČISTĚ PŘIDÁVAJÍCÍ (DK9): jedna NOVÁ tabulka + unikátní omezení. Na žádná
existující data ⛔ nesahá, nic nemaže, nepřejmenovává, ⛔ nemá backfill.

PROČ (HR07, balík V4-G, audit 2026-09-23)
----------------------------------------
Měníš senzor, appka se zeptá „odečíst 1 ks ze zásob?", ťukneš Odečíst. Server
odečte (3 → 2), ale odpověď se ztratí ⇒ appka hlásí „nepovedlo se" a příště se
zeptá znovu ⇒ druhý odečet (2 → 1), přitom v šuplíku leží 2 senzory. Nově mobil
posílá hlavičku ``Idempotency-Key`` a server si u zásoby zapamatuje účtenku
(klíč, operace, množství); opakování se stejným klíčem už nic neodečte.

UNIKÁTNOST
----------
``UNIQUE (supply_id, idempotency_key)`` — klíč platí v rámci jedné zásoby.
Vlastnictví jde přes ``user_supplies`` (router účtenku čte až po ověření
id + user_id). ``ON DELETE CASCADE`` ⇒ smazání zásoby / účtu účtenky uklidí.

POŘADÍ NASAZENÍ
---------------
⭐ **Migrovat PŘED nasazením kódu**: nový kód tabulku čte i zapisuje (ale jen
když klient pošle ``Idempotency-Key``; bez klíče — APK ≤ 1.15.0 — na ni vůbec
nesáhne). Starý kód tabulku nezná a nevadí mu ⇒ migrace je bezpečná i samostatně.

IDEMPOTENCE / ROLLBACK
----------------------
``upgrade`` nic nezaloží, co už existuje; ``downgrade`` nic nemaže, co
neexistuje. ``downgrade`` zahodí jen účtenky (technická identita operace,
⛔ žádný zdravotní údaj) — zásoby zůstanou. ⚠️ Po rollbacku se vrací jen původní
riziko dvojího odečtu při ztracené odpovědi.

Revision ID: 0092
Revises: 0091
"""
from alembic import op
import sqlalchemy as sa

revision = "0092"
down_revision = "0091"
branch_labels = None
depends_on = None


TABLE = "supply_operation_receipts"
UNIQUE = "uq_supply_operation_receipts_supply_key"


def _table_exists() -> bool:
    return sa.inspect(op.get_bind()).has_table(TABLE)


def upgrade() -> None:
    if _table_exists():
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "supply_id",
            sa.Integer(),
            sa.ForeignKey("user_supplies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "idempotency_key",
            sa.String(100),
            nullable=False,
            comment="HR07: klíč operace od klienta (hlavička Idempotency-Key).",
        ),
        sa.Column("operation", sa.String(20), nullable=False),
        sa.Column("amount", sa.Float(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("supply_id", "idempotency_key", name=UNIQUE),
    )


def downgrade() -> None:
    if _table_exists():
        op.drop_table(TABLE)


# EOF buffer for OneDrive integrity.
# ..............................................

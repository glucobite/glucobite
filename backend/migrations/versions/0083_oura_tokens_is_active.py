"""0083 — ``oura_tokens.is_active``: aby odvolání souhlasu umělo Ouru VYPNOUT

CO TAHLE MIGRACE DĚLÁ
---------------------
Přidává **jeden boolean sloupec** ``is_active`` na existující ``oura_tokens``,
``NOT NULL DEFAULT TRUE``. Na PostgreSQL 11+ je ``ADD COLUMN`` s konstantním
``DEFAULT`` metadatová operace (⛔ nepřepisuje řádky), takže i na tabulce
s daty je to okamžité.

⭐ ``DEFAULT TRUE`` je ZÁMĚR: existující připojení jsou **aktivní** — což je
přesně dnešní chování. ⛔ Migrace sama nikomu nic nevypne.

PROČ VŮBEC
----------
🔴 Nález 15. 9. 2026. Odvolání souhlasu ``third_party_integrations`` mělo od
14. 9. „opravdu zastavit sběr" (``services/integrations_disconnect.py``).
Zastavilo ho ale **jen u Dexcomu a Libre** — u těch dvou existuje
``is_active``, které se dá přepnout.

⚠️ **Oura žádný takový vypínač neměla.** ``OuraToken`` je jen úložiště
OAuth tokenů; dokud token existuje, ``oura_auth_service.get_valid_token``
ho vydá a ``tasks/wearables_sync`` sbírá dál. ⇒ Člověk odvolal souhlas
a Oura Ring **sbírala spánek, tep a SpO2 dál**.

🪤 Proč to nešlo obejít mazáním tokenu: smazat token = odpojit natrvalo
a člověk by se musel znovu proklikat OAuth souhlasem u Oury. Odvolání
našeho souhlasu má sběr **zastavit**, ⛔ ne mu sebrat cestu zpátky.
(Táž úvaha jako u Dexcomu — viz ``_deaktivuj`` v ``integrations_disconnect``:
*„člověk si po opětovném udělení souhlasu nemá znovu opisovat hesla"*.)

⭐⭐ PRAVIDLO, kvůli kterému tenhle sloupec vzniká:
*Co slíbím, že vypnu, musím umět i vypnout — a „nemá to vypínač"
⛔ není důvod, je to chybějící sloupec.*

KDE SE TO PROJEVÍ V KÓDU
------------------------
⭐ Jediná brána je ``services/oura_auth_service.get_valid_token`` — tudy
prochází **každé** volání Oura API (sync i ruční). ``is_active = False``
⇒ vrací ``None`` ⇒ ``sync_oura_data`` se korektně ukončí jako „nepřipojeno",
⛔ bez výjimky a ⛔ bez pádu úlohy.
⚠️ ``exchange_code`` (nové připojení / reconnect) sloupec vrací na ``True``.

POŘADÍ VŮČI NASAZENÍ KÓDU
-------------------------
⭐ **Migrovat PŘED nasazením kódu** (jako 0079/0081/0082): nový ORM model
sloupec zná a při ``INSERT`` ho uvádí. ⛔ Starý kód o sloupci neví a
nesáhne na něj (``DEFAULT TRUE`` mu dá správnou hodnotu) ⇒ migrace je
bezpečná i sama o sobě, ⛔ bez nasazeného kódu.

⛔ ŽÁDNÁ ZDRAVOTNÍ DATA
----------------------
Boolean „sbírá se / nesbírá se". ⛔ Žádné měření, ⛔ žádné tokeny.

IDEMPOTENCE
-----------
``upgrade`` sloupec nepřidává, pokud už existuje; ``downgrade`` ho nemaže,
pokud neexistuje.

ROLLBACK
--------
``downgrade`` sloupec zahodí. 🔴 **POZOR na význam:** tím se ztratí
informace „tenhle člověk si Ouru vypnul odvoláním souhlasu" a starý kód
začne sbírat znovu. ⇒ Rollback téhle migrace je **návrat k té chybě**,
kterou opravuje. Dělat ho jen společně s rollbackem kódu a vědomě.

Revision ID: 0083
Revises: 0082
"""
from alembic import op
import sqlalchemy as sa

revision = "0083"
down_revision = "0082"
branch_labels = None
depends_on = None


TABLE = "oura_tokens"
COLUMN = "is_active"


def _column_exists() -> bool:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(TABLE):
        return False
    return any(c["name"] == COLUMN for c in insp.get_columns(TABLE))


def upgrade() -> None:
    if _column_exists():
        return
    op.add_column(
        TABLE,
        sa.Column(
            COLUMN,
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
            comment=(
                "False = sber z Oury je ZASTAVEN (odvolani souhlasu "
                "third_party_integrations). Token zustava ulozeny, aby se "
                "clovek nemusel znovu proklikavat OAuth. Branou je "
                "oura_auth_service.get_valid_token."
            ),
        ),
    )


def downgrade() -> None:
    if not _column_exists():
        return
    op.drop_column(TABLE, COLUMN)


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................

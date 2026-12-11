"""0087 — ``meals.photo_path``: fotka položky katalogu jídel žije i na serveru

CO TAHLE MIGRACE DĚLÁ
---------------------
Přidává **jeden nullable ``VARCHAR(500)`` sloupec** ``photo_path`` na
existující tabulku ``meals`` (katalog jídel). Stejný tvar, typ i význam jako
``meal_events.photo_path`` (F5, 2026-07): relativní cesta k WebP souboru
pod ``settings.upload_dir``, odvozená JEN z ``user_id`` + ``meal_id``
(``{user_id}/meals/{meal_id}.webp``). ⛔ Nic nepřepisuje, nemaže, ⛔ nemá
backfill, ⛔ nemá default. ``ADD COLUMN`` bez ``NOT NULL`` a bez ``DEFAULT``
je na PostgreSQL metadatová operace — okamžitá i na tabulce s daty.

⭐ **Migrovat PŘED nasazením kódu** (jako 0079–0086): nový ORM model sloupec
při ``INSERT``/``UPDATE`` uvádí ⇒ nový kód bez migrace by na
``POST /api/v1/meals`` padal (``UndefinedColumn``) a katalog by přestal jít
zakládat. Starý kód sloupec nezná a nesáhne na něj ⇒ migrace je bezpečná
i samostatně, před kódem.
⛔ Bolusová matematika ani alarmová cesta se tohoto sloupce ⛔ netýkají.

PROČ
----
🗣️ Přání majitele (16. 9. 2026, potvrzeno 23. 9.): *„když už si někdo dělá
nějaký katalog, tak ať se synchronizuje CELÝ kompletně, všechna data o každé
položce včetně fotek."*

Do teď platilo (``docs/BACKLOG.md``): fotky u **zapsaných jídel**
(``meal_events``) se nahrávají i stahují ⇒ po přihlášení na novém telefonu se
vrátí. Fotky u **položek katalogu** (``meals``) žily ⛔ jen v telefonu
(``food_photo_service.dart``, ``app_documents/food_photos/``) ⇒ při
odhlášení / přeinstalaci **nenávratně pryč**. Tenhle sloupec je serverová
polovina nápravy — druhá polovina je ``routers/meals.py`` (upload/download/
delete) a mobilní fronta (``meal_catalog_photo_sync_service.dart``).

⚖️ OSOBNÍ ÚDAJ
--------------
Fotka jídla je osobní údaj. Sloupec nese jen CESTU (žádný obsah); soubor sám
je na disku Fernet-šifrovaný (D-02, ``storage_service``), servírovaný výhradně
přes user-scoped endpoint (vlastnictví ověřuje ``MealService.get_or_404``,
cizí ID ⇒ 404 — viz ``tests/test_multiuser_isolation.py``).

IDEMPOTENCE
-----------
``upgrade`` sloupec nepřidává, pokud už existuje; ``downgrade`` ho nemaže,
pokud neexistuje.

ROLLBACK
--------
``downgrade`` sloupec zahodí ⇒ server zapomene, ke kterým jídlům má fotku.
⚠️ Soubory na disku (``{upload_dir}/{user_id}/meals/``) se ⛔ nemažou —
po opětovném ``upgrade`` je ale nikdo znovu nenalinkuje (mobil je znovu
nahraje z lokální fronty jen tam, kde je ještě má). Položky katalogu samotné
(``name``, ``carbs_grams``, …) se ⛔ nedotkne nic.

Revision ID: 0087
Revises: 0086
"""
from alembic import op
import sqlalchemy as sa

revision = "0087"
down_revision = "0086"
branch_labels = None
depends_on = None


TABLE = "meals"
COLUMN = "photo_path"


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
            sa.String(length=500),
            nullable=True,
            comment=(
                "Relativni cesta k WebP fotce polozky katalogu pod upload_dir "
                "({user_id}/meals/{meal_id}.webp), stejny vzor jako "
                "meal_events.photo_path. NULL = bez fotky. Soubor je na disku "
                "Fernet-sifrovany (D-02); cteni jen pres user-scoped endpoint."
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

"""0086 — ``user_consents.shown_locale``: v jakém jazyce člověk souhlas OPRAVDU četl

CO TAHLE MIGRACE DĚLÁ
---------------------
Přidává **jeden nullable ``VARCHAR(10)`` sloupec** na existující
``user_consents`` (migrace 0045). Nic nepřepisuje, nemaže, ⛔ nemá backfill,
⛔ nemá default. ``ADD COLUMN`` bez ``NOT NULL`` a bez ``DEFAULT`` je na
PostgreSQL metadatová operace — na tabulce s daty okamžitá. Stávající řádky
souhlasů dostanou ``NULL``.

⭐ **Migrovat PŘED nasazením kódu** (jako 0079/0081/0082/0084/0085): nový ORM
model sloupec při ``INSERT``/``UPDATE`` uvádí, takže nový kód bez migrace by
na ``POST /api/v1/consents`` padal (``UndefinedColumn``) — a udělení souhlasu
by přestalo jít uložit. Starý kód sloupec nezná a nesáhne na něj ⇒ ⭐ migrace
je bezpečná i samostatně, před kódem.
⛔ Alarmové cesty se to ⛔ netýká vůbec: souhlas ⛔ není za zámkem alarmů
(``tests/test_alarmova_cesta_neni_za_zamkem_2026_09_14.py``).

PROČ
----
🔴 **Nález 22. 9. 2026.** ``ConsentService.grant()`` ukládal do ``locale``
hodnotu z **těla požadavku** — tedy jazyk, který si klient **přál**.
``backend/consent_texts.json`` má přitom dnes ⛔ jen ``locales.cs`` ⇒ Slovák
dostal **český** právní text (fallback se od 18. 9. přiznává v
``/consents/texts`` přes ``fallback_locale``), ⛔ ale v databázi vznikl
doklad *„souhlas udělen v `sk`"* nad **českým** zněním.

⭐⭐ *Doklad o souhlasu musí říct, **CO ČLOVĚK VIDĚL**, ⛔ ne co si přál
vidět.* Přesně tohle by rozhodovalo u soudu nebo při kontrole ÚOOÚ —
a rozpor v něm nejde vysvětlit zpětně.

⭐ PROČ NOVÝ SLOUPEC, A ⛔ NE PŘEPSÁNÍ VÝZNAMU ``locale``
--------------------------------------------------------
Nabízelo se nechat ``locale`` (jeho komentář ostatně *„jazyk, ve kterém
uživatel souhlas viděl"* už tvrdil) a jen do něj začít ukládat správnou
hodnotu. ⛔ **Nešlo by pak poznat, který řádek je který:** řádky zapsané
před opravou a po ní by měly týž sloupec s **jiným významem** a ⛔ žádný
příznak, podle kterého je rozlišit. ⇒ Právní záznam, u kterého se musí
hádat, co v něm stojí, ⛔ není záznam.

⇒ ⭐ Dvě různá fakta = dva sloupce:
  * ``locale``       → co si klient **vyžádal** (beze změny, i historicky),
  * ``shown_locale`` → co se člověku **ukázalo** (⭐ nové, od 0086).

⚠️ Ten první ⛔ není zbytečný: rozdíl mezi nimi je **měřitelný důkaz**, že
appka mluví jazykem, který server neumí — přesně backlogová položka
*„musíme appku lokalizovat"* (rozhodnutí majitele 18. 9., otázka 7).

❔ NULL ⛔ NENÍ „čeština" — JE TO „NEVÍME"
-----------------------------------------
⭐⭐ *Naměřená 0 je VÝSLEDEK; chybějící údaj je NEZNALOST.*
``NULL`` v tomhle sloupci znamená: řádek vznikl **před 22. 9. 2026**, kdy se
použitý jazyk ⛔ nikam nezapisoval.

⛔ **Backfill se ZÁMĚRNĚ nedělá**, ačkoli by byl technicky triviální
(``UPDATE … SET shown_locale = 'cs'``) a skoro jistě by trefil pravdu —
katalog jiný jazyk než ``cs`` nikdy neměl. ⛔ Jenže *skoro jistě* je
**domněnka**, a domněnka zapsaná do dokladu o souhlasu je k nerozeznání od
zjištěného faktu. ⭐ Přiznaná mezera je poctivější než dobře míněný dohad.

⛔ ŽÁDNÁ ZDRAVOTNÍ DATA
----------------------
Kód jazyka (``cs``/``sk``/``en``). ⛔ Žádné měření, ⛔ žádný identifikátor.

IDEMPOTENCE
-----------
``upgrade`` sloupec nepřidává, pokud už existuje; ``downgrade`` ho nemaže,
pokud neexistuje.

ROLLBACK
--------
``downgrade`` sloupec zahodí. ⚠️ Ztratí se tím **doklad o zobrazeném
jazyce** u souhlasů udělených mezitím — stav se vrátí přesně tam, kde byl
před 22. 9. 2026 (❔ nevíme). ⛔ Samotné souhlasy (``status``, ``granted_at``,
``consent_version``) se ⛔ nedotkne nic.

Revision ID: 0086
Revises: 0085
"""
from alembic import op
import sqlalchemy as sa

revision = "0086"
down_revision = "0085"
branch_labels = None
depends_on = None


TABLE = "user_consents"
COLUMN = "shown_locale"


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
            sa.String(length=10),
            nullable=True,
            comment=(
                "Jazyk, ve kterem se text souhlasu cloveku SKUTECNE zobrazil "
                "(po fallbacku katalogu). Sloupec 'locale' vedle je jazyk, "
                "ktery si klient VYZADAL — nemusi to byt tentyz. "
                "NULL = NEVIME (radek vznikl pred 22. 9. 2026) — NULL NENI "
                "'cs'; backfill se zamerne nedelal."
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

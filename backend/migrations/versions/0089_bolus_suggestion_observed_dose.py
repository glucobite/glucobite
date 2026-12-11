"""0089 — ``bolus_suggestions.observed_dose``: „SKUTEČNĚ PODÁNO“ vedle přijatého plánu

CO TAHLE MIGRACE DĚLÁ
---------------------
Přidává **jeden nullable ``FLOAT`` sloupec** na existující
``bolus_suggestions``. Nic nepřepisuje, nemaže, ⛔ nemá backfill, ⛔ nemá
default. ``ADD COLUMN`` bez ``NOT NULL`` a bez ``DEFAULT`` je na PostgreSQL
metadatová operace — na tabulce s daty okamžitá. Stávající návrhy dostanou
``NULL``.

⭐ **Migrovat PŘED nasazením kódu** (jako 0079–0088): nový ORM model sloupec
při ``INSERT`` uvádí, takže nový kód bez migrace by na ``POST
/bolus-calculator/suggest`` padal (``UndefinedColumn``) ⇒ ⛔ kalkulačka by
nevydala návrh. Starý kód sloupec nezná a nesáhne na něj ⇒ ⭐ migrace je
bezpečná i samostatně, před kódem. ⛔ Alarmové cesty se ⛔ netýká.

PROČ (M18, rozhodnutí majitele Q9 B, 25. 9. 2026)
-------------------------------------------------
*„přidat sloupec reálně podáno“.* Návrh kalkulačky má dnes jen
``actual_dose`` = **přijatý plán** (co člověk potvrdil v kartě) — a ten se
podle AUD7-008 ⛔ nesmí přepsat. Skutečnou sumu z pera / ruční dávky mobil
serveru posílá (druhý ``confirm``), ale server ji zahazoval. Report pak
nemohl říct *„přijato 6 U, podáno 8 U (+2 U)“*.

❔ NULL ⛔ NENÍ „0 U“ — JE TO „NEVÍME“
------------------------------------
⭐⭐ *Naměřená 0 je VÝSLEDEK; chybějící údaj je NEZNALOST.*
``NULL`` = návrh vznikl před touto migrací, NEBO po přijetí nepřišel sken
pera ani ruční dávka (nebo přišel po 30 min, kdy mobil pending návrh zahodí).
⛔ **Backfill se ZÁMĚRNĚ nedělá** — dosazovat historii z ``insulin_doses``
by byla domněnka (které dávce návrh patřil), zapsaná jako fakt.

⛔ DO VÝPOČTU NEVSTUPUJE
------------------------
Sloupec je jen doklad pro report. Výpočet dávky, IOB ani párování dávka↔návrh
(C19, balík V2a-A1 — cíl párování je ``actual_dose``) ho ⛔ nečtou. Učení ze
skutečné dávky přinese až C04 (samostatné rozhodnutí).

IDEMPOTENCE
-----------
``upgrade`` sloupec nepřidává, pokud už existuje; ``downgrade`` ho nemaže,
pokud neexistuje.

ROLLBACK
--------
``downgrade`` sloupec zahodí. ⚠️ Ztratí se tím **doklad „skutečně podáno“**
u návrhů potvrzených mezitím — stav se vrátí přesně tam, kde byl před
25. 9. 2026. ⛔ Přijatý plán (``actual_dose``, ``override_amount``) se
⛔ nedotkne nic.

Revision ID: 0089
Revises: 0088
"""
from alembic import op
import sqlalchemy as sa

revision = "0089"
down_revision = "0088"
branch_labels = None
depends_on = None


TABLE = "bolus_suggestions"
COLUMN = "observed_dose"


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
            sa.Float(),
            nullable=True,
            comment=(
                "M18/Q9 B: SKUTECNE PODANO (U) - suma z pera (NFC) nebo rucni "
                "davky, kterou mobil poslal DRUHYM confirmem (bez revalidacnich "
                "poli) po prijeti navrhu. Prvni zapis plati. actual_dose = "
                "prijaty PLAN se neprepisuje (AUD7-008). NULL = NEVIME "
                "(historie / sken neprisel), ne 0 U; backfill se zamerne nedelal. "
                "Do vypoctu davky nevstupuje."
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

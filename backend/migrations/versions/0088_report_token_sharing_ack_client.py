"""0088 — ``report_tokens.sharing_ack_client``: KDO potvrzení sdílení tvrdí (verze klienta)

CO TAHLE MIGRACE DĚLÁ
---------------------
Přidává **jeden nullable ``VARCHAR(32)`` sloupec** na existující
``report_tokens`` (vedle ``sharing_acknowledged_at`` z migrace 0084). Nic
nepřepisuje, nemaže, ⛔ nemá backfill, ⛔ nemá default. ``ADD COLUMN`` bez
``NOT NULL`` a bez ``DEFAULT`` je na PostgreSQL metadatová operace — na
tabulce s daty okamžitá. Stávající tokeny dostanou ``NULL``.

⭐ **Migrovat PŘED nasazením kódu** (jako 0079–0087): nový ORM model sloupec
při ``INSERT`` uvádí, takže nový kód bez migrace by na ``POST /export/generate``
padal (``UndefinedColumn``) — a pacient by ⛔ nevytvořil zprávu pro lékaře.
Starý kód sloupec nezná a nesáhne na něj ⇒ ⭐ migrace je bezpečná i
samostatně, před kódem. ⛔ Alarmové cesty se ⛔ netýká.

PROČ
----
Od 18. 9. 2026 (0084) se na token zapisuje **čas**, kdy člověk potvrdil
úkon „vydávám veřejný odkaz ven". ⛔ Nezapisuje se, **která verze appky**
potvrzení vydala — a tedy **které znění věty** člověk viděl. Znění žije
v ``.arb`` appky a mění se jen s verzí APK ⇒ verze APK je klíč ke znění.
Pro auditní stopu čas stačí (*„někdo potvrdil tehdy"*), pro doložení
*„potvrdil TOHLE znění"* ⛔ ne. Backlog: *„Doplnit k potvrzení i to, KDO ho
tvrdí."*

⭐ ODKUD HODNOTA JE — ⛔ ŽÁDNÝ NOVÝ MECHANISMUS
---------------------------------------------
Appka posílá tentýž řetězec, který už dnes posílá v heartbeatu dohledu
(``device_monitor_heartbeats.app_version``, ``String(32)``) a v telemetrii
chyb (``app_error_log.app_version``): ``DeviceContext.knownAppVersion``
(``package_info_plus``, ⛔ ne ručně zrcadlená konstanta). Když appka verzi
(ještě) nezná, pole **vynechá** — radši nic než konstanta, která lže.

❔ NULL ⛔ NENÍ „NEZNÁMÝ KLIENT" — JE TO „NEVÍME"
------------------------------------------------
⭐⭐ *Naměřená 0 je VÝSLEDEK; chybějící údaj je NEZNALOST.*
``NULL`` znamená: potvrdilo APK ≤ 1.9.1+16, které pole ⛔ neumí poslat, NEBO
jiný klient (skript, test), NEBO potvrzení vůbec nepřišlo
(``sharing_acknowledged_at`` je taky NULL).

⛔ **Backfill se ZÁMĚRNĚ nedělá.** Nabízelo by se dosadit historickým
tokenům s ``sharing_acknowledged_at`` verzi, která tehdy byla nasazená
(1.9.1+16) — ⛔ jenže to je **domněnka** (telefon mohl mít cokoli od
1.9.1+16 výš, ale i sideload), a domněnka zapsaná do dokladu je
k nerozeznání od zjištěného faktu. ⭐ Přiznaná mezera je poctivější.
Stejná úvaha jako u 0086 (``shown_locale``).

⛔ ŽÁDNÁ ZDRAVOTNÍ DATA
----------------------
Řetězec verze (``1.9.1+16``). ⛔ Žádné měření, ⛔ žádný identifikátor
zařízení ani osoby (viz allowlist v ``DeviceContext`` appky).

IDEMPOTENCE
-----------
``upgrade`` sloupec nepřidává, pokud už existuje; ``downgrade`` ho nemaže,
pokud neexistuje.

ROLLBACK
--------
``downgrade`` sloupec zahodí. ⚠️ Ztratí se tím **doklad o verzi klienta**
u tokenů vydaných mezitím — stav se vrátí přesně tam, kde byl před 23. 9.
2026 (❔ nevíme, kdo tvrdí). ⛔ Samotné potvrzení (``sharing_acknowledged_at``)
se ⛔ nedotkne nic.

Revision ID: 0088
Revises: 0087
"""
from alembic import op
import sqlalchemy as sa

revision = "0088"
down_revision = "0087"
branch_labels = None
depends_on = None


TABLE = "report_tokens"
COLUMN = "sharing_ack_client"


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
            sa.String(length=32),
            nullable=True,
            comment=(
                "Verze klienta (app_version appky, napr. '1.9.1+16'), ktery "
                "potvrdil vydani verejneho odkazu ven (POST /export/generate, "
                "pole sharing_ack_client). Plni se JEN spolu se "
                "sharing_acknowledged_at. NULL = NEVIME (starsi APK <= 1.9.1+16 "
                "pole neposila, nebo jiny klient) — NULL NENI 'neznamy klient'; "
                "backfill se zamerne nedelal."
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

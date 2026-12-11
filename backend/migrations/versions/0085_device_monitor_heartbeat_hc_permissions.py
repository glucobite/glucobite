"""0085 — ``device_monitor_heartbeats.hc_permissions_granted``: má appka Health Connect?

CO TAHLE MIGRACE DĚLÁ
---------------------
Přidává **jeden nullable boolean sloupec** na existující
``device_monitor_heartbeats`` (tep telefonu, migrace 0079). Nic nepřepisuje,
nemaže, nemá backfill, ⛔ nemá default. ``ADD COLUMN`` bez ``NOT NULL`` a bez
``DEFAULT`` je na PostgreSQL metadatová operace — na tabulce s daty okamžitá.
Stávající řádky tepu dostanou ``NULL``.

⭐ **Migrovat PŘED nasazením kódu** (jako 0079/0081/0082/0084): nový ORM
model sloupec při upsertu tepu uvádí, takže nový kód bez migrace by na
``POST /api/v1/monitor-heartbeat`` padal (``UndefinedColumn``) — a tep je
to, čím dohled vidí, jestli pacientovi běží hypo alarmy. Starý kód sloupec
nezná a nesáhne na něj ⇒ ⭐ migrace je bezpečná i samostatně, před kódem.

PROČ
----
Dohled do 21. 9. 2026 ⛔ nevěděl, jestli má appka oprávnění k Health
Connectu. Když ho uživatel odebere, data z Health Connectu přestanou chodit
a dohled to pozná až po prahu čerstvosti — ❔ „nevíme proč". Tep telefonu
(``schemas/monitor_heartbeat.MonitorHeartbeatIn``) je přesně to místo, kde
telefon o sobě říká, co umí; oprávnění k notifikacím, baterii a přesným
budíkům tudy chodí od 0079. Tohle je jejich chybějící sourozenec.

⚠️ POŘADÍ NASAZENÍ: backend ⇒ dohled ⇒ APK. Kontrakt tepu má
``extra="forbid"``; kdyby mobil pole poslal dřív, než ho backend zná,
skončil by KAŽDÝ tep 422 a dohled nad pacientem by přestal existovat.
⇒ Tahle migrace + kód backendu jdou ⛔ nutně první.

❔ NULL ⛔ NENÍ „nemá oprávnění" — JE TO „NEVÍME"
------------------------------------------------
⭐ Tři stavy, ⛔ nesmí se slít v dva:
  * ``TRUE``  → appka oprávnění má,
  * ``FALSE`` → appka oprávnění PROKAZATELNĚ nemá (data nechodí a nebudou),
  * ``NULL``  → ❔ nevíme: starší APK pole neposílá, nebo ho telefon zrovna
                neumí zjistit. ⛔ Dohled z NULL ⛔ NESMÍ udělat červenou.

⛔ ŽÁDNÁ ZDRAVOTNÍ DATA
----------------------
Jeden boolean příznak. ⛔ Žádné měření, ⛔ žádný identifikátor. Tabulka dál
nemá jediný ``Float`` sloupec (hlídá
``tests/test_patient_ops_2026_08.py::test_heartbeat_model_has_no_float_columns``).

IDEMPOTENCE
-----------
``upgrade`` sloupec nepřidává, pokud už existuje; ``downgrade`` ho nemaže,
pokud neexistuje.

ROLLBACK
--------
``downgrade`` sloupec zahodí. Ztratí se jen poslední známý stav oprávnění
(tep je přepisovaný řádek, ⛔ ne historie) — další tep ho zapíše znovu, pokud
ho kód zná; jinak dohled ukáže ❔ jako před 21. 9. 2026.

Revision ID: 0085
Revises: 0084
"""
from alembic import op
import sqlalchemy as sa

revision = "0085"
down_revision = "0084"
branch_labels = None
depends_on = None


TABLE = "device_monitor_heartbeats"
COLUMN = "hc_permissions_granted"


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
            nullable=True,
            comment=(
                "Ma appka opravneni k Health Connectu? TRUE/FALSE/NULL. "
                "NULL = NEVIME (starsi APK pole neposila) — NULL NENI FALSE. "
                "Bez opravneni data z Health Connectu nechodi."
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

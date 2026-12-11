"""0070 change_txid/change_seq — v2 change-feed jede na POŘADÍ ZÁPISU

PROČ
----
v2 change-feed (``/api/v1/sync/pull/v2``) se řadil podle ``(updated_at, id)``.
``updated_at`` plní ``func.now()`` = PostgreSQL ``transaction_timestamp()``,
tedy **razítko ZAČÁTKU transakce**, ne okamžiku zápisu. Důsledek je tichá
ztráta zdravotních dat:

1. mobil pošle dávkový push glykémií → DLOUHÁ transakce, razítko = její začátek,
2. mezitím serverový poller (Dexcom/Libre) zapíše řádek v KRÁTKÉ transakci
   a commitne dřív,
3. klient se zeptá feedu MEZI těmi commity → dostane poller-řádek a posune
   kurzor za jeho novější razítko,
4. dlouhá transakce commitne se STARŠÍM razítkem → její řádky zůstanou navždy
   „za kurzorem" a na zařízení se **už nikdy nedostanou**.

Dnes to maskují legacy okénkové pully se 48h překryvem. Severka (multi-user)
s nimi nepočítá → oprava musí být v samotném feedu.

CO MIGRACE DĚLÁ
---------------
Přidává do šesti synchronizovaných tabulek dvojici sloupců:

* ``change_txid`` = ``pg_current_xact_id()`` — 64bitové ID transakce (s epochou,
  takže se nikdy nepřetočí),
* ``change_seq``  = ``nextval('sync_change_seq')`` — jedna GLOBÁLNÍ sekvence
  = pořadí zápisu.

Plní je **trigger** ``sync_change_stamp`` (BEFORE INSERT OR UPDATE), takže se to
nedá obejít hromadným UPDATE, upsertem ani skriptem — a KAŽDÁ změna (včetně
soft-delete) posune řádek na konec feedu.

⚠️ Samotná sekvence problém NEŘEŠÍ: hodnota se přiděluje při INSERTu, ne při
COMMITu, takže „díra v pořadí" vznikne úplně stejně jako u času. Proto je
primární řadicí klíč ``change_txid`` a čtení feedu je hlídané vodoznakem
``pg_snapshot_xmin(pg_current_snapshot())`` — servírují se jen řádky transakcí,
které už doběhly. Důkaz je v ``repositories/change_feed_keyset.py``.

BACKFILL
--------
Historické řádky dostanou ``change_txid = 0`` a ``change_seq`` = pořadí podle
``(updated_at, id)``, tedy PŘESNĚ v pořadí, ve kterém je servíroval starý feed.
Díky tomu:

* se historie neztratí (bez hodnot by řádky z keyset dotazu vypadly),
* ``0`` je nižší než jakékoliv reálné ID transakce → celá historie je ve feedu
  před vším novým,
* jednorázový přepočet starého kurzoru na nový (``convert_time_position``)
  dostane u historických řádků přesně stejné pořadí jako mělo časové řazení.

Backfill BĚŽÍ PŘED vytvořením triggeru — jinak by trigger přepsal dosazované
hodnoty a celá historie by dostala jedno ID transakce (a tím i libovolné
pořadí).

ZPĚTNÁ KOMPATIBILITA
--------------------
Kurzor je pro klienta neprůhledný řetězec, který jen vrací zpátky. Server umí
přečíst starý (časový) i nový (sekvenční) tvar a při prvním pullu starý
jednorázově přepočte — bez ztráty a bez plného re-syncu historie. Detail:
``services/sync_service.py::pull_change_feed``. Mobil se nemění.

POZNÁMKY K PROVOZU
------------------
* Vyžaduje **PostgreSQL 13+** (``pg_current_xact_id``); produkce i CI běží 15.
* Migrace drží po dobu běhu ACCESS EXCLUSIVE zámek na šesti tabulkách (ALTER
  TABLE + UPDATE backfillu + CREATE INDEX). Na dnešních objemech jsou to
  jednotky sekund. Kdyby tabulka glykémií vyrostla do desítek milionů řádků,
  rozděl to na dvě migrace a index vytvoř ``CONCURRENTLY`` mimo transakci.
* ⚠️ POŘADÍ NASAZENÍ: nejdřív ``alembic upgrade``, pak restart aplikace
  (nový kód sloupce selectuje). Standardní pořadí z ``docs/DEPLOY-*``.
* SQL je záměrně DUPLICITNÍ s ``models/change_seq.py`` (testovací schéma se
  staví z ORM metadat, ne z migrací). Když měníš jedno, změň obojí.

Revision ID: 0070
Revises: 0069
Create Date: 2026-08-05
"""
from alembic import op
import sqlalchemy as sa

revision = "0070"
down_revision = "0069"
branch_labels = None
depends_on = None

# ``rescue_events`` tu ZÁMĚRNĚ nejsou: model je v téhle vlně mimo dosah
# (paralelní práce jiného agenta), takže by ORM schéma (testy) a produkční
# schéma přestaly sedět. Ten stream zatím jede na časovém kurzoru — kurzor umí
# obojí per-stream. Dodělání = přidat sem tabulku + mixin do modelu.
TABLES = (
    "glucose_readings",
    "insulin_doses",
    "meal_events",
    "blood_pressure_readings",
    "hba1c_readings",
    "weight_readings",
)

SEQUENCE_NAME = "sync_change_seq"
FUNCTION_NAME = "sync_change_stamp"

CREATE_FUNCTION_SQL = f"""
CREATE OR REPLACE FUNCTION {FUNCTION_NAME}() RETURNS trigger AS $$
BEGIN
    NEW.change_txid := pg_current_xact_id()::text::bigint;
    NEW.change_seq := nextval('{SEQUENCE_NAME}');
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
"""


def _trigger(table: str) -> str:
    return f"trg_{table}_change_stamp"


def _index(table: str) -> str:
    return f"ix_{table}_user_change_seq"


def upgrade() -> None:
    op.execute(f"CREATE SEQUENCE IF NOT EXISTS {SEQUENCE_NAME}")

    for table in TABLES:
        # 1) Sloupce zatím NULLABLE a BEZ defaultu = okamžitá operace bez
        #    přepisu tabulky (volatilní default při ADD COLUMN by ji přepsal).
        op.add_column(table, sa.Column("change_txid", sa.BigInteger(), nullable=True))
        op.add_column(table, sa.Column("change_seq", sa.BigInteger(), nullable=True))

        # 2) Backfill PŘED triggerem (jinak by ho trigger přepsal).
        #    Pořadí = přesně to, ve kterém řádky servíroval starý časový feed.
        op.execute(
            f"""
            UPDATE {table} AS t
               SET change_txid = 0,
                   change_seq = s.rn
              FROM (
                    SELECT id, row_number() OVER (ORDER BY updated_at, id) AS rn
                      FROM {table}
                   ) AS s
             WHERE t.id = s.id
               AND t.change_seq IS NULL
            """
        )

        # 3) Default = pojistka pro případ, že by řádek vznikl mimo trigger
        #    (a shoda s ORM `server_default` kvůli Alembic autogenerate).
        op.execute(
            f"ALTER TABLE {table} ALTER COLUMN change_txid "
            f"SET DEFAULT pg_current_xact_id()::text::bigint"
        )
        op.execute(
            f"ALTER TABLE {table} ALTER COLUMN change_seq "
            f"SET DEFAULT nextval('{SEQUENCE_NAME}')"
        )

        # 4) NOT NULL — NULL by z keyset dotazu tiše vypadl (= ztracený řádek).
        op.execute(f"ALTER TABLE {table} ALTER COLUMN change_txid SET NOT NULL")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN change_seq SET NOT NULL")

    # 5) Trigger na všechny tabulky (funkce je jedna společná).
    op.execute(CREATE_FUNCTION_SQL)
    for table in TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS {_trigger(table)} ON {table}")
        op.execute(
            f"CREATE TRIGGER {_trigger(table)} "
            f"BEFORE INSERT OR UPDATE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION {FUNCTION_NAME}()"
        )

    # 6) Index pro keyset paginaci feedu.
    for table in TABLES:
        op.create_index(
            _index(table), table, ["user_id", "change_txid", "change_seq"]
        )


def downgrade() -> None:
    for table in TABLES:
        op.drop_index(_index(table), table_name=table)
        op.execute(f"DROP TRIGGER IF EXISTS {_trigger(table)} ON {table}")
    op.execute(f"DROP FUNCTION IF EXISTS {FUNCTION_NAME}()")
    for table in TABLES:
        op.drop_column(table, "change_seq")
        op.drop_column(table, "change_txid")
    op.execute(f"DROP SEQUENCE IF EXISTS {SEQUENCE_NAME}")

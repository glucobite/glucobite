"""Monotónní pořadí zápisu pro v2 change-feed (kurzor „B", 2026-08-05).

PROČ TENHLE SOUBOR VZNIKL
-------------------------
v2 change-feed (``/api/v1/sync/pull/v2``) se do teď řadil podle
``(updated_at, id)``. ``updated_at`` plní ``func.now()``, což je v PostgreSQL
``transaction_timestamp()`` — **konstanta po celou dobu transakce**, ne okamžik
zápisu. Z toho plyne tichá ztráta dat:

1. mobil pošle dávkový push glykémií → DLOUHÁ transakce, razítko = její ZAČÁTEK,
2. mezitím serverový poller (Dexcom/Libre) zapíše řádek v KRÁTKÉ transakci
   a commitne dřív,
3. klient se zeptá feedu MEZI těmi commity → dostane poller-řádek a posune
   kurzor za jeho (novější) razítko,
4. dlouhá transakce commitne se STARŠÍM razítkem → její řádky jsou navždy „za
   kurzorem" a klient je **už nikdy nedostane**.

Dnes to tlumí legacy okénkové pully s 48h překryvem; severka (multi-user) s nimi
nepočítá.

CO S TÍM DĚLÁME
---------------
Každý synchronizovaný řádek nese DVOJICI ``(change_txid, change_seq)``:

* ``change_txid`` = ``pg_current_xact_id()`` (64bitové, nikdy se neopakující ID
  transakce),
* ``change_seq`` = ``nextval('sync_change_seq')`` — jedna GLOBÁLNÍ sekvence pro
  všechny synchronizované tabulky.

Obojí plní **trigger** ``sync_change_stamp`` (BEFORE INSERT OR UPDATE), takže se
to nedá obejít ani hromadným UPDATE, ani upsertem, ani skriptem — a při každé
změně (včetně soft-delete) se řádek posune na konec feedu.

⚠️ POZOR NA PAST: sekvence sama o sobě problém NEŘEŠÍ. Hodnota se přidělí při
INSERTu, ne při COMMITu — takže „díra v pořadí" (transakce s nižším číslem, která
commitne později) vznikne úplně stejně jako u času. Proto je **primární** řadicí
klíč ``change_txid`` a čtení feedu je hlídané vodoznakem
``pg_snapshot_xmin(pg_current_snapshot())``: servírují se jen řádky transakcí,
které už doběhly, a kurzor se tak NIKDY nedostane před běžící transakci. Detail
důkazu je v ``repositories/change_feed_keyset.py``.

Řazení = ``(change_txid, change_seq)``:
* mezi transakcemi rozhoduje ``change_txid`` (a ten je hlídaný vodoznakem),
* uvnitř jedné transakce ``change_seq`` (pořadí zápisu) — a protože transakce
  commitne atomicky, nemůže do ní po commitu přibýt další řádek.

KDE TO ŽIJE
-----------
* SQL (sekvence, funkce, triggery) je tady, aby ho dostal i ``create_all``
  v testech — testovací schéma se staví z ORM metadat, NE z migrací
  (``tests/conftest.py``). Kdyby trigger byl jen v migraci, testy by běžely na
  jiném schématu než produkce.
* Migrace ``0070`` obsahuje TOTOŽNÉ SQL (migrace zásadně neimportují modely —
  ty se v čase mění). Když měníš jedno, změň obojí.

RESCUE_EVENTS — DOJETO V 0071
----------------------------
``rescue_events`` z vlny 0070 vypadly (model byl vyhrazený paralelní práci) a
zůstaly na starém časovém kurzoru. **Migrace 0071 je doplnila** — sloupce,
backfill, trigger i index mají stejný tvar jako u ostatních šesti tabulek.
Kód feedu se přepnul sám (``supports_change_seq`` detekuje sloupce), takže
jediné, co bylo potřeba, je ``ChangeSeqMixin`` v modelu, řádek v
``CHANGE_SEQ_TABLES`` níž a rodičovská třída repozitáře.

⚠️ ``_UpdatedAtChangeRepository`` v ``repositories/sync_change_repo.py`` tím
zůstal bez uživatele. NEMAZAT ho: server pořád ČTE staré (v1, časové) kurzory
od klientů, které se jednorázově přepočítávají — a kdyby se někdy přidával nový
stream, projde stejnou cestou.
"""
from sqlalchemy import BigInteger, event, text
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.functions import FunctionElement

from models.base import Base

# Jedna globální sekvence pro VŠECHNY synchronizované tabulky.
# Proč globální a ne BIGSERIAL per tabulka:
#   * pořadí zápisu je pak porovnatelné i NAPŘÍČ tabulkami (diagnostika: „co se
#     zapsalo dřív, dávka nebo glykémie?"), aniž bychom to museli dopočítávat,
#   * jeden objekt = jedna trigger funkce = jedno místo, kde se to dá zkazit,
#   * ``nextval`` je netransakční a nebere zámky; při našem objemu (jednotky
#     tisíc zápisů denně) je souběh na jedné sekvenci neměřitelný.
# Díry v číslování (rollback, cache) jsou v pořádku — potřebujeme jen ROSTOUCÍ
# hodnoty, ne souvislé.
SEQUENCE_NAME = "sync_change_seq"
TRIGGER_FUNCTION_NAME = "sync_change_stamp"

# Tabulky, které jedou na sekvenčním kurzoru. Seznam je zároveň zdroj pravdy
# pro DDL v testech (viz háky `_install_change_seq_*` dole).
CHANGE_SEQ_TABLES = (
    "glucose_readings",
    "insulin_doses",
    "meal_events",
    "blood_pressure_readings",
    "hba1c_readings",
    "weight_readings",
    # Doplněno migrací 0071 (0070 tuhle tabulku vynechala — viz docstring).
    "rescue_events",
)

CREATE_SEQUENCE_SQL = f"CREATE SEQUENCE IF NOT EXISTS {SEQUENCE_NAME}"
DROP_SEQUENCE_SQL = f"DROP SEQUENCE IF EXISTS {SEQUENCE_NAME}"

# ``pg_current_xact_id()`` (PG13+) vrací xid8 — 64bitové ID transakce VČETNĚ
# epochy, takže se na rozdíl od 32bitového ``xid`` nikdy nepřetočí. Cast přes
# text je jediný portable způsob, jak z xid8 udělat bigint (přímý cast v PG
# není). Držíme bigint, ať se to dá bez ceremonií porovnávat ze SQLAlchemy.
CREATE_FUNCTION_SQL = f"""
CREATE OR REPLACE FUNCTION {TRIGGER_FUNCTION_NAME}() RETURNS trigger AS $$
BEGIN
    NEW.change_txid := pg_current_xact_id()::text::bigint;
    NEW.change_seq := nextval('{SEQUENCE_NAME}');
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
"""
DROP_FUNCTION_SQL = f"DROP FUNCTION IF EXISTS {TRIGGER_FUNCTION_NAME}()"


def trigger_name(table: str) -> str:
    """Jméno triggeru pro danou tabulku (stejné v migraci i v create_all)."""
    return f"trg_{table}_change_stamp"


def create_trigger_sql(table: str) -> str:
    return (
        f"CREATE TRIGGER {trigger_name(table)} "
        f"BEFORE INSERT OR UPDATE ON {table} "
        f"FOR EACH ROW EXECUTE FUNCTION {TRIGGER_FUNCTION_NAME}()"
    )


def drop_trigger_sql(table: str) -> str:
    return f"DROP TRIGGER IF EXISTS {trigger_name(table)} ON {table}"


def change_seq_index_name(table: str) -> str:
    """Index pro keyset paginaci feedu: (user_id, change_txid, change_seq)."""
    return f"ix_{table}_user_change_seq"


# DEFAULT sloupců musí být dialektově podmíněný: pár testů si staví schéma nad
# SQLite (``tests/test_meal_delete_carb_snapshot_2026_07.py`` a spol.), kde
# ``pg_current_xact_id()`` ani ``nextval`` neexistují a CREATE TABLE by spadl.
# Na SQLite dosadíme 0 — ty testy feed vůbec nečtou; na PostgreSQL (jediné
# produkční prostředí) platí skutečný default a nad ním ještě trigger.
class _ChangeTxidDefault(FunctionElement):
    name = "change_txid_default"
    inherit_cache = True


class _ChangeSeqDefault(FunctionElement):
    name = "change_seq_default"
    inherit_cache = True


@compiles(_ChangeTxidDefault)
def _change_txid_default(element, compiler, **kw) -> str:
    return "0"


@compiles(_ChangeTxidDefault, "postgresql")
def _change_txid_default_pg(element, compiler, **kw) -> str:
    return "pg_current_xact_id()::text::bigint"


@compiles(_ChangeSeqDefault)
def _change_seq_default(element, compiler, **kw) -> str:
    return "0"


@compiles(_ChangeSeqDefault, "postgresql")
def _change_seq_default_pg(element, compiler, **kw) -> str:
    return f"nextval('{SEQUENCE_NAME}')"


class ChangeSeqMixin:
    """Dva sloupce, které dělají z tabulky součást v2 change-feedu.

    Hodnoty plní trigger; aplikace je NIKDY nenastavuje (a nesmí — jinak by si
    klient mohl vyrobit řádek „mimo pořadí"). ``server_default`` je pojistka pro
    okno mezi migrací a vytvořením triggeru a pro shodu s Alembic autogenerate.
    """

    # Primární řadicí klíč feedu. Hlídaný vodoznakem xmin (viz
    # repositories/change_feed_keyset.py) — TOHLE zavírá díru mezi INSERT
    # a COMMIT, samotná sekvence by ji nechala otevřenou.
    change_txid: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        server_default=_ChangeTxidDefault(),
    )
    # Sekundární klíč = pořadí zápisu uvnitř jedné transakce. Bez něj by se
    # v rámci jedné transakce nedala odlišit editace už odeslaného řádku.
    change_seq: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        server_default=_ChangeSeqDefault(),
    )


# ── DDL pro create_all (testy) ───────────────────────────────────────────────
# Testovací schéma se staví z ORM metadat. Bez těchhle háků by v testech
# neexistovala sekvence (→ CREATE TABLE spadne na chybějícím defaultu) ani
# trigger (→ UPDATE by neposunul řádek ve feedu a tombstone by neprošel).

def _install_change_seq_prereqs(target, connection, **kw) -> None:
    """before_create: sekvence musí existovat DŘÍV než DEFAULT, který ji volá."""
    if connection.dialect.name != "postgresql":
        return
    tables = {t.name for t in kw.get("tables", []) or []}
    if not tables & set(CHANGE_SEQ_TABLES):
        return
    connection.execute(text(CREATE_SEQUENCE_SQL))


def _install_change_seq_triggers(target, connection, **kw) -> None:
    """after_create: trigger na každou právě vytvořenou synchronizovanou tabulku."""
    if connection.dialect.name != "postgresql":
        return
    created = {t.name for t in kw.get("tables", []) or []}
    relevant = [t for t in CHANGE_SEQ_TABLES if t in created]
    if not relevant:
        return
    connection.execute(text(CREATE_FUNCTION_SQL))
    for table in relevant:
        connection.execute(text(drop_trigger_sql(table)))
        connection.execute(text(create_trigger_sql(table)))


event.listen(Base.metadata, "before_create", _install_change_seq_prereqs)
event.listen(Base.metadata, "after_create", _install_change_seq_triggers)

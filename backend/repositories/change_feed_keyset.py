"""Keyset paginace v2 change-feedu podle POŘADÍ ZÁPISU (ne podle času).

Jediné místo, kde žije SQL pro čtení change-feedu. Používají ho všechny
repozitáře streamů (glukóza, inzulín, jídla, tlak, HbA1c, váha), aby se logika
nedala rozejít v šesti kopiích.

────────────────────────────────────────────────────────────────────────────
PROČ NE ČAS: ``updated_at`` = ``transaction_timestamp()`` = razítko ZAČÁTKU
transakce. Dlouhá transakce commitne po krátké, ale se starším razítkem →
kurzor ji přeskočí a klient její řádky **nikdy** nedostane. (Popis celého
scénáře je v ``models/change_seq.py``.)

PROČ NESTAČÍ SAMOTNÁ SEKVENCE: ``nextval`` se přidělí při INSERTu, ne při
COMMITu. Stejná díra:

    T1 (dlouhá):  INSERT seq=100 ......................... COMMIT
    T2 (krátká):        INSERT seq=101 ... COMMIT
    čtenář:                            ^ vidí 101, kurzor → 101
                                                            ^ 100 už nikdy

JAK JE DÍRA ZAVŘENÁ — VODOZNAK xmin
-----------------------------------
Řadíme podle ``(change_txid, change_seq)``, kde ``change_txid`` je 64bitové ID
transakce (``pg_current_xact_id()``), a při KAŽDÉM čtení si vezmeme vodoznak::

    xmin = pg_snapshot_xmin(pg_current_snapshot())

``xmin`` je nejnižší ID transakce, která je právě rozepsaná (nebo příští volné
ID, když neběží žádná). Servírují se **jen řádky s ``change_txid < xmin``**.

Důkaz, že se nic neztratí:

* každý řádek, který se objeví AŽ POTOM, zapsala transakce, která v okamžiku
  čtení buď běžela (její ID ≥ ``xmin``), nebo teprve začne (ID je ještě vyšší);
* kurzor se posune nejvýš na ``change_txid`` posledního servírovaného řádku,
  a ten je < ``xmin``;
* tedy ``pozice kurzoru < xmin ≤ ID každé budoucí transakce`` → budoucí řádek
  je VŽDY až za kurzorem. Díra nemůže vzniknout.

Uvnitř jedné transakce rozhoduje ``change_seq`` (pořadí zápisu). To je bezpečné:
transakce commitne atomicky, takže po commitu už do ní žádný řádek nepřibude —
a řádky s ``change_txid < xmin`` patří transakcím, které jsou dávno dořešené.

Cena: feed „zdržuje" o délku nejdéle běžící zápisové transakce (typicky
milisekundy až vteřiny). Řádek se neztratí, jen dorazí v dalším pullu.
⚠️ Zaseknutá transakce (``idle in transaction``) tedy feed pozastaví. To je
záměrná volba: raději o pár vteřin starší data než tiše chybějící data. Takové
spojení už dnes blokuje i VACUUM, takže patří do monitoringu tak jako tak.

VÝJIMKA „VLASTNÍ TRANSAKCE"
---------------------------
Když čtenář zapisuje ve STEJNÉ transakci (přesně to dělají testy: fixtura ``db``
i request klienta sdílí jedno spojení), jeho vlastní řádky mají
``change_txid ≥ xmin`` (vlastní transakce je taky „běžící") a vodoznak by je
odfiltroval → feed by v testech nevracel nic. Proto se do brány přidává
``OR change_txid = pg_current_xact_id_if_assigned()``: co jsem zapsal já sám,
vidím. V produkci je pull čistě čtecí → funkce vrací NULL a podmínka je no-op.
"""
from datetime import datetime, timedelta
from typing import NamedTuple, Optional

from sqlalchemy import and_, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from utils.logging import get_logger

logger = get_logger(__name__)

# Horní mez bigintu — používá se jako „nekonečno" při ořezu pozice na vodoznak.
MAX_BIGINT = 9223372036854775807

# Jednorázové HOJIVÉ OKNO při přechodu z časového kurzoru na sekvenční.
# Stejných 48 h, s jakými pracují legacy okénkové pully — díky tomu se při
# updatu poprvé dotáhnou i řádky, které stará (časová) logika už stihla
# přeskočit. Platí se za to jedním překryvem řádově stovek řádků, JEDNOU
# za zařízení. Klient je aplikuje idempotentně (upsert podle server id).
LEGACY_CURSOR_HEAL_WINDOW_HOURS = 48


class ChangeWatermark(NamedTuple):
    """Bezpečnostní vodoznak jednoho čtení feedu.

    * ``xmin`` — nejnižší ID rozepsané transakce; servírujeme jen pod ním.
      ``None`` = vodoznak se nepodařilo přečíst (fail-open, viz níž).
    * ``own_txid`` — ID vlastní transakce, pokud už zapisovala (jinak ``None``).
    """

    xmin: Optional[int]
    own_txid: Optional[int]


_WATERMARK_SQL = text(
    "SELECT pg_snapshot_xmin(pg_current_snapshot())::text::bigint AS xmin, "
    "pg_current_xact_id_if_assigned()::text::bigint AS own_txid"
)


async def read_change_watermark(db: AsyncSession) -> ChangeWatermark:
    """Přečte vodoznak. Volá se JEDNOU za pull, výsledek platí pro všechny streamy.

    Použít starší (nižší) vodoznak je vždy bezpečné — jen se servíruje míň.

    Fail-open: kdyby funkce v DB nebyla (PostgreSQL < 13), vrátíme ``None`` →
    feed jede bez brány, tedy přesně na té úrovni rizika jako před touhle
    změnou, ale pořád v pořadí zápisu. Sync se kvůli tomu nezastaví; do logu
    jde ERROR, protože je to stav, který se má opravit (a v CI i produkci
    běží PG 15).
    """
    try:
        row = (await db.execute(_WATERMARK_SQL)).first()
    except Exception:  # pragma: no cover — na PG13+ nenastane
        logger.error(
            "sync_change_feed: vodoznak xmin se nepodařilo přečíst — feed jede "
            "BEZ ochrany proti nezkommitovaným zápisům (vyžaduje PostgreSQL 13+)",
            exc_info=True,
        )
        return ChangeWatermark(None, None)
    if row is None:  # pragma: no cover — SELECT bez FROM vždy vrátí řádek
        return ChangeWatermark(None, None)
    xmin = int(row[0]) if row[0] is not None else None
    own = int(row[1]) if row[1] is not None else None
    return ChangeWatermark(xmin, own)


def supports_change_seq(model) -> bool:
    """Má model sekvenční sloupce?

    Od migrace 0071 je odpověď u všech synchronizovaných streamů „ano"
    (``rescue_events`` dojely jako poslední). Detekce zůstává: je to jediné
    místo, kde se pozná stream, kterému by v budoucnu migrace ještě neproběhla.
    """
    return hasattr(model, "change_txid") and hasattr(model, "change_seq")


def _watermark_gate(model, watermark: Optional[ChangeWatermark]):
    """WHERE podmínka „tenhle řádek je bezpečné servírovat"."""
    if watermark is None or watermark.xmin is None:
        return None
    gate = model.change_txid < watermark.xmin
    if watermark.own_txid is not None:
        # Co zapsala moje vlastní transakce, vidím (testy sdílí spojení).
        gate = or_(gate, model.change_txid == watermark.own_txid)
    return gate


def _keyset_after(model, after_change_txid: Optional[int], after_change_seq: int):
    """WHERE podmínka „řádek je za kurzorem" nad ``(change_txid, change_seq)``."""
    if after_change_txid is None:
        return None
    return or_(
        model.change_txid > after_change_txid,
        and_(
            model.change_txid == after_change_txid,
            model.change_seq > after_change_seq,
        ),
    )


async def list_changes_by_seq(
    db: AsyncSession,
    model,
    user_id: int,
    *,
    after_change_txid: Optional[int] = None,
    after_change_seq: int = 0,
    limit: int = 501,
    watermark: Optional[ChangeWatermark] = None,
) -> list:
    """Stránka change-feedu jednoho streamu, včetně tombstonů, jen pro daného uživatele.

    Řazení ``(change_txid, change_seq)`` = pořadí zápisu; ``user_id`` filtr = K2
    izolace účtů; tombstony (is_deleted / deleted_at) se ZÁMĚRNĚ nefiltrují —
    bez nich by se smazaný záznam na druhém zařízení nikdy nesmazal.
    """
    query = select(model).where(model.user_id == user_id)
    keyset = _keyset_after(model, after_change_txid, after_change_seq)
    if keyset is not None:
        query = query.where(keyset)
    gate = _watermark_gate(model, watermark)
    if gate is not None:
        query = query.where(gate)
    query = query.order_by(model.change_txid.asc(), model.change_seq.asc()).limit(limit)
    result = await db.execute(query)
    return list(result.scalars().all())


async def convert_time_position(
    db: AsyncSession,
    model,
    user_id: int,
    *,
    after_updated_at: datetime,
    watermark: Optional[ChangeWatermark] = None,
) -> tuple:
    """Přepočte STARÝ časový kurzor na sekvenční pozici. Jednorázově, per zařízení.

    Vrací ``(change_txid, change_seq)``, případně ``(None, 0)`` = od začátku
    (jen když uživatel v téhle tabulce nemá jediný řádek).

    Postup a proč zrovna takhle:

    1. Vezmeme HOJIVÉ OKNO ``updated_at > kurzor − 48 h``. Všechno, co klient
       ještě nedostal, tam nutně spadá (nedoručené řádky mají ``updated_at``
       novější než kurzor), a navíc se tím poprvé dotáhnou i řádky, které stará
       časová logika stihla přeskočit.
    2. Najdeme NEJNIŽŠÍ pozici ``(txid, seq)`` v tom okně a vrátíme pozici
       těsně pod ní (``seq − 1``). Tím je zaručeno, že se za kurzor nedostane
       ani jeden řádek z okna → nic se neztratí.
    3. Když v okně nic není (klient je plně synchronizovaný), vrátíme
       NEJVYŠŠÍ pozici uživatele → neposílá se nic navíc a hlavně NEDOJDE
       k plnému re-syncu historie.
    4. Nakonec pozici ořízneme na vodoznak: kdyby vyšla nad ``xmin``, mohla by
       ji podběhnout právě běžící transakce. Ořez ``(xmin − 1, ∞)`` je vždy
       bezpečný — leží pod každou budoucí transakcí a zároveň pod celým oknem
       z kroku 2 (to mělo txid ≥ xmin, jinak by se ořez neaplikoval).
    """
    cut = after_updated_at - timedelta(hours=LEGACY_CURSOR_HEAL_WINDOW_HOURS)
    pending = (
        await db.execute(
            select(model.change_txid, model.change_seq)
            .where(model.user_id == user_id, model.updated_at > cut)
            .order_by(model.change_txid.asc(), model.change_seq.asc())
            .limit(1)
        )
    ).first()

    if pending is not None:
        position = (int(pending[0]), int(pending[1]) - 1)
    else:
        head = (
            await db.execute(
                select(model.change_txid, model.change_seq)
                .where(model.user_id == user_id)
                .order_by(model.change_txid.desc(), model.change_seq.desc())
                .limit(1)
            )
        ).first()
        if head is None:
            return (None, 0)  # uživatel tu nemá nic → není co přeskočit
        position = (int(head[0]), int(head[1]))

    return clamp_position_to_watermark(position, watermark)


def clamp_position_to_watermark(
    position: tuple, watermark: Optional[ChangeWatermark]
) -> tuple:
    """Nikdy nenech kurzor vylézt nad vodoznak (jinak ho podběhne běžící transakce)."""
    if watermark is None or watermark.xmin is None:
        return position
    txid, seq = position
    if txid is None or txid < watermark.xmin:
        return position
    if watermark.own_txid is not None and txid == watermark.own_txid:
        # Vlastní zápisy vidím → smím za ně i posunout kurzor (viz docstring
        # modulu; týká se jen testů, kde čtenář a zapisovatel sdílí transakci).
        return position
    return (watermark.xmin - 1, MAX_BIGINT)

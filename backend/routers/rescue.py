"""
M193 — Rescue Events: léčba hypoglykémie.
M257b — PATCH + DELETE endpointy pro editaci.
2026-08-05 (migrace 0071) — GRAMOVÁ doména + katalog „Čím léčím hypoglykémii".

POST   /api/v1/rescue/log              — zaznamenat léčbu hypo
GET    /api/v1/rescue/list             — seznam rescue eventů pro dané období
PATCH  /api/v1/rescue/{id}             — upravit rescue event (M257b)
DELETE /api/v1/rescue/{id}             — smazat rescue event (M257b)
GET    /api/v1/rescue/items            — katalog uživatele + předvyplněné návrhy
PUT    /api/v1/rescue/items            — upsert katalogu (idempotentně dle item_key)
DELETE /api/v1/rescue/items/{item_key} — soft delete položky katalogu

DOMÉNA STOJÍ NA GRAMECH
-----------------------
``carbs_grams`` je jediná veličina, ze které se cokoliv počítá. ``unit_type``
zůstává POPISKEM („kostky", „tableta", „100 ml"). Rozbor + konverzní faktory:
``services/rescue_carbs.py``.

⚠️ NIC Z TOHOTO ROUTERU NEVSTUPUJE DO VÝPOČTU DÁVKY. Bolus kalkulačka je
klinické jádro projektu.

ZÁZNAM MUSÍ JÍT ULOŽIT I „JEN TAK"
----------------------------------
Člověk v hypoglykémii má sníženou schopnost soustředit se. Proto jsou v
``/log`` **všechna** pole volitelná: prázdné tělo uloží platnou událost
s časem „teď" a uživatel ji doplní později. Ze stejného důvodu tenhle router
u vstupů z klienta **fail-open** (ořízne / nahradí neznámou hodnotu) místo
422 — ztratit záznam léčby hypoglykémie je horší než uložit ho neúplný.
Jediné, co se nikdy nedomýšlí, je GRAMÁŽ: když ji nemáme, zůstane prázdná.

Párování s hypo: kontrola CGM < 3.9 v okně [ts-3h, ts+30min] při uložení.
"""
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import AwareDatetime, BaseModel, Field, field_validator

# NaN/Infinity guard (2026-08-28) — viz schemas/base.py
from schemas.base import FiniteFloatModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.glucose_reading import GlucoseReading
from models.rescue_event import RescueEvent
from models.rescue_item import UserRescueItem
from routers.auth import get_current_user
from services.rescue_carbs import (
    CARB_TYPE_OTHER,
    CARBS_SOURCE_DECLARED,
    CARBS_SOURCE_ESTIMATED,
    DEFAULT_RESCUE_ITEMS,
    LEGACY_UNIT_TYPES,
    is_estimate,
    legacy_carb_type,
    legacy_grams,
    normalize_carb_type,
    resolve_carbs_grams,
)
from utils.logging import get_logger
from utils.text import sanitize_text

logger = get_logger(__name__)

router = APIRouter(prefix="/rescue", tags=["rescue"])


def _po_zmene_zachrany(user_id: int, casy: list) -> None:
    """⭐ CL-NEW-02 (N1, Q-A2 A, 28. 9. 2026): PO commitu léčby hypa naplánuje
    přepočet ISF (úzké okno) + přestavbu jídel v okně léčby na POZADÍ
    (``recalc_invalidation.naplanuj_po_zmene_zachrany``). Předává se starý
    i nový čas. ⛔ Nikdy nevyhodí a na nic nečeká — uložení léčby hypa
    (a alarmová cesta) se tím nemění ani nezdrží (DK10 / Q13 A)."""
    try:
        from services import recalc_invalidation  # modul ⇒ jde podvrhnout v testu

        recalc_invalidation.naplanuj_po_zmene_zachrany(user_id, casy)
    except Exception as exc:  # noqa: BLE001
        logger.warning("rescue.recalc_schedule_failed", user_id=user_id,
                       error=str(exc)[:200])

# Historické pseudojednotky. ZŮSTÁVAJÍ platné navěky — staré APK je posílá dál
# a staré řádky se nepřepisují. Nově se ale `unit_type` NEVALIDUJE proti
# whitelistu: nese popisek katalogové položky („tableta", „100 ml"), který si
# uživatel pojmenoval sám.
VALID_UNIT_TYPES = set(LEGACY_UNIT_TYPES)

# Sloupec `unit_type` je String(20). Delší popisek OŘÍZNEME, neodmítáme —
# viz „fail-open" v docstringu modulu.
UNIT_TYPE_MAX_LEN = 20

# Strop na jeden PUT katalogu (reálně má uživatel 3–8 položek).
MAX_RESCUE_ITEMS_PER_REQUEST = 50

# M20 (V4-F1): délka sloupce `rescue_events.idempotency_key` (migrace 0091).
IDEMPOTENCY_KEY_MAX_LEN = 100


def _clean_unit_type(value: Optional[str]) -> Optional[str]:
    """Očisti popisek jednotky: strhni HTML, ořízni na délku sloupce.

    ⚠️ Dřív tu byl whitelist {kostky, lzicky}, což popisek nepřímo chránilo.
    Teď je volný, takže sanitizace je POVINNÁ — hodnota se propisuje do
    HTML reportu (``routers/report_html.py`` ji navíc ještě escapuje; obrana
    do hloubky, protože report čte i řádky uložené jinou cestou).
    """
    if value is None:
        return None
    cleaned = sanitize_text(value)
    if not cleaned:
        return None
    return cleaned[:UNIT_TYPE_MAX_LEN]


# ═══════════════════════════════════════════════════════════════════════════
# Katalog „Čím léčím hypoglykémii"
# ═══════════════════════════════════════════════════════════════════════════


class RescueItemIn(FiniteFloatModel):
    item_key: str = Field(..., min_length=1, max_length=64)
    name: str = Field("", max_length=80)
    unit_label: str = Field("ks", max_length=20)
    # None = uživatel gramáž zatím nezná. Povolené — položka se pak nedá použít
    # k dopočtu gramů a appka si o hodnotu řekne. Lepší než vymyšlené číslo.
    grams_per_unit: Optional[float] = Field(None, gt=0, le=500)
    carb_type: str = Field(CARB_TYPE_OTHER, max_length=12)
    grams_verified: bool = False
    is_default: bool = False
    sort_order: int = Field(0, ge=0, le=999)
    note: Optional[str] = Field(None, max_length=200)

    @field_validator("carb_type")
    @classmethod
    def _norm_carb_type(cls, v: str) -> str:
        # Neznámý typ → 'other', ne 422. Kdyby novější APK poslalo typ, který
        # server nezná, nesmí to shodit uložení CELÉHO katalogu.
        return normalize_carb_type(v) or CARB_TYPE_OTHER


class RescueItemsPut(BaseModel):
    items: List[RescueItemIn] = Field(..., max_length=MAX_RESCUE_ITEMS_PER_REQUEST)


class RescueItemResponse(BaseModel):
    item_key: str
    name: str
    unit_label: str
    grams_per_unit: Optional[float] = None
    carb_type: str
    grams_verified: bool
    is_default: bool
    sort_order: int
    note: Optional[str] = None
    updated_at: Optional[datetime] = None


class RescueItemSuggestion(BaseModel):
    """Předvyplněný návrh. NENÍ to uložená položka — vzniká až uložením.

    ``grams_per_unit=None`` znamená **povinný vstup uživatele**: u té položky
    nemáme doložitelnou gramáž a hádat ji u léčby hypoglykémie se nesmí.
    ``grams_verified`` je u všech návrhů ``False`` → appka musí zobrazit
    „ověřte na obalu", i když je hodnota předvyplněná.
    """

    key: str
    name: str
    unit_label: str
    carb_type: str
    grams_per_unit: Optional[float] = None
    grams_verified: bool = False
    note: Optional[str] = None


class RescueItemsResponse(BaseModel):
    items: List[RescueItemResponse]
    suggestions: List[RescueItemSuggestion]


def _item_to_response(row: UserRescueItem) -> RescueItemResponse:
    return RescueItemResponse(
        item_key=row.item_key,
        name=row.name or "",
        unit_label=row.unit_label or "ks",
        grams_per_unit=row.grams_per_unit,
        carb_type=row.carb_type or CARB_TYPE_OTHER,
        grams_verified=bool(row.grams_verified),
        is_default=bool(row.is_default),
        sort_order=int(row.sort_order or 0),
        note=row.note,
        updated_at=row.updated_at,
    )


_SUGGESTIONS = [RescueItemSuggestion(**d) for d in DEFAULT_RESCUE_ITEMS]


@router.get(
    "/items",
    response_model=RescueItemsResponse,
    summary="Katalog „Čím léčím hypoglykémii“ — položky uživatele + návrhy",
    description=(
        "Vrací uložené položky uživatele a vedle nich PŘEDVYPLNĚNÉ NÁVRHY. "
        "Návrhy se do DB neseedují — řádek vznikne, až si položku uživatel "
        "uloží. Návrh s `grams_per_unit=null` vyžaduje, aby gramáž doplnil "
        "uživatel; `grams_verified=false` znamená ‚ověřte na obalu'."
    ),
)
async def list_rescue_items(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> RescueItemsResponse:
    result = await db.execute(
        select(UserRescueItem)
        .where(
            UserRescueItem.user_id == current_user.id,
            UserRescueItem.is_deleted.is_(False),
        )
        .order_by(UserRescueItem.sort_order, UserRescueItem.item_key)
    )
    return RescueItemsResponse(
        items=[_item_to_response(r) for r in result.scalars().all()],
        suggestions=_SUGGESTIONS,
    )


@router.put(
    "/items",
    response_model=List[RescueItemResponse],
    summary="Katalog — upsert sady (idempotentně dle item_key)",
    description=(
        "Upsert. Položka, která v těle CHYBÍ, se NEMAŽE (mazání jen explicitním "
        "DELETE) — zkrácený seznam po nedokončené obnově nesmí smazat gramáže, "
        "které si uživatel opsal z obalů. Výchozí položka je nejvýš jedna."
    ),
)
async def upsert_rescue_items(
    body: RescueItemsPut,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> List[RescueItemResponse]:
    if not body.items:
        return []

    existing = (
        await db.execute(
            select(UserRescueItem).where(UserRescueItem.user_id == current_user.id)
        )
    ).scalars().all()
    by_key = {r.item_key: r for r in existing}

    now = datetime.now(timezone.utc)
    # Klient smí poslat víc výchozích (překlep / souběh dvou zařízení). Bereme
    # POSLEDNÍ v pořadí a ostatní zhasneme. Odmítnout požadavek 422 by
    # znamenalo, že uživatel přijde o uložení celého katalogu.
    incoming_default = None
    for item in body.items:
        if item.is_default:
            incoming_default = item.item_key

    touched: list[UserRescueItem] = []
    for item in body.items:
        row = by_key.get(item.item_key)
        if row is None:
            row = UserRescueItem(user_id=current_user.id, item_key=item.item_key)
            db.add(row)
            by_key[item.item_key] = row
        row.name = sanitize_text(item.name)[:80] if item.name else ""
        row.unit_label = _clean_unit_type(item.unit_label) or "ks"
        row.grams_per_unit = item.grams_per_unit
        row.carb_type = item.carb_type
        row.grams_verified = item.grams_verified
        row.is_default = item.item_key == incoming_default
        row.sort_order = item.sort_order
        row.note = sanitize_text(item.note)[:200] if item.note else None
        row.is_deleted = False
        row.updated_at = now
        touched.append(row)

    if incoming_default is not None:
        # „Výchozí je jen jedna" hlídá server, ne DB (viz model). Zhasni ji
        # i u položek, které v těle vůbec nepřišly.
        for row in existing:
            if row.item_key != incoming_default and row.is_default:
                row.is_default = False
                row.updated_at = now

    await db.commit()
    for row in touched:
        await db.refresh(row)

    logger.info(
        "rescue.items.upserted", user_id=current_user.id, count=len(touched)
    )
    return [_item_to_response(r) for r in touched]


@router.delete(
    "/items/{item_key}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Katalog — soft delete položky",
)
async def delete_rescue_item(
    item_key: str = Path(..., min_length=1, max_length=64),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> None:
    """Soft delete. Historické záznamy léčby se NEMĚNÍ — mají vlastní snapshot
    gramáže i typu cukru (viz models/rescue_event.py). Cizí/neexistující klíč
    = no-op 204 (tenant izolace přes user_id v predikátu)."""
    row = (
        await db.execute(
            select(UserRescueItem).where(
                UserRescueItem.user_id == current_user.id,
                UserRescueItem.item_key == item_key,
            )
        )
    ).scalar_one_or_none()
    if row is None or row.is_deleted:
        return
    row.is_deleted = True
    row.is_default = False
    row.updated_at = datetime.now(timezone.utc)
    await db.commit()
    logger.info("rescue.items.deleted", user_id=current_user.id, item_key=item_key)


# ═══════════════════════════════════════════════════════════════════════════
# Záznam léčby
# ═══════════════════════════════════════════════════════════════════════════


class RescueLogRequest(FiniteFloatModel):
    """Všechna pole volitelná — viz „záznam musí jít uložit i jen tak"."""

    timestamp: Optional[AwareDatetime] = None  # default = now()
    # Katalogová položka („dvě klepnutí": výchozí položka + počet kusů).
    item_key: Optional[str] = Field(None, max_length=64)
    # POČET KUSŮ. U starých klientů = pseudojednotky (kostky/lžičky).
    amount: Optional[float] = Field(None, ge=0.0, le=100.0)
    # Popisek jednotky. Legacy „kostky"/„lzicky", nebo `unit_label` položky.
    unit_type: Optional[str] = Field(None, max_length=100)
    # Gramy PŘÍMO od uživatele (opsal z obalu / zná je) → nejvyšší důvěra.
    carbs_grams: Optional[float] = Field(None, ge=0.0, le=999.0)
    carb_type: Optional[str] = Field(None, max_length=12)
    note: Optional[str] = Field(None, max_length=200)
    # M20 (V4-F1): identita události od klienta (mobil: stabilní klíč lokálního
    # řádku). Opakovaný POST se stejným klíčem vrátí PŮVODNÍ záznam. Stará APK
    # ho neposílá ⇒ None ⇒ chování jako dřív (každý POST = nový záznam).
    # ⚠️ Fail-open (viz docstring modulu): prázdný nebo příliš dlouhý klíč
    # ⛔ neodmítá záznam léčby hypa — jen se nepoužije.
    idempotency_key: Optional[str] = None

    @field_validator("idempotency_key", mode="before")
    @classmethod
    def _norm_idempotency_key(cls, v):
        if not isinstance(v, str):
            return None
        v = v.strip()
        if not v or len(v) > IDEMPOTENCY_KEY_MAX_LEN:
            return None
        return v


class RescueResponse(BaseModel):
    id: int
    timestamp: str
    unit_type: Optional[str]
    amount: Optional[float]
    # Gramová doména (0071). `carbs_is_estimate` je ODVOZENÉ — klient ani report
    # si nesmí sám vykládat, které `carbs_source` znamená odhad.
    carbs_grams: Optional[float] = None
    carbs_source: Optional[str] = None
    carbs_is_estimate: bool = True
    carb_type: Optional[str] = None
    rescue_item_key: Optional[str] = None
    note: Optional[str] = None
    hypo_event_id: Optional[int] = None
    paired: bool = False
    # M20 (V4-F1): klíč, se kterým záznam vznikl (mobil podle něj páruje pull
    # se svým lokálním řádkem, když odpověď na POST nedostal).
    idempotency_key: Optional[str] = None
    # M20: True = tento POST nic nezaložil, vrací se DŘÍVE uložený záznam se
    # stejným klíčem (jeho stav, ⛔ ne tělo tohoto požadavku). Mobil pak rozdíl
    # (např. mezitím doplněnou poznámku) dorovná PATCHem.
    idempotent_replay: bool = False
    # V4-OPRAVY (revize V4, nález 3): replay SOFT-SMAZANÉHO záznamu (POST
    # uložen, odpověď ztracena, pak smazáno na webu) ⇒ ``True``. Mobil pak
    # lokální řádek ukončí jako „smazaný na serveru" (jako tombstone z feedu)
    # místo PATCHe, který by na smazaný záznam dostával 404 navždy.
    # Aditivní pole: stará APK ho ignoruje (a klíč stejně neposílá).
    is_deleted: bool = False


class RescueListItem(RescueResponse):
    """Stejný tvar jako RescueResponse (dřív dvě identické třídy)."""


async def _find_hypo_pairing(
    db: AsyncSession, user_id: int, rescue_ts: datetime
) -> Optional[int]:
    """Detect if a hypo event existed near rescue_ts.

    Checks for CGM < 3.9 mmol/L in window [rescue_ts - 3h, rescue_ts + 30min].
    Returns 1 (paired flag) if found, None otherwise.
    Pozn.: hypo_event_id ukládáme jako logický příznak párování (1 = spárováno),
    ne jako FK — hypo_eventy nejsou uloženy v DB jako samostatné záznamy.
    """
    window_start = rescue_ts - timedelta(hours=3)
    window_end = rescue_ts + timedelta(minutes=30)

    r = await db.execute(
        select(GlucoseReading.value)
        .where(
            GlucoseReading.user_id == user_id,
            # ⭐ B11-F / K-U3-2 (majitel 3. 11. 2026): smazaná (chybná) ruční
            # hodnota ⛔ nesmí léčbu „spárovat s hypem“. Jinak beze změny
            # (i nesmazaný glukometr páruje dál).
            GlucoseReading.is_deleted.is_(False),
            GlucoseReading.timestamp >= window_start,
            GlucoseReading.timestamp <= window_end,
            GlucoseReading.value < 3.9,
        )
        .limit(1)
    )
    row = r.scalar()
    return 1 if row is not None else None


async def _load_item(
    db: AsyncSession, user_id: int, item_key: Optional[str]
) -> Optional[UserRescueItem]:
    """Katalogová položka uživatele (i soft-smazaná).

    Smazanou schválně bereme taky: uživatel mohl položku smazat mezi otevřením
    dialogu a odesláním, nebo se záznam dosynchronizoval z telefonu později.
    Zahodit kvůli tomu gramáž by bylo horší než ji použít.
    """
    if not item_key:
        return None
    return (
        await db.execute(
            select(UserRescueItem).where(
                UserRescueItem.user_id == user_id,
                UserRescueItem.item_key == item_key,
            )
        )
    ).scalar_one_or_none()


def _resolve_carbs(
    *,
    item: Optional[UserRescueItem],
    amount: Optional[float],
    unit_type: Optional[str],
    explicit_grams: Optional[float],
    explicit_carb_type: Optional[str],
) -> tuple[Optional[float], Optional[str], Optional[str], Optional[str]]:
    """→ (carbs_grams, carbs_source, carb_type, unit_type)

    Pořadí důvěry — od nejvyšší:

    1. **Gramy přímo od uživatele** (``carbs_grams`` v těle) → ``declared``.
       Nejvyšší důvěra i tehdy, když je vybraná katalogová položka: uživatel
       zjevně ví, kolik snědl.
    2. **Katalogová položka × počet kusů** → ``declared`` (uživatel má gramáž
       ověřenou) nebo ``catalog`` (pořád jen náš předvyplněný návrh).
    3. **Legacy pseudojednotka** (kostky/lžičky) → ``estimated``. Sem spadají
       staré APK i historie.
    4. Nic z toho → gramáž zůstane ``None``. **Nedomýšlí se.**
    """
    resolved_unit = unit_type
    resolved_type = normalize_carb_type(explicit_carb_type)

    if item is not None:
        # Popisek jednotky i typ cukru se berou z položky, pokud je klient
        # neposlal — a ukládají se do řádku jako SNAPSHOT.
        if not resolved_unit:
            resolved_unit = item.unit_label
        if resolved_type is None:
            resolved_type = normalize_carb_type(item.carb_type)

    if resolved_type is None:
        resolved_type = legacy_carb_type(unit_type)

    # 1) gramy přímo
    if explicit_grams is not None:
        return (
            round(float(explicit_grams), 1),
            CARBS_SOURCE_DECLARED,
            resolved_type,
            resolved_unit,
        )

    # 2) katalog × počet kusů
    if item is not None:
        grams, source = resolve_carbs_grams(
            grams_per_unit=item.grams_per_unit,
            count=amount,
            grams_verified=bool(item.grams_verified),
        )
        if grams is not None:
            return grams, source, resolved_type, resolved_unit

    # 3) legacy pseudojednotka
    grams = legacy_grams(unit_type, amount)
    if grams is not None:
        return grams, CARBS_SOURCE_ESTIMATED, resolved_type, resolved_unit

    # 4) nevíme
    return None, None, resolved_type, resolved_unit


async def _najit_podle_klice(
    db: AsyncSession, user_id: int, klic: str
) -> Optional[RescueEvent]:
    """M20: dříve uložený záznam TOHOTO uživatele se stejným klíčem.

    ⚠️ Vrací i soft-smazaný řádek: klíč je identita události — opakovaný POST
    smazaný záznam ⛔ nesmí vzkřísit jako nový. V4-OPRAVY: odpověď pak nese
    ``is_deleted: true``, aby mobil řádek ukončil (dřív PATCH → 404 navždy).
    """
    result = await db.execute(
        select(RescueEvent).where(
            RescueEvent.user_id == user_id,
            RescueEvent.idempotency_key == klic,
        )
    )
    return result.scalars().first()


def _to_response(
    event: RescueEvent, paired: bool, *, replay: bool = False
) -> RescueResponse:
    return RescueResponse(
        id=event.id,
        timestamp=event.timestamp.isoformat(),
        unit_type=event.unit_type,
        amount=float(event.amount) if event.amount is not None else None,
        carbs_grams=(
            float(event.carbs_grams) if event.carbs_grams is not None else None
        ),
        carbs_source=event.carbs_source,
        carbs_is_estimate=is_estimate(event.carbs_source),
        carb_type=event.carb_type,
        rescue_item_key=event.rescue_item_key,
        note=event.note,
        hypo_event_id=event.hypo_event_id,
        paired=paired,
        idempotency_key=event.idempotency_key,
        idempotent_replay=replay,
        is_deleted=bool(event.is_deleted),
    )


@router.post(
    "/log",
    response_model=RescueResponse,
    summary="Zaznamenat léčbu hypoglykémie",
    description=(
        "Uloží rescue event. Gramy sacharidů se dopočítají z katalogové položky "
        "(`item_key` × `amount`), nebo se dají poslat přímo (`carbs_grams`). "
        "Staré pseudojednotky (`kostky`/`lzicky`) fungují dál a gramáž k nim "
        "vznikne jako ODHAD (`carbs_source='estimated'`). Všechna pole jsou "
        "volitelná — prázdné tělo uloží platnou událost s časem ‚teď'."
    ),
)
async def log_rescue(
    body: RescueLogRequest,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> RescueResponse:
    now = datetime.now(timezone.utc)
    rescue_ts = body.timestamp or now

    # M20 (V4-F1): opakovaný POST (ztracená odpověď) ⇒ vrať PŮVODNÍ záznam,
    # ⛔ nezakládej druhou léčbu. Bez klíče (stará APK) se tahle větev přeskočí.
    klic = body.idempotency_key
    if klic is not None:
        drivejsi = await _najit_podle_klice(db, current_user.id, klic)
        if drivejsi is not None:
            logger.info("rescue.log.replay", user_id=current_user.id,
                        rescue_id=drivejsi.id)
            return _to_response(
                drivejsi, drivejsi.hypo_event_id is not None, replay=True
            )

    # Sanitize text input
    sanitized_note = sanitize_text(body.note) if body.note else None
    unit_type = _clean_unit_type(body.unit_type)

    item = await _load_item(db, current_user.id, body.item_key)
    carbs_grams, carbs_source, carb_type, unit_type = _resolve_carbs(
        item=item,
        amount=body.amount,
        unit_type=unit_type,
        explicit_grams=body.carbs_grams,
        explicit_carb_type=body.carb_type,
    )
    unit_type = _clean_unit_type(unit_type)

    # Auto-pair with hypo event if possible
    hypo_event_id = await _find_hypo_pairing(db, current_user.id, rescue_ts)
    paired = hypo_event_id is not None

    event = RescueEvent(
        user_id=current_user.id,
        timestamp=rescue_ts,
        unit_type=unit_type,
        amount=body.amount,
        carbs_grams=carbs_grams,
        carbs_source=carbs_source,
        carb_type=carb_type,
        rescue_item_key=item.item_key if item is not None else None,
        note=sanitized_note,
        hypo_event_id=hypo_event_id,
        idempotency_key=klic,
    )
    if klic is not None:
        # Souběh dvou POSTů se stejným klíčem: oba výše nic nenašly, druhý
        # narazí na unikátní index ⇒ ⛔ ne 500, ale PŮVODNÍ záznam. SAVEPOINT,
        # ať chyba nezruší zbytek transakce.
        try:
            async with db.begin_nested():
                db.add(event)
                await db.flush()
        except IntegrityError:
            drivejsi = await _najit_podle_klice(db, current_user.id, klic)
            if drivejsi is None:
                raise
            logger.info("rescue.log.replay_race", user_id=current_user.id,
                        rescue_id=drivejsi.id)
            return _to_response(
                drivejsi, drivejsi.hypo_event_id is not None, replay=True
            )
    else:
        db.add(event)
    await db.commit()
    await db.refresh(event)
    _po_zmene_zachrany(current_user.id, [event.timestamp])

    # LOG01 (V5-C, rozhodnutí Q22 B): do logu jen FAKT léčby (id, zdroj,
    # párování) — ⛔ žádná čísla (množství, sacharidy). Log se ukládá na disk
    # hostitele; klinická čísla patří do DB, ne do textového logu.
    # user_id i tracebacky zůstávají (ladění jednočlenného provozu).
    logger.info(
        "rescue.log",
        user_id=current_user.id,
        rescue_id=event.id,
        unit_type=unit_type,
        carbs_source=carbs_source,
        paired=paired,
    )

    return _to_response(event, paired)


@router.get(
    "/list",
    response_model=List[RescueListItem],
    summary="Seznam rescue eventů",
)
async def list_rescue(
    start_date: Optional[datetime] = Query(
        None, description="Od data (ISO 8601, UTC)"
    ),
    end_date: Optional[datetime] = Query(
        None, description="Do data (ISO 8601, UTC)"
    ),
    limit: int = Query(
        1000, ge=1, le=5000,
        description="Strop počtu vrácených záznamů (nejnovější první)",
    ),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> List[RescueListItem]:
    now = datetime.now(timezone.utc)
    q = select(RescueEvent).where(
        RescueEvent.user_id == current_user.id,
        # M3-003 Vlna C: soft delete → smazané NIKDY nevracej v list endpointu
        # (tombstones jdou výhradně přes /sync/pull/v2). Vzor: blood_pressure.py.
        RescueEvent.is_deleted == False,  # noqa: E712
    )
    if start_date:
        q = q.where(RescueEvent.timestamp >= start_date)
    if end_date:
        q = q.where(RescueEvent.timestamp <= end_date)
    else:
        # Default: last 30 days
        q = q.where(RescueEvent.timestamp >= now - timedelta(days=30))
    # M3-003 Vlna C: mobil nyní může poslat široké okno (fresh sync = celá
    # historie léčby hypo) → strop, ať odpověď nemůže narůst bez omezení.
    q = q.order_by(RescueEvent.timestamp.desc()).limit(limit)

    result = await db.execute(q)
    rows = result.scalars().all()

    return [
        RescueListItem(
            **_to_response(r, r.hypo_event_id is not None).model_dump()
        )
        for r in rows
    ]


# ─── M257b: PATCH + DELETE ────────────────────────────────────────


class RescueUpdateRequest(FiniteFloatModel):
    """M257b: Partial update for rescue event. All fields optional."""

    timestamp: Optional[AwareDatetime] = None
    item_key: Optional[str] = Field(None, max_length=64)
    unit_type: Optional[str] = Field(None, max_length=100)
    amount: Optional[float] = Field(None, ge=0.0, le=100.0)
    carbs_grams: Optional[float] = Field(None, ge=0.0, le=999.0)
    carb_type: Optional[str] = Field(None, max_length=12)
    note: Optional[str] = Field(None, max_length=200)


@router.patch(
    "/{rescue_id}",
    response_model=RescueResponse,
    summary="M257b: Upravit rescue event",
)
async def update_rescue(
    rescue_id: int,
    body: RescueUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> RescueResponse:
    result = await db.execute(
        select(RescueEvent).where(
            RescueEvent.id == rescue_id,
            RescueEvent.user_id == current_user.id,
            RescueEvent.is_deleted == False,  # noqa: E712  (smazaný needituj)
        )
    )
    event = result.scalar()
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail="Rescue event not found")

    stary_cas = event.timestamp  # ⭐ CL-NEW-02: přepočet i kolem starého času
    if body.timestamp is not None:
        event.timestamp = body.timestamp
    if body.unit_type is not None:
        event.unit_type = _clean_unit_type(body.unit_type)
    if body.amount is not None:
        event.amount = body.amount
    if body.note is not None:
        event.note = sanitize_text(body.note)

    # Gramáž se přepočítává JEN když k tomu je důvod. Editace poznámky nesmí
    # přepsat hodnotu, kterou uživatel sám deklaroval.
    touches_carbs = any(
        v is not None
        for v in (body.carbs_grams, body.item_key, body.amount, body.carb_type)
    )
    if touches_carbs:
        item = await _load_item(
            db, current_user.id, body.item_key or event.rescue_item_key
        )
        new_amount = (
            body.amount
            if body.amount is not None
            else (float(event.amount) if event.amount is not None else None)
        )
        carbs_grams, carbs_source, carb_type, unit_type = _resolve_carbs(
            item=item,
            amount=new_amount,
            unit_type=event.unit_type,
            explicit_grams=body.carbs_grams,
            explicit_carb_type=body.carb_type or event.carb_type,
        )
        # Neúspěšný přepočet (např. položka bez gramáže) NESMÍ vynulovat to,
        # co už v řádku bylo — to by byla tichá ztráta zdravotního údaje.
        if carbs_grams is not None:
            event.carbs_grams = carbs_grams
            event.carbs_source = carbs_source
        if carb_type is not None:
            event.carb_type = carb_type
        if unit_type:
            event.unit_type = _clean_unit_type(unit_type)
        if item is not None:
            event.rescue_item_key = item.item_key

    # M3-003 Vlna C: explicitní bump change-time (model má i onupdate) — edit se
    # musí objevit ve v2 change-feedu.
    event.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(event)
    _po_zmene_zachrany(
        current_user.id,
        [stary_cas] if event.timestamp == stary_cas else [stary_cas, event.timestamp],
    )

    logger.info("rescue.update", user_id=current_user.id, rescue_id=rescue_id)

    return _to_response(event, event.hypo_event_id is not None)


@router.delete(
    "/{rescue_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="M257b: Smazat rescue event (M3-003: SOFT delete)",
)
async def delete_rescue(
    rescue_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> None:
    """M3-003 Vlna C: HARD delete → SOFT delete.

    Dřív `db.delete(event)` řádek fyzicky zahodil → jiné zařízení o smazání
    nikdy nedozvědělo (list endpoint ho prostě přestal vracet, ale lokální kopie
    tam zůstala navěky). Nyní `is_deleted=True` + bump `updated_at` → tombstone
    doteče přes `/sync/pull/v2`. Idempotentní: druhé DELETE vrátí 204 znovu,
    protože smazaný řádek stále existuje (a znovu se jen orazítkuje).
    """
    result = await db.execute(
        select(RescueEvent).where(
            RescueEvent.id == rescue_id,
            RescueEvent.user_id == current_user.id,
        )
    )
    event = result.scalar()
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail="Rescue event not found")

    if not event.is_deleted:
        cas = event.timestamp
        event.is_deleted = True
        event.updated_at = datetime.now(timezone.utc)
        await db.commit()
        _po_zmene_zachrany(current_user.id, [cas])
    logger.info("rescue.delete", user_id=current_user.id, rescue_id=rescue_id)

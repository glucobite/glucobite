"""⭐ ``/api/v1/data-sources`` — ZÁMĚR uživatele u wearable zdrojů + jejich stav.

GET /api/v1/data-sources  → registr zdrojů + záměr + fakt „připojeno" + stav
PUT /api/v1/data-sources  → částečný upsert záměrů, vrací totéž co GET

PROČ TENHLE ENDPOINT EXISTUJE (2026-09-09, rozbor tří stavů)
─────────────────────────────────────────────────────────────
Do teď se „chci, abyste tenhle zdroj hlídali" ODVOZOVALO z faktu „je tu
token". Health Connect žádný fakt nemá, „hodinky jsou týden v servisu" se
faktem vyjádřit nedá a „prsten jsem před rokem prodal" taky ne (odpojení data
nemaže). Záměr je proto SAMOSTATNÁ informace v ``user_data_sources``
(migrace 0081, ``models/user_data_source.py``) a tohle je jediná cesta, jak
ji mobil čte a zapisuje.

⭐⭐ MOBIL ⛔ NEMÁ VLASTNÍ SEZNAM ZDROJŮ — TENHLE ENDPOINT JE PRO NĚJ REGISTR.
Pořadí i množina ``sources`` v odpovědi = ``wearable_source_registry.all_sources()``.
Nový wearable = jeden záznam v registru → objeví se tady → objeví se v appce,
⛔ bez nového APK a ⛔ bez dalšího seznamu kdekoli jinde (pravidlo
rozšiřitelnosti v docstringu registru).

⛔ HRANICE
──────────
* Jen wearables (Oura / Garmin / Health Connect / budoucí). ⛔ CGM sem
  NEPATŘÍ — má vlastní ``services/cgm_source_priority.py`` a vlastní pojistky.
* ⛔ Nic odsud NEVSTUPUJE do výpočtu dávky, IOB, COB ani alarmů glykémie.
  Je to popisná / dohledová vrstva („o tomhle zdroji mluv / mlč").
* ⛔ Žádná zdravotní data v odpovědi — jen stavy zdrojů (viz
  ``schemas/data_sources.py``: ani jedno ``float`` pole).
* ⛔ Výhradně data přihlášeného uživatele (``Depends(get_current_user)``);
  žádný ``user_id`` z venku.

🔴 NASAZENÍ NIKOMU NIC NEZMĚNÍ: nikdo zatím nemá řádek v ``user_data_sources``
→ GET vrátí ``intent: null`` u všech a chování zbytku systému (report, dohled,
freshness) zůstává, jak je. Záměr začne cokoli ovlivňovat až tím, že ho
uživatel sám zapíše přes PUT.

⭐ W-1 (2026-09-09, oprava auditu): záměr ``dont_use`` / ``pause`` OPRAVDU
umlčí tři čtenáře — ``/statistics/source-freshness``, coverage v
``proactive_alerts_service`` a přehled zdrojů v reportu — přes
``wearable_source_registry.is_watched``. Do té doby ``watch`` nikdo nečetl a
slib, který tenhle endpoint mobilu dává, byl nepravdivý.

⭐ G1 (2026-09-09, zadání majitele): ``receiving_anyway`` = ROZPOR „řekl
``dont_use``/``pause``, ale data OD TÉ DOBY čerstvě chodí" („chodí data
z Garminu, ale máte vypnuté jejich používání"). Přesná definice + proč
v ``derive_receiving_anyway``. ⛔ Nemění ``state`` ani ``watch`` — zdroj dál
mlčí v coverage / freshness / reportu; je to informace pro uživatele v appce.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.user_data_source import UserDataSource
from routers.auth import get_current_user
from schemas.data_sources import (
    DataSourceOut,
    DataSourcesPut,
    DataSourcesResponse,
)
from services import wearable_source_registry as _wsr
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/data-sources", tags=["data-sources"])

# ── stavy zdroje pro mobil ─────────────────────────────────────────────────
# ⭐ Jsou to jiné stavy než PRESENCE_* v registru (ty jsou pro REPORT za
# období — „používá / připojeno bez dat / nepoužívá"). Tady jde o TEĎ a o
# to, co má appka ukázat a jestli má co řešit. ⛔ Nezaměňovat.
STATE_OK = "ok"                       # připojeno, data čerstvá
STATE_STALE = "stale"                 # připojeno, data chodila, teď > práh
STATE_NEVER_ARRIVED = "never_arrived" # připojeno ≥ 7 dní (nebo nevíme odkdy), nikdy nic
STATE_PENDING = "pending"             # připojeno < 7 dní, nikdy nic — „čeká na první data"
STATE_NOT_CONNECTED = "not_connected" # fakt: nemá token / není spárováno
STATE_NOT_USED = "not_used"           # záměr: uživatel řekl „nepoužívám"
STATE_PAUSED = "paused"               # záměr: uživatel řekl „teď nehlídat"
STATE_UNKNOWN = "unknown"             # fakt neumíme zjistit (HC) / freshness selhala

#: Jak dlouho po připojení je „nic nedorazilo" ještě čekání, ne porucha.
#: Oura syncuje ~1×/den po otevření své appky, Garmin widget se instaluje
#: ručně — týden je rezerva, po které už je ticho podezřelé.
PENDING_WINDOW = timedelta(days=7)

#: ⭐ Které stavy dostanou ``hint`` (radu z registru). Jen tam, kde JE co
#: řešit. Rada u fungujícího zdroje je šum; rada u zdroje, který uživatel
#: nemá / nechce, je otravování („Noste Garmin hodinky" pro lidi bez Garminu
#: — přesně to, co rozbor tří stavů našel na 8 místech).
_STATES_WITH_HINT = frozenset({STATE_STALE, STATE_NEVER_ARRIVED})

#: Co smí klient poslat v ``set_by``. ⛔ ``SET_BY_SYSTEM`` záměrně chybí —
#: „systém to odvodil" si smí zapsat jen backend sám.
_CLIENT_SET_BY = (_wsr.SET_BY_USER, _wsr.SET_BY_WIZARD)


# ═══════════════════════════════════════════════════════════════════════════
#  Odvození stavu — ⭐ čistá funkce (bez DB), ať se dá testovat tabulkou
# ═══════════════════════════════════════════════════════════════════════════

def derive_state(
    *,
    intent: Optional[str],
    connected: Optional[bool],
    since: Optional[datetime],
    ever: Optional[bool],
    stale: Optional[bool],
    now: datetime,
) -> str:
    """Rozhodovací strom „co má appka o zdroji ukázat".

    Vstupy:
      * ``intent``    — záměr z ``user_data_sources`` (``None`` = nevyjádřil se),
      * ``connected`` — FAKT z registru (True / False / None = neumíme zjistit),
      * ``since``     — kdy připojil (může být ``None`` i u připojeného),
      * ``ever``      — dorazila NĚKDY nějaká data? ``None`` = freshness
                        neumíme spočítat (zdroj ji neměří / kotva selhala),
      * ``stale``     — jsou data stará podle prahů registru? (jen když ``ever``).

    ⭐ Pořadí větví je záměrné: ZÁMĚR uživatele má přednost před FAKTEM.
    Kdo řekl „nepoužívám", toho nezajímá, že token ještě existuje.
    """
    # 1) ZÁMĚR „nepoužívám" → not_used. ⛔ Žádné hlídání, ⛔ žádná rada
    #    (hint dostávají jen stale/never_arrived, sem se nedostaneme).
    #    Token může v DB klidně dál existovat — odpojení data nemaže a
    #    uživatel nemusí vědět, jak ho zrušit; jeho slovo platí víc než fakt.
    if intent == _wsr.INTENT_DONT_USE:
        return STATE_NOT_USED

    # 2) ZÁMĚR „teď ne" → paused. Hodinky v servisu / na dovolené / půjčené.
    #    Fakt je stejný jako u „use", ale uživatel řekl, ať to nehlídáme —
    #    dohled nemá křičet „výpadek" na díru, která je dovolená, ne nemoc.
    if intent == _wsr.INTENT_PAUSE:
        return STATE_PAUSED

    # (``watch`` = intent ∉ {dont_use, pause} — obě větve „ne-watch" jsou
    #  pokryté výš; od teď dál uživatel buď řekl „use", nebo neřekl nic, což
    #  je záměrně TOTÉŽ chování jako dnes — viz SourceOwnership.watch.)

    # 3) FAKT „nemá" → not_connected. ⭐ V appce jen CTA „Připojit",
    #    ⛔ NIKDY notifikace ani červený řádek — nemít hodinky není chyba.
    if connected is False:
        return STATE_NOT_CONNECTED

    # 4) FAKT neumíme zjistit (dnes Health Connect: žádný token, žádné
    #    párování) → unknown. ⛔ Nehádat z dat — „někdy něco přiteklo" není
    #    důkaz, že to uživatel používá, a „nic nepřiteklo" není důkaz, že ne.
    if connected is None:
        return STATE_UNKNOWN

    # ── od teď connected is True ──────────────────────────────────────────

    # 5) Čerstvost neumíme spočítat (zdroj freshness neměří, nebo kotva
    #    selhala a vrátila None) → unknown. ⛔ Nikdy pád, ⛔ nikdy falešné „ok".
    if ever is None:
        return STATE_UNKNOWN

    # 6) Připojeno, ale NIKDY nic nedorazilo:
    if not ever:
        #    a) připojil před méně než týdnem → pending („čeká na první data").
        #       ⛔ Není to chyba: Oura pošle data až po otevření své appky,
        #       Garmin widget musí uživatel na hodinkách spustit.
        if since is not None and (now - since) < PENDING_WINDOW:
            return STATE_PENDING
        #    b) týden a víc, nebo nevíme odkdy → never_arrived. Tady už JE
        #       co řešit → dostane hint z registru.
        return STATE_NEVER_ARRIVED

    # 7) Data někdy chodila a jsou stará podle prahů registru → stale (+ hint).
    if stale:
        return STATE_STALE

    # 8) Data čerstvá → ok. ⛔ Bez hintu — funguje to, nic neradit.
    return STATE_OK


# ═══════════════════════════════════════════════════════════════════════════
#  Rozpor „řekl nepoužívám, ale data chodí" — ⭐ čistá funkce (bez DB)
# ═══════════════════════════════════════════════════════════════════════════

#: Záměry, u kterých má rozpor smysl = přesně ty, které dávají ``watch=False``.
#: ⛔ Neopisovat pravidlo znovu — odvozeno z téhož ``watch_from_intent``, ať
#: se dva seznamy nikdy nerozejdou.
_NON_WATCH_INTENTS = tuple(i for i in _wsr.VALID_INTENTS if not _wsr.watch_from_intent(i))


def derive_receiving_anyway(
    *,
    intent: Optional[str],
    updated_at: Optional[datetime],
    last_data_at: Optional[datetime],
    stale: Optional[bool],
) -> bool:
    """⭐ G1 (2026-09-09): „chodí data z Garminu, ale máte vypnuté jejich používání".

    ROZPOR mezi tím, co uživatel ŘEKL (``intent``), a tím, co se DĚJE (kotva
    čerstvosti). Pravidlo pozitivní detekce v tomhle projektu: pojistka hlídá
    STAV („odpovídá si to?"), ⛔ ne příznak selhání. Mlčet o rozporu by byla
    táž chyba jako dřív falešné poplachy — jen z druhé strany.

    PŘESNÁ DEFINICE (drž se jí; každá podmínka má důvod)::

        receiving_anyway = intent ∈ ('dont_use', 'pause')
                           AND last_data_at is not None
                           AND last_data_at > updated_at
                           AND data jsou ČERSTVÁ (stale is False)

    🪤 ``last_data_at > updated_at`` JE TA KLÍČOVÁ PODMÍNKA. Bez ní by appka
       zaječela HNED v okamžiku, kdy uživatel klepne na „Nepoužívám" — v DB
       totiž leží data z minulého týdne a kotva by je poctivě našla.
       ⭐ ``updated_at`` (kdy uživatel svou volbu VYSLOVIL) je přirozená
       hranice: zajímá nás jen to, co dorazilo AŽ POTOM. ⛔ Žádná umělá
       konstanta „grace period" ⇒ není co ladit a není co špatně nastavit.
       (Ostrá nerovnost: kotva přesně v okamžiku volby ještě není „potom".)

    ⭐ PODMÍNKA ČERSTVOSTI dělá z hlášky přítomný čas: „chodí data", ⛔ ne
       „někdy v květnu jednou přišla". Bez ní by řádek visel navždy po jediném
       dávném vzorku, který dorazil den po volbě. Prahy se ⛔ nehádají — bere
       se týž verdikt ``stale`` z ``WearableSourceSpec.freshness`` jako u
       stavu ``ok`` / ``stale``.

    ⭐ ``pause`` I ``dont_use`` OBOJÍ — u ``pause`` je to dokonce ta hezčí
       zpráva („hodinky jsou zpátky ze servisu, obnovit hlídání?"). Rozlišení
       textu je NA MOBILU; server jen říká FAKT.

    ⛔ CO TAHLE FUNKCE NEDĚLÁ (jádro rozhodnutí, nahlas):
       * ⛔ NEMĚNÍ ``state`` — je to doplňková informace k ``not_used`` /
         ``paused``, ⛔ ne nový stav (jinak kombinatorický výbuch stavů a
         rozbitá doktrína tří stavů).
       * ⛔ NEMĚNÍ ``watch`` — zdroj ZŮSTÁVÁ vynechaný z coverage, freshness
         i reportu. Rozpor je informace pro uživatele v appce, ⛔ ne důvod
         začít zase hlídat. Slovo uživatele platí, dokud ho sám nezmění.

    FAIL-SAFE: cokoli chybí nebo nesedí (``None`` kdekoli, naivní vs. aware
    datetime, neznámý intent) ⇒ ``False``. ⛔ Nikdy výjimka — falešné ticho je
    tu lepší než pád endpointu.
    """
    if intent not in _NON_WATCH_INTENTS:
        # ⭐ U používaného zdroje (``use`` / ``None``) rozpor nedává smysl —
        # tam data chodit MAJÍ a stav to říká sám (``ok`` / ``stale``).
        return False
    if last_data_at is None or updated_at is None:
        return False
    if stale is not False:
        # ``True`` = stará data (minulý čas), ``None`` = čerstvost neumíme
        # spočítat ⇒ ⛔ netvrdit „chodí".
        return False
    # Obě razítka na UTC — kotva už normalizovaná je (``_freshness_verdict``),
    # ``updated_at`` z DB je ``timestamptz``; naivní hodnotu (falešná session,
    # cizí zápis) ber jako UTC, ať porovnání nespadne na TypeError.
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    if last_data_at.tzinfo is None:
        last_data_at = last_data_at.replace(tzinfo=timezone.utc)
    return last_data_at > updated_at


# ═══════════════════════════════════════════════════════════════════════════
#  Čerstvost — ⛔ prahy se NEHÁDAJÍ, bere se ``WearableSourceSpec.freshness``
# ═══════════════════════════════════════════════════════════════════════════

async def _freshness_verdict(
    spec: _wsr.WearableSourceSpec, db: AsyncSession, user_id: int, now: datetime
) -> tuple[Optional[bool], Optional[bool], Optional[datetime]]:
    """→ ``(ever, stale, last_data_at)``; ``(None, None, None)`` = neumíme říct.

    Stejné pravidlo jako ``/statistics/source-freshness`` (jediný zdroj prahů
    je registr): kotva = kdy data naposledy VZNIKLA (⛔ ne kdy jsme řádek
    vložili), ``stale = age > stale_factor × interval_min``.

    ⭐ W-4 (2026-09-09): třetí prvek = ta samá kotva (``last``), normalizovaná
    na UTC — jde ven jako ``DataSourceOut.last_data_at`` („kdy naposledy
    dorazila data"). Dřív se tu zahazovala a mobil za ni dosazoval ``since``
    („kdy vznikl token") ⇒ „data chodí (před 200 dny)" místo „před 3 min".
    ``None`` = kotva není (zdroj neměří / selhala / nikdy nic nedorazilo);
    ⛔ nikdy se nedopočítává.

    FAIL-SAFE: selhání kotvy → ``(None, None, None)`` + log, ⛔ nikdy výjimka
    ven. Endpoint je popisný; nesmí spadnout kvůli tomu, že jedna tabulka
    wearables zrovna nejde přečíst.
    """
    fr = spec.freshness
    if fr is None:
        # Zdroj čerstvost neměří (dnes Health Connect — data přijdou jen
        # ručním potažením obrazovky, takže „stáří" nic neznamená).
        return None, None, None
    try:
        last, _anchor_kind = await fr.anchor(db, user_id)
    except Exception:  # noqa: BLE001 — popisná vrstva, nesmí shodit endpoint
        logger.exception("data_sources.freshness_failed", source=spec.key, user_id=user_id)
        return None, None, None
    if last is None:
        return False, False, None
    # Naivní datetime ber jako UTC — kotva se skládá z víc tabulek a jediné
    # naivní razítko by shodilo odečet (stejná pojistka jako v registru).
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    age_min = (now - last).total_seconds() / 60.0
    return True, age_min > fr.stale_factor * fr.interval_min, last


# ═══════════════════════════════════════════════════════════════════════════
#  Sestavení odpovědi (GET i PUT vrací totéž)
# ═══════════════════════════════════════════════════════════════════════════

async def _intent_rows(db: AsyncSession, user_id: int) -> dict[str, UserDataSource]:
    """``{source_key: řádek}`` záměrů uživatele — jeden dotaz.

    Čte se přímo z modelu (ne přes ``user_source_intents``), protože odpověď
    potřebuje i ``set_by`` a ``updated_at`` — pro studii/model je „odkud to
    víme a jak je to staré" stejně důležité jako „co víme".
    """
    rows = (await db.execute(
        select(UserDataSource).where(UserDataSource.user_id == user_id)
    )).scalars().all()
    return {r.source_key: r for r in rows}


async def _build_response(db: AsyncSession, user_id: int) -> DataSourcesResponse:
    """Registr × záměr × fakt × čerstvost → seznam pro mobil, v pořadí registru."""
    now = datetime.now(timezone.utc)
    ownership = await _wsr.user_wearable_sources(db, user_id)
    intents = await _intent_rows(db, user_id)

    out: list[DataSourceOut] = []
    for spec in _wsr.all_sources():
        own = ownership.get(spec.key)
        row = intents.get(spec.key)
        connected = own.connected if own else None
        since = own.since if own else None
        intent = row.intent if row else None

        watch = _wsr.watch_from_intent(intent)

        # Čerstvost se počítá tam, kde na ní něco závisí:
        #   (a) připojeno + uživatel chce hlídat → rozhoduje o ``state``
        #       (ok / stale / never_arrived / pending),
        #   (b) ⭐ G1: uživatel řekl ``dont_use`` / ``pause`` → rozhoduje o
        #       ``receiving_anyway`` („chodí data, ale máte vypnuté používání").
        #       Dřív se tu záměrně šetřilo dotazem (kotva = None) — jenže bez
        #       kotvy rozpor ⛔ nikdy nenajdeš. U (b) se ⛔ NEpodmiňuje
        #       ``connected``: měříme FAKT „dorazila data", ⛔ ne odvozeninu
        #       z tokenu (pozitivní detekce — hlídá se stav, ne příznak).
        # U not_connected / unknown bez záměru zůstávají zbytečné dotazy pryč.
        ever: Optional[bool] = None
        stale: Optional[bool] = None
        # 🪤 W-4: ``last_data_at`` = kdy naposledy DORAZILA data (kotva),
        # ⛔ ne ``since`` (kdy vznikl token). Bez kotvy zůstává None.
        last_data_at: Optional[datetime] = None
        if (connected is True and watch) or not watch:
            ever, stale, last_data_at = await _freshness_verdict(spec, db, user_id, now)

        # ⭐ ``state`` se rozporem NEMĚNÍ: ``derive_state`` vrací u dont_use /
        # pause svůj stav dřív, než se na ever/stale podívá (záměr > fakt).
        state = derive_state(
            intent=intent, connected=connected, since=since,
            ever=ever, stale=stale, now=now,
        )

        # ── ⭐ G1: rozpor „řekl nepoužívám, ale data chodí" ─────────────────
        # ⛔ JÁDRO ROZHODNUTÍ, NAHLAS: rozpor ⛔ NEMĚNÍ ``watch`` a zdroj
        # ⛔ ZŮSTÁVÁ vynechaný z coverage / source-freshness / reportu (ty
        # čtou ``is_watched`` v registru a o tomhle poli nevědí — správně).
        # Je to informace pro uživatele v appce, ⛔ ne důvod začít zase hlídat.
        receiving_anyway = False
        if not watch:
            try:
                receiving_anyway = derive_receiving_anyway(
                    intent=intent,
                    updated_at=row.updated_at if row else None,
                    last_data_at=last_data_at,
                    stale=stale,
                )
            except Exception:  # noqa: BLE001 — FAIL-SAFE: falešné ticho < pád endpointu
                logger.exception("data_sources.receiving_anyway_failed",
                                 source=spec.key, user_id=user_id)
                receiving_anyway = False
            # ⭐ KONTRAKT PRO MOBIL (viz docstring ``DataSourceOut``): u
            # not_used / paused jde kotva ven JEN při rozporu (mobil chce
            # napsat „naposledy před X"). Bez rozporu ``null`` — mobil ji u
            # těchhle stavů nekreslí a v DB klidně leží data z doby PŘED volbou;
            # ukázat je by vypadalo, že „to pořád běží".
            if not receiving_anyway:
                last_data_at = None

        # ⭐ Rada JEN když je co řešit — jinak null (viz _STATES_WITH_HINT).
        # 🌐 (2026-09-10) ``hint`` = česká věta (⛔ beze změny, starší APK ji
        # ukazuje doslova) + ``hint_key`` = stabilní klíč téže rady, který si
        # mobil PŘELOŽÍ sám (cs/en/sk v .arb). Obě pole jdou ven SPOLU — ze
        # stejné podmínky, ať se nikdy nerozejdou (kontrakt v
        # ``schemas/data_sources.py``). ⛔ Server jazyk neřeší: mobil neposílá
        # ``Accept-Language`` a profil slovenštinu neumí — jazyk zná jen mobil.
        has_hint = state in _STATES_WITH_HINT
        out.append(DataSourceOut(
            key=spec.key,
            label=spec.label,
            intent=intent,
            set_by=row.set_by if row else None,
            updated_at=row.updated_at if row else None,
            connected=connected,
            state=state,
            since=since,
            last_data_at=last_data_at,
            receiving_anyway=receiving_anyway,
            hint=spec.reconnect_hint if has_hint else None,
            hint_key=_wsr.hint_key_for(spec) if has_hint else None,
        ))
    return DataSourcesResponse(sources=out)


# ═══════════════════════════════════════════════════════════════════════════
#  Endpointy
# ═══════════════════════════════════════════════════════════════════════════

@router.get(
    "",
    response_model=DataSourcesResponse,
    summary="Zdroje dat (wearables): registr + záměr uživatele + stav",
    description=(
        "⭐ Mobil nemá vlastní seznam zdrojů — tohle je jeho registr; pořadí = "
        "pořadí registru na serveru. `intent` je `null`, dokud se uživatel "
        "nevyjádřil (server nedoplňuje `use`). `hint` (česká věta) a `hint_key` "
        "(stabilní klíč téže rady — mobil si ho přeloží z .arb cs/en/sk a "
        "preferuje ho před větou) přijdou SPOLU jen u stavů, kde je co řešit "
        "(`stale` / `never_arrived`). `receiving_anyway=true` = "
        "uživatel řekl `dont_use`/`pause`, ale data od té doby čerstvě chodí "
        "(`state` zůstává `not_used`/`paused`, `last_data_at` je pak vyplněné). "
        "Žádná zdravotní data."
    ),
)
async def get_data_sources(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> DataSourcesResponse:
    return await _build_response(db, current_user.id)


@router.put(
    "",
    response_model=DataSourcesResponse,
    summary="Zdroje dat: částečný zápis záměru (jen poslané klíče)",
    description=(
        "Zapíše záměr JEN u poslaných klíčů; chybějící klíč se NEMĚNÍ (není to "
        "„smaž“). Prázdný seznam = no-op. Idempotentní. Neznámý `key` nebo "
        "`intent` → 422. `set_by` smí být jen `user` (default) nebo `wizard`. "
        "Vrací stejný tvar jako GET."
    ),
)
async def put_data_sources(
    body: DataSourcesPut,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> DataSourcesResponse:
    """Částečný upsert záměrů.

    ⭐⭐ ČÁSTEČNÝ ZÁPIS — ⛔ NIKDY „celý blob".
    🪤 Přesně tímhle („mobil pošle celý stav a server ho vezme jako pravdu")
    už jednou v tomhle projektu vznikl RESET PRAHŮ ALARMŮ NA DEFAULTY
    (M3-003): starší APK přepsalo ``app-settings`` blobem, ve kterém chyběla
    nastavení, o nichž to APK nevědělo. Proto tady chybějící klíč ⛔ NEZNAMENÁ
    „smaž záměr" — starší APK, které zná jen Ouru a Garmin, nesmí uživateli
    tiše shodit záměr u Health Connectu (ani u budoucího wearable, který
    server přidal do registru dřív, než ho appka umí zobrazit).

    Pořadí kroků: nejdřív VŠECHNO zvalidovat, pak teprve zapisovat — ať 422
    u druhé položky nenechá první napůl zapsanou. Commit je JEDEN na konci
    (``set_source_intent`` sám necommituje).
    """
    allowed_keys = ", ".join(_wsr.source_keys())

    # ── 1) validace celého těla (bez zápisu) ─────────────────────────────
    # Duplicitní klíč v jednom těle: poslední vyhrává (upsert je idempotentní,
    # dvojí zápis téhož je v pořádku; dva různé záměry = klient si to rozhodl
    # pořadím). ⛔ Neodmítat 422 — ztratit celý zápis kvůli překlepu je horší.
    planned: dict[str, tuple[str, str]] = {}
    for item in body.sources:
        if not _wsr.is_valid_source_key(item.key):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Neznámý zdroj dat „{item.key}“. "
                    f"Povolené klíče: {allowed_keys}."
                ),
            )
        if item.intent not in _wsr.VALID_INTENTS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Neplatný záměr „{item.intent}“ u zdroje „{item.key}“. "
                    f"Povolené hodnoty: {', '.join(_wsr.VALID_INTENTS)}."
                ),
            )
        # ⭐ set_by určuje SERVER: default 'user'; klient smí říct jen 'wizard'.
        # ⛔ 'system' z klienta = 422 — je to stav „server to odvodil" a
        # klient ho tvrdit nemůže (u dat pro model je „odkud to víme" klíčové).
        set_by = item.set_by or _wsr.SET_BY_USER
        if set_by not in _CLIENT_SET_BY:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Neplatné „set_by“ „{item.set_by}“. "
                    f"Klient smí poslat jen: {', '.join(_CLIENT_SET_BY)}."
                ),
            )
        planned[item.key] = (item.intent, set_by)

    # ── 2) prázdné tělo = validní no-op → jen aktuální stav ─────────────
    if not planned:
        return await _build_response(db, current_user.id)

    # ── 3) zápis (upsert per klíč, ⛔ nic se nemaže) + JEDEN commit ──────
    for key, (intent, set_by) in planned.items():
        await _wsr.set_source_intent(db, current_user.id, key, intent, set_by)
    await db.commit()

    logger.info(
        "data_sources.intent_upserted",
        user_id=current_user.id,
        count=len(planned),
        # ⛔ Jen klíče + záměry — žádná zdravotní data v logu.
        sources={k: v[0] for k, v in planned.items()},
    )

    # ── 4) odpověď = totéž co GET (po commitu → čerstvé updated_at) ──────
    return await _build_response(db, current_user.id)


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................

"""M285: Oura Ring data sync — pull sleep, readiness, HR, SpO2 from Oura API V2.

sync_oura_data() — main entry point, pulls last N days.

Cleanup 2026-07-24 (#222):
  * **HR pagination** — `/heartrate` (5-min body) běžně přesáhne 1 stránku; dřív se
    četla jen první → chybějící tep. Nově se prochází `next_token` do vyčerpání
    (cap MAX_PAGES).
  * **Surface chyb** — každý sub-sync vrací `(count, error)`; `sync_oura_data`
    chyby agreguje a vrátí `status="partial"` + `errors` (dřív vždy "completed",
    i když sub-sync spolkl výjimku → tiché selhání).

Audit V4-H (2026-09-26):
  * **INT03 — stránkování i u denních endpointů** (`/sleep`, `/daily_sleep`,
    `/daily_readiness`, `/daily_spo2`). Dřív se četla jen 1. stránka a
    `next_token` se zahodil ⇒ dlouhý backfill uložil jen začátek a hlásil
    „completed". Nově `_fetch_all_pages` (strop MAX_PAGES, smyčka tokenů =
    chyba). Chyba na N-té stránce ⇒ uloží se, co přišlo, a sync je `partial`
    (⛔ nic nezmizí potichu).
  * **INT02 — skóre spánku z `/daily_sleep`**. `OuraDailySleep.score` se dřív
    plnilo z `sleep.readiness.score` (= skóre PŘIPRAVENOSTI, ne spánku) a ranní
    predikce ho tak započítala dvakrát. Nově se skóre spánku bere jen
    z `/daily_sleep` (top-level `score`), připravenost jen z `/daily_readiness`.
    ⚠️ JEN DOPŘEDU: historické řádky, kde je v `score` ještě připravenost,
    sync ⛔ NEPŘEPISUJE. ⭐ O111 → C (V4-20): opraví je jednorázový skript
    `scripts/oprava_oura_skore_spanku.py` (nejdřív záloha do sloupce
    `score_legacy_readiness`, migrace 0093) — spouští majitel při B2.
  * **INT13 — `latest_measurement_at`** v návratu syncu = nejnovější čas
    MĚŘENÍ v DB (tep / konec spánku). Watchdog `wearables.oura.ingest_stale`
    se podle něj řídí místo počtu přepsaných řádků.

Ref: docs/phase4/OURA-RING-INTEGRATION.md
"""
from datetime import date, datetime, timedelta, timezone
from typing import Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.oura_daily_readiness import OuraDailyReadiness
from models.oura_daily_sleep import OuraDailySleep
from models.oura_heartrate import OuraHeartrate
from services.oura_auth_service import get_valid_token
from utils.logging import get_logger
from utils.time_utils import (
    prague_date_range_to_utc,
    resolve_user_timezone,
    today_prague,
)

logger = get_logger(__name__)

OURA_BASE = "https://api.ouraring.com/v2/usercollection"

# Cooldown: minimum odstup mezi AUTOMATICKÝMI syncy (`force=False`).
# Kdy naposledy sync pro uživatele DOBĚHL (completed i partial; ⛔ ne chyba
# tokenu ani výjimka). Čte ho i `POST /oura/sync-if-stale` (U12, R5 B).
_last_sync_ts: dict[int, datetime] = {}

#: Výchozí cooldown automatického syncu (s) — dosavadní 1 h pro volající,
#: kteří parametr nepředají (beze změny chování).
DEFAULT_AUTO_COOLDOWN_SEC = 3600
#: ⭐ U12 / R5 A (18. 10. 2026): cooldown, který používá serverová smyčka
#: (`tasks/wearables_sync.py`, rychlý tik à 30 min i plný tik à 6 h).
#: 20 min < 30 min ⇒ ⛔ tik po 30 min se nikdy nepřeskočí; po ručním syncu
#: (`force=True`) přeskočí nejvýš jeden tik, data jsou ale už v DB.
OURA_AUTO_COOLDOWN_SEC = 20 * 60

# Pagination pojistka: 1 stránka HR ~ stovky bodů; 50 stránek pokryje i dlouhý
# backfill a zároveň zabrání nekonečné smyčce při rozbitém next_token.
MAX_PAGES = 50


async def sync_oura_data(
    db: AsyncSession,
    user_id: int,
    days_back: int = 3,
    force: bool = False,
    cooldown_sec: float = DEFAULT_AUTO_COOLDOWN_SEC,
) -> dict:
    """Pull Oura data for last N days. Upserts into DB.

    Returns summary dict with counts per category. Když některá kategorie selže,
    ``status="partial"`` + ``errors`` mapa (ostatní kategorie se i tak uloží).

    ``cooldown_sec`` (U12 / R5 A): minimální odstup automatického syncu
    (``force=False``) od posledního doběhlého. ``force=True`` ho obchází
    (ruční tlačítko, ``/sync-if-stale``) — beze změny.
    """
    # Cooldown check (skip for force/manual syncs)
    if not force:
        last = _last_sync_ts.get(user_id)
        if last and (datetime.now(timezone.utc) - last).total_seconds() < cooldown_sec:
            # `reason` zůstává pro výchozí 1 h doslovně (starší logy / testy).
            if cooldown_sec == DEFAULT_AUTO_COOLDOWN_SEC:
                return {"status": "skipped", "reason": "cooldown (1h)"}
            return {"status": "skipped",
                    "reason": f"cooldown ({int(cooldown_sec // 60)} min)"}

    token = await get_valid_token(db, user_id)
    if not token:
        # ⭐ 2026-09-04: rozliš „nikdy nepřipojeno" (klid, tohle je normální stav
        # u většiny uživatelů) od „token je uložený, ale obnova selhala" (to je
        # PORUCHA — Oura refresh token je jednorázový, takže jeden nezapsaný
        # refresh = mrtvé spojení navždy a jediná náprava je znovupřipojení).
        # ⛔ Bez tohohle rozlišení by WARNING v scheduleru chodil každých 6 h i
        # všem, kdo Ouru nikdy neměli → šum, který se naučí ignorovat.
        # `reason` je aditivní klíč; starší APK ho ignoruje.
        from models.oura_token import OuraToken
        has_token_row = (await db.execute(
            select(OuraToken.id).where(OuraToken.user_id == user_id)
        )).scalar() is not None
        if has_token_row:
            logger.warning("oura.sync_token_invalid", user_id=user_id)
            return {
                "status": "error", "reason": "token_invalid",
                "message": "Platnost připojení k Oura vypršela",
            }
        return {
            "status": "error", "reason": "not_connected",
            "message": "Oura not connected or token expired",
        }

    headers = {"Authorization": f"Bearer {token}"}
    # TIMEZONE-FIX D3 2026-07: lokální dnešek, ne serverový (UTC) den. Na UTC
    # serveru je mezi lokální půlnocí a 01:00/02:00 date.today() ještě VČEREJŠÍ
    # datum → "dnes" rozsah by byl špatně. start_date/end_date jsou date-only ISO
    # pro Oura daily endpointy (sleep/readiness/spo2).
    # TZ-PACIENT (2026-09-22): lokální = zóna PACIENTA z profilu, ne natvrdo
    # Praha. Oura sama vrací noc podle zóny prstenu; kdybychom si okno řezali
    # v Praze a pacient spal v Tokiu, poslední noc by do okna nespadla vůbec.
    # ⛔ Jediný zdroj zóny = `resolve_user_timezone`.
    # Fail-safe: profil bez zóny → Europe/Prague → okno BEZE ZMĚNY.
    _user_tz = await resolve_user_timezone(db, user_id)
    _end_d = today_prague(_user_tz)
    _start_d = _end_d - timedelta(days=days_back)
    start_date = _start_d.isoformat()
    end_date = _end_d.isoformat()
    # HR endpoint chce datetime okno → poskládej ho z LOKÁLNÍCH půlnocí
    # převedených na UTC (ne UTC den — ten v létě rozřízne lokální den).
    _hr_start_utc, _hr_end_utc = prague_date_range_to_utc(_start_d, _end_d, tz=_user_tz)

    results = {"sleep": 0, "readiness": 0, "heartrate": 0, "spo2": 0}
    errors: dict[str, str] = {}
    # AUD8-026: sdílená mapa `date -> OuraDailySleep` mezi sleep a SpO2 větví.
    # Session má autoflush=False → SpO2 SELECT by nově vytvořené (pending) řádky
    # spánku NEVIDĚL a SpO2 by se tiše nezapsalo (status by přesto byl completed).
    sleep_by_day: dict = {}
    # INT02: dny, jejichž UŽ ULOŽENÉ `score` je historická připravenost
    # (zapsal ho kód před 2026-09-26). ⛔ Ty se nepřepisují (jen dopředu).
    legacy_score_days: set = set()

    async with httpx.AsyncClient(timeout=30.0) as client:
        # 1. Sleep (detailed — contains temperature, HRV, phases)
        results["sleep"], _e = await _sync_sleep(
            client, db, user_id, headers, start_date, end_date,
            sleep_by_day=sleep_by_day, legacy_score_days=legacy_score_days,
        )
        if _e:
            errors["sleep"] = _e

        # 1b. INT02: skóre SPÁNKU z /daily_sleep (⛔ ne readiness).
        # Počet se nepřičítá do `results` (tvar odpovědi beze změny) — řádky
        # spánku už započítal krok 1; chyba se ale hlásí (status partial).
        _n_ds, _e = await _sync_daily_sleep(
            client, db, user_id, headers, start_date, end_date,
            sleep_by_day=sleep_by_day, legacy_score_days=legacy_score_days,
        )
        if _e:
            errors["daily_sleep"] = _e

        # 2. Daily Readiness
        results["readiness"], _e = await _sync_readiness(
            client, db, user_id, headers, start_date, end_date,
        )
        if _e:
            errors["readiness"] = _e

        # 3. Heartrate (5-min intervals) — pražské denní okno v UTC ISO, paginováno
        results["heartrate"], _e = await _sync_heartrate(
            client, db, user_id, headers,
            _hr_start_utc.isoformat(), _hr_end_utc.isoformat(),
        )
        if _e:
            errors["heartrate"] = _e

        # 4. Daily SpO2 → update sleep records
        results["spo2"], _e = await _sync_spo2(
            client, db, user_id, headers, start_date, end_date,
            sleep_by_day=sleep_by_day,
        )
        if _e:
            errors["spo2"] = _e

    await db.commit()
    _last_sync_ts[user_id] = datetime.now(timezone.utc)

    status = "completed" if not errors else "partial"
    if errors:
        # Surface: chyba už NEzmizí v logu jako info; caller (scheduler/UI) ji vidí.
        logger.warning(
            "oura.sync_partial", user_id=user_id, days=days_back,
            errors=errors, **results,
        )
    else:
        logger.info("oura.sync_completed", user_id=user_id, days=days_back, **results)

    # INT13: čas posledního MĚŘENÍ (⛔ ne počet přepsaných řádků) pro watchdog.
    latest_at = None
    try:
        latest_at = await latest_oura_measurement_at(db, user_id, datetime.now(timezone.utc))
    except Exception as e:  # observabilita nesmí shodit sync
        logger.warning("oura.latest_measurement_failed", error=type(e).__name__)

    out = {"status": status, **results,
           "latest_measurement_at": latest_at.isoformat() if latest_at else None}
    if errors:
        out["errors"] = errors
    return out


async def latest_oura_measurement_at(
    db: AsyncSession, user_id: int, now: datetime,
) -> Optional[datetime]:
    """INT13: nejnovější čas MĚŘENÍ z Oury v DB (tep / konec spánku), ≤ ``now``.

    ⛔ Ne ``created_at`` a ⛔ ne počet zapsaných řádků — běžný sync přepisuje
    celé 7denní okno, takže „zapsal jsem řádky" platí i tehdy, když prsten
    týden nic nového neposlal.
    """
    from sqlalchemy import func

    candidates: list[datetime] = []
    for column, model in (
        (OuraHeartrate.timestamp, OuraHeartrate),
        (OuraDailySleep.bedtime_end, OuraDailySleep),
    ):
        value = (await db.execute(
            select(func.max(column)).where(model.user_id == user_id, column <= now)
        )).scalar()
        if isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            candidates.append(value.astimezone(timezone.utc))
    return max(candidates) if candidates else None


# ─── Stránkování denních endpointů (INT03) ─────────────────────────


async def _fetch_all_pages(
    client: httpx.AsyncClient,
    endpoint: str,
    headers: dict,
    params: dict,
) -> tuple[list, Optional[str]]:
    """Stáhne VŠECHNY stránky kolekce Oura (``next_token``).

    Vrací ``(položky, chyba)``. Při chybě na N-té stránce vrátí to, co už
    přišlo, SPOLU s chybou — volající to uloží a sync nahlásí ``partial``
    (⛔ nic se nezahodí a ⛔ nic se netváří jako „completed").
    Smyčka tokenu nebo vyčerpaný strop ``MAX_PAGES`` = chyba, ⛔ ne úspěch.
    """
    items: list = []
    seen_tokens: set = set()
    query = dict(params)
    for _page in range(MAX_PAGES):
        r = await client.get(f"{OURA_BASE}/{endpoint}", params=query, headers=headers)
        if r.status_code != 200:
            return items, f"http_{r.status_code}"
        body = r.json()
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, list):
            return items, "invalid_collection"
        items.extend(i for i in data if isinstance(i, dict))
        token = body.get("next_token")
        if not token:
            return items, None
        if not isinstance(token, str) or token in seen_tokens:
            logger.warning("oura.pagination_token_loop", endpoint=endpoint, pages=_page + 1)
            return items, "pagination_token_loop"
        seen_tokens.add(token)
        query = {**params, "next_token": token}
    logger.warning("oura.pagination_cap_hit", endpoint=endpoint, pages=MAX_PAGES)
    return items, "pagination_limit"


# ─── Sleep ─────────────────────────────────────────────────────────


def _is_legacy_readiness_score(rec) -> bool:
    """INT02: je UŽ ULOŽENÉ ``score`` historická připravenost?

    Starý kód (do 2026-09-26) plnil ``score`` z ``sleep.readiness.score``;
    ``raw_json`` je surová položka ``/sleep``, takže shoda = starý zápis.
    ⚠️ Nový řádek, jehož skóre spánku se náhodou rovná připravenosti, se
    tím taky „zamkne" — hodnota je v tu chvíli stejná, nic se neztratí.

    ⭐ O111 → C (V4-20, 2026-09-26): historii opravuje jednorázový skript
    ``scripts/oprava_oura_skore_spanku.py`` (záloha do
    ``score_legacy_readiness`` → přepis z ``/daily_sleep``). Řádek, který
    skript zpracoval (záloha vyplněná), už ⛔ NENÍ historická připravenost
    — sync ho smí aktualizovat jako každý jiný. Dokud skript neběžel, sync
    staré řádky dál ⛔ nepřepisuje (jejich oprava = záloha + výpis skriptu).
    """
    if getattr(rec, "score_legacy_readiness", None) is not None:
        return False
    score = getattr(rec, "score", None)
    if score is None:
        return False
    raw = getattr(rec, "raw_json", None)
    readiness = raw.get("readiness") if isinstance(raw, dict) else None
    if not isinstance(readiness, dict):
        return False
    return _safe_int(readiness.get("score")) == score


#: VINT-04 (N2 2026-09-28, 🗣️ Q-C3 A): okamžik nasazení backendu 1.31.0
#: (INT02 — skóre spánku z ``/daily_sleep``). ``docs/changelog/EVIDENCE-NASAZENI-SERVER.md``:
#: „2026-09-27 20:37 | 1.31.0" = místní čas (CEST) KONCE nasazení ⇒ 18:37 UTC.
#: Řádek založený v tu chvíli nebo později zapsal už nový kód ⇒ jeho ``score``
#: ⛔ NIKDY není historická připravenost. (Nepřesnost ve směru „dřív" je
#: bezpečná: řádky z mezidobí restart→18:37 se jen chovají jako dřív; historii
#: do 19:37 UTC zálohoval a opravil skript O111 — „0 k opravě".)
_LEGACY_SCORE_CUTOVER = datetime(2026, 9, 27, 18, 37, tzinfo=timezone.utc)


def _sync_zamkne_skore(rec) -> bool:
    """VINT-04: má SYNCHRONIZACE nechat uložené ``score`` beze změny?

    Zámek „starý formát" (``_is_legacy_readiness_score``) platí jen pro řádky
    založené PŘED nasazením 1.31.0 (``created_at < _LEGACY_SCORE_CUTOVER``).
    Dřív zamykal i nový řádek, jehož pravé skóre spánku se náhodou rovnalo
    připravenosti (83/83) ⇒ pozdější oprava skóre od Oury (58) se už nepřijala.

    ⛔ ``_is_legacy_readiness_score`` se NEMĚNÍ — sdílí ho skript O111
    (``scripts/oprava_oura_skore_spanku.py``), který hledá řádky k opravě
    bez ohledu na datum založení.
    Chybějící ``created_at`` (neuložený řádek) ⇒ původní chování.
    """
    created = getattr(rec, "created_at", None)
    if isinstance(created, datetime):
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if created >= _LEGACY_SCORE_CUTOVER:
            return False
    return _is_legacy_readiness_score(rec)


def _zalohuj_historickou_pripravenost(rec) -> None:
    """⭐ B8-OURA (nález 5 / NEW-INT-29-01, rozhodnutí O-B8-6 A, 1. 10. 2026):
    „záloha při zámku".

    Zámek (``_sync_zamkne_skore``) se zjistí PŘED přepsáním ``raw_json``.
    ``_sync_sleep`` pak ale ``raw_json`` přepíše novou položkou ``/sleep``
    (s jinou připraveností) ⇒ při DALŠÍM běhu ``_is_legacy_readiness_score``
    zámek už nepoznal a ``_sync_daily_sleep`` přepsal historické číslo
    skutečným skóre spánku ⛔ BEZ zálohy. Proto hned při zjištění zámku
    historické číslo zazálohovat do ``score_legacy_readiness`` — přesně jako
    skript O111 (``scripts/oprava_oura_skore_spanku.py``, O111 → C). V tomhle
    běhu se ``score`` nemění (den je v ``legacy_score_days``); v dalším je
    řádek „zálohovaný" ⇒ přepíše se skutečným skóre spánku (záloha + přepis,
    jen průběžně).

    ⛔ Existující zálohu NIKDY nepřepsat. ⛔ ``_is_legacy_readiness_score`` se
    nemění (sdílí ji skript O111). Řádky po cutoveru se sem nedostanou
    (``_sync_zamkne_skore`` je nezamyká — VINT-04).
    """
    if getattr(rec, "score_legacy_readiness", None) is None:
        rec.score_legacy_readiness = rec.score


async def _sync_sleep(
    client: httpx.AsyncClient,
    db: AsyncSession,
    user_id: int,
    headers: dict,
    start_date: str,
    end_date: str,
    sleep_by_day: Optional[dict] = None,
    legacy_score_days: Optional[set] = None,
) -> tuple[int, Optional[str]]:
    """Sync detailed sleep data (phases, HR, HRV, temperature).

    Vrací (count, error). INT03: stránkuje se (``_fetch_all_pages``).

    ``sleep_by_day`` (AUD8-026): volitelná mapa ``date -> OuraDailySleep``, kterou
    dodá volající a která se tady NAPLNÍ. Slouží ``_sync_spo2``, aby vůbec našel
    záznamy vytvořené v tomhle běhu (viz jeho docstring).

    INT02: ``score`` se tady ⛔ NEPLNÍ (``sleep.readiness.score`` je připravenost,
    ne skóre spánku). Skóre spánku doplní ``_sync_daily_sleep``. Do
    ``legacy_score_days`` se zapíšou dny, jejichž uložené ``score`` je ještě
    historická připravenost — zjišťuje se PŘED přepsáním ``raw_json``.
    """
    count = 0
    try:
        data, fetch_error = await _fetch_all_pages(
            client, "sleep", headers, {"start_date": start_date, "end_date": end_date},
        )
        if fetch_error and not data:
            logger.warning("oura.sleep_fetch_failed", error=fetch_error)
            return 0, fetch_error

        # Sync-fix 2026-07: Oura vraci VIC sessions/den (hlavni spanek + slofiky),
        # ale unikatni klic je (user_id, date). Musime per-den vybrat JEDNU session
        # (hlavni "long_sleep", jinak nejdelsi) a dedupovat i v ramci tohoto batche —
        # SELECT nevidi jeste neflushnute db.add → jinak "duplicate key" crash.
        # AUD8-026: mapa se sdílí s _sync_spo2 (viz parametr sleep_by_day).
        _by_day: dict = sleep_by_day if sleep_by_day is not None else {}
        for item in data:
            day_str = item.get("day")
            if not day_str:
                continue
            day = date.fromisoformat(day_str)

            # Extract fields
            bedtime_start = _parse_ts(item.get("bedtime_start"))
            bedtime_end = _parse_ts(item.get("bedtime_end"))

            vals = {
                "oura_id": item.get("id"),
                # INT02: ⛔ žádné "score" z readiness — viz docstring.
                "total_sleep_seconds": item.get("total_sleep_duration"),
                "deep_sleep_seconds": item.get("deep_sleep_duration"),
                "rem_sleep_seconds": item.get("rem_sleep_duration"),
                "light_sleep_seconds": item.get("light_sleep_duration"),
                "awake_seconds": item.get("awake_time"),
                "bedtime_start": bedtime_start,
                "bedtime_end": bedtime_end,
                "average_heart_rate": _safe_float(item.get("average_heart_rate")),
                "lowest_heart_rate": _safe_int(item.get("lowest_heart_rate")),
                "average_hrv": _safe_float(item.get("average_hrv")),
                "temperature_deviation": _safe_float(
                    item.get("readiness", {}).get("temperature_deviation")
                ),
                "temperature_trend_deviation": _safe_float(
                    item.get("readiness", {}).get("temperature_trend_deviation")
                ),
                "raw_json": item,
            }

            # Najdi/zaloz zaznam pro tento den JEN JEDNOU (chrani pred duplicate key)
            rec = _by_day.get(day)
            if rec is None:
                existing = await db.execute(
                    select(OuraDailySleep).where(
                        OuraDailySleep.user_id == user_id,
                        OuraDailySleep.date == day,
                    )
                )
                rec = existing.scalar()
                if rec is None:
                    rec = OuraDailySleep(user_id=user_id, date=day)
                    db.add(rec)
                elif legacy_score_days is not None and _sync_zamkne_skore(rec):
                    # INT02: zjistit PŘED přepsáním raw_json níž.
                    # VINT-04: jen řádky založené před 1.31.0.
                    legacy_score_days.add(day)
                    _zalohuj_historickou_pripravenost(rec)
                _by_day[day] = rec

            # Aktualizuj JEN kdyz je tato session hlavni ("long_sleep") nebo delsi
            # nez dosud ulozena → slofiky neprepisou hlavni spanek.
            _tsd = item.get("total_sleep_duration") or 0
            _cur = rec.total_sleep_seconds or 0
            if item.get("type") == "long_sleep" or _tsd >= _cur:
                for k, v in vals.items():
                    if v is not None:
                        setattr(rec, k, v)

        count = len(_by_day)

    except Exception as e:
        logger.error("oura.sleep_sync_error", error=str(e))
        return count, str(e)

    # INT03: chyba na pozdější stránce ⇒ uložené zůstává, sync je partial.
    return count, fetch_error


async def _sync_daily_sleep(
    client: httpx.AsyncClient,
    db: AsyncSession,
    user_id: int,
    headers: dict,
    start_date: str,
    end_date: str,
    sleep_by_day: Optional[dict] = None,
    legacy_score_days: Optional[set] = None,
) -> tuple[int, Optional[str]]:
    """INT02: skóre SPÁNKU z ``/daily_sleep`` (top-level ``score``) → ``OuraDailySleep.score``.

    * Zapisuje se jen na řádek spánku téhož dne (z ``sleep_by_day`` nebo DB);
      den bez řádku spánku se jen spočítá a zaloguje (jako u SpO₂).
    * ⛔ JEN DOPŘEDU: den, jehož uložené ``score`` je historická připravenost
      (``legacy_score_days`` / ``_sync_zamkne_skore``), se ⛔ NEPŘEPISUJE.
      VINT-04: zámek jen pro řádky založené před nasazením 1.31.0.
      Historii opravuje se zálohou skript ``scripts/oprava_oura_skore_spanku.py``
      (O111 → C, V4-20).
    """
    count = 0
    skipped_no_row = 0
    skipped_legacy = 0
    _known = sleep_by_day if sleep_by_day is not None else {}
    _legacy = legacy_score_days if legacy_score_days is not None else set()
    try:
        data, fetch_error = await _fetch_all_pages(
            client, "daily_sleep", headers, {"start_date": start_date, "end_date": end_date},
        )
        if fetch_error and not data:
            logger.warning("oura.daily_sleep_fetch_failed", error=fetch_error)
            return 0, fetch_error

        for item in data:
            day_str = item.get("day")
            if not day_str:
                continue
            day = date.fromisoformat(day_str)
            score = _safe_int(item.get("score"))
            if score is None or not 0 <= score <= 100:
                continue

            rec = _known.get(day)
            if rec is None:
                existing = await db.execute(
                    select(OuraDailySleep).where(
                        OuraDailySleep.user_id == user_id,
                        OuraDailySleep.date == day,
                    )
                )
                rec = existing.scalar()
                if rec is not None and _sync_zamkne_skore(rec):  # VINT-04
                    _legacy.add(day)
                    _zalohuj_historickou_pripravenost(rec)  # B8-OURA
            if rec is None:
                skipped_no_row += 1
                continue
            if day in _legacy:
                skipped_legacy += 1
                continue
            rec.score = score
            count += 1

    except Exception as e:
        logger.error("oura.daily_sleep_sync_error", error=str(e))
        return count, str(e)

    if skipped_no_row or skipped_legacy:
        logger.info("oura.daily_sleep_skipped", user_id=user_id,
                    no_sleep_row=skipped_no_row, legacy_kept=skipped_legacy,
                    written=count)
    return count, fetch_error


# ─── Readiness ─────────────────────────────────────────────────────


async def _sync_readiness(
    client: httpx.AsyncClient,
    db: AsyncSession,
    user_id: int,
    headers: dict,
    start_date: str,
    end_date: str,
) -> tuple[int, Optional[str]]:
    count = 0
    try:
        # INT03: všechny stránky (dřív jen první).
        data, fetch_error = await _fetch_all_pages(
            client, "daily_readiness", headers,
            {"start_date": start_date, "end_date": end_date},
        )
        if fetch_error and not data:
            logger.warning("oura.readiness_fetch_failed", error=fetch_error)
            return 0, fetch_error

        _seen_days: dict = {}
        for item in data:
            day_str = item.get("day")
            if not day_str:
                continue
            day = date.fromisoformat(day_str)

            contributors = item.get("contributors", {})

            # INT03: stejný den na dvou stránkách ⇒ ⛔ druhý INSERT (autoflush=False
            # ⇒ SELECT pending řádek nevidí → duplicate key).
            rec = _seen_days.get(day)
            if rec is None:
                existing = await db.execute(
                    select(OuraDailyReadiness).where(
                        OuraDailyReadiness.user_id == user_id,
                        OuraDailyReadiness.date == day,
                    )
                )
                rec = existing.scalar()

            vals = {
                "oura_id": item.get("id"),
                "score": _safe_int(item.get("score")),
                "temperature_deviation": _safe_float(item.get("temperature_deviation")),
                "temperature_trend_deviation": _safe_float(
                    item.get("temperature_trend_deviation")
                ),
                "activity_balance": _safe_float(contributors.get("activity_balance")),
                "body_temperature": _safe_float(contributors.get("body_temperature")),
                "hrv_balance": _safe_float(contributors.get("hrv_balance")),
                "previous_day_activity": _safe_float(
                    contributors.get("previous_day_activity")
                ),
                "previous_night": _safe_float(contributors.get("previous_night")),
                "recovery_index": _safe_float(contributors.get("recovery_index")),
                "resting_heart_rate": _safe_float(
                    contributors.get("resting_heart_rate")
                ),
                "sleep_balance": _safe_float(contributors.get("sleep_balance")),
                "raw_json": item,
            }

            if rec:
                for k, v in vals.items():
                    if v is not None:
                        setattr(rec, k, v)
            else:
                rec = OuraDailyReadiness(user_id=user_id, date=day, **vals)
                db.add(rec)
            _seen_days[day] = rec

            count += 1

    except Exception as e:
        logger.error("oura.readiness_sync_error", error=str(e))
        return count, str(e)

    return count, fetch_error


# ─── Heartrate ─────────────────────────────────────────────────────


async def _sync_heartrate(
    client: httpx.AsyncClient,
    db: AsyncSession,
    user_id: int,
    headers: dict,
    start_datetime: str,
    end_datetime: str,
) -> tuple[int, Optional[str]]:
    # TIMEZONE-FIX D3 2026-07: start/end jsou UŽ hotové UTC ISO hranice pražského
    # dne (viz prague_date_range_to_utc v sync_oura_data). Dřív se okno skládalo
    # jako `YYYY-MM-DDT00:00:00+00:00` = UTC půlnoc → v létě rozříznutý pražský den.
    #
    # #222 PAGINATION: HR (5-min body) běžně přesáhne 1 stránku → procházej
    # `next_token` do vyčerpání. Dřív se ukládala jen 1. stránka = chybějící tep.
    count = 0
    params: dict = {"start_datetime": start_datetime, "end_datetime": end_datetime}
    try:
        for _page in range(MAX_PAGES):
            r = await client.get(
                f"{OURA_BASE}/heartrate", params=params, headers=headers,
            )
            if r.status_code != 200:
                logger.warning("oura.hr_fetch_failed", status=r.status_code)
                # Vrať dosud uložené + chybu (částečný úspěch při chybě na N-té stránce).
                return count, f"http_{r.status_code}"

            body = r.json()
            for item in body.get("data", []):
                ts = _parse_ts(item.get("timestamp"))
                bpm = _safe_int(item.get("bpm"))
                if not ts or not bpm:
                    continue

                # Check existing (avoid duplicates)
                existing = await db.execute(
                    select(OuraHeartrate.id).where(
                        OuraHeartrate.user_id == user_id,
                        OuraHeartrate.timestamp == ts,
                    )
                )
                if existing.scalar() is not None:
                    continue

                db.add(OuraHeartrate(
                    user_id=user_id,
                    timestamp=ts,
                    bpm=bpm,
                    source=item.get("source"),
                ))
                count += 1

            next_token = body.get("next_token")
            if not next_token:
                break
            # Další stránka: Oura chce `next_token` (okno zůstává pro jistotu).
            params = {
                "start_datetime": start_datetime,
                "end_datetime": end_datetime,
                "next_token": next_token,
            }
        else:
            # Vyčerpán strop stránek → uprav MAX_PAGES nebo zkrať okno.
            logger.warning("oura.hr_pagination_cap_hit", pages=MAX_PAGES, count=count)

    except Exception as e:
        logger.error("oura.hr_sync_error", error=str(e))
        return count, str(e)

    return count, None


# ─── SpO2 ──────────────────────────────────────────────────────────


async def _sync_spo2(
    client: httpx.AsyncClient,
    db: AsyncSession,
    user_id: int,
    headers: dict,
    start_date: str,
    end_date: str,
    sleep_by_day: Optional[dict] = None,
) -> tuple[int, Optional[str]]:
    """Sync SpO2 data — updates existing sleep records with spo2_average.

    AUD8-026 (2026-07-31, P2): SpO2 se zapisuje NA řádek spánku téhož dne. Řádky
    ale typicky vytvořil ``_sync_sleep`` o pár desítek řádků výš a session má
    ``autoflush=False`` (database.py) → SELECT níž je NEVIDĚL (jsou jen pending
    v identity mapě, ne v DB) a ``rec`` vyšel None. SpO2 se tiše nezapsalo,
    ``count`` zůstal 0, žádná chyba se nenahlásila → status ``completed``.
    Přesně na tenhle problém upozorňuje i komentář v ``_sync_sleep``.

    Řešení: ``sleep_by_day`` = mapa ``date -> OuraDailySleep``, kterou naplnil
    ``_sync_sleep`` v témže běhu; SELECT zůstává jako fallback pro dny, které
    tenhle běh nesyncoval. ZÁMĚRNĚ NE ``db.flush()`` — ten by při jakémkoli
    problému s pending řádky shodil i závěrečný ``commit`` celého syncu.

    Pozitivní detekce: dny, pro které SpO2 dorazilo, ale nemají kam se zapsat,
    se počítají a hlásí (``skipped_no_sleep_record``) — dřív byly neviditelné.
    """
    count = 0
    skipped = 0
    _known = sleep_by_day if sleep_by_day is not None else {}
    fetch_error: Optional[str] = None
    try:
        # INT03: všechny stránky (dřív jen první).
        data, fetch_error = await _fetch_all_pages(
            client, "daily_spo2", headers,
            {"start_date": start_date, "end_date": end_date},
        )
        if fetch_error == "http_401" and not data:
            # OURA-SPO2-FIX 2026-07: spravny scope je `spo2` (ne `spo2Daily`).
            # 401 zde = token nema udeleny SpO2 scope -> uzivatel musi znovu
            # propojit Ouru (nova consent obrazovka uz zada spravny `spo2`).
            # Není to tvrdá chyba syncu (ostatní data dorazí) → NEsurface jako error.
            logger.warning("oura.spo2_scope_not_authorized — skipping SpO2 (re-authorize; requires `spo2` OAuth scope)")
            return 0, None
        if fetch_error and not data:
            logger.warning("oura.spo2_fetch_failed", extra={"error": fetch_error})
            return 0, fetch_error

        for item in data:
            day_str = item.get("day")
            if not day_str:
                continue
            day = date.fromisoformat(day_str)

            spo2_pct = item.get("spo2_percentage", {})
            avg_spo2 = _safe_float(spo2_pct.get("average") if isinstance(spo2_pct, dict) else spo2_pct)
            if avg_spo2 is None:
                continue

            # AUD8-026: nejdřív řádky vytvořené/načtené v TOMHLE běhu (pending
            # v session — SELECT je při autoflush=False nevidí), teprve pak DB.
            rec = _known.get(day)
            if rec is None:
                existing = await db.execute(
                    select(OuraDailySleep).where(
                        OuraDailySleep.user_id == user_id,
                        OuraDailySleep.date == day,
                    )
                )
                rec = existing.scalar()
            if rec:
                rec.spo2_average = avg_spo2
                count += 1
            else:
                # Legitimní případ (den bez spánkového záznamu), ale i příznak
                # regrese — proto se počítá a loguje, ne mlčí.
                skipped += 1

    except Exception as e:
        logger.error("oura.spo2_sync_error", error=str(e))
        return count, str(e)

    if skipped:
        logger.warning("oura.spo2_skipped_no_sleep_record",
                       user_id=user_id, skipped=skipped, written=count)
    return count, fetch_error


# ─── Helpers ───────────────────────────────────────────────────────


def _parse_ts(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    try:
        return datetime.fromisoformat(val)
    except (ValueError, TypeError):
        return None


def _safe_int(val) -> Optional[int]:
    if val is None:
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


def _safe_float(val) -> Optional[float]:
    if val is None:
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None

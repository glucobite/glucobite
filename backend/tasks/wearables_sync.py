"""Wearables sync monitor — background task (2026-07).

Keeps wearable data current WITHOUT manual runs:
- **Oura**: pulls the last few days via the Oura API (``sync_oura_data``). Skips
  silently for users who aren't connected (returns a status dict, no exception).
- **Garmin**: the server-side Garmin login does NOT work (SSO change 03/2026) —
  real-time data arrives from the user's Connect IQ watch widget into
  ``garmin_realtime_readings``. Here we only AGGREGATE those already-pushed
  readings into daily ``garmin_daily_data`` (pure SQL, no Garmin API call).

Pattern mirrors :mod:`tasks.recalc_monitor`: a thin scheduler loop that delegates
per-user work, each user + each source wrapped in try/except so one failure never
aborts the batch, and the loop body is guarded so it never crashes the app.
"""
from datetime import datetime, timezone
from typing import Dict

from utils.logging import get_logger

# O-01: observabilita scheduler smyček (in-memory registry stavu).
from tasks.task_registry import (
    TASK_WEARABLES,
    record_error,
    record_success,
    record_tick,
)

# S-01 (AUDIT-CODEX-3 2026-07): multi-instance koordinace scheduler smyček
# přes Postgres advisory lock (single instance = zámek vždy volný → no-op).
from utils.db_locks import scheduler_lock

# AUD8-035: signál pro graceful zastavení scheduler smyček při shutdownu.
from utils.tasks import scheduler_sleep, scheduler_stopping

logger = get_logger(__name__)

# ⭐ U12 / R5 A (majitel 18. 10. 2026, „R5 - A + B"): JEDNA smyčka, dva druhy
# tiku (⛔ ne druhá smyčka — dva souběžné syncy Oury téhož uživatele by se
# praly o upsert a dohled by musel znát novou úlohu):
#   * RYCHLÝ tik à 30 min — jen Oura, krátké okno 2 dny (dnešek + včerejšek:
#     noc i pozdní dopočet Oury), jen uživatelé s připojenou Ourou;
#   * PLNÝ tik à 6 h (každý 12. tik, i první po startu) — beze změny proti
#     dřívějšku: Oura 7 dní + agregace Garminu + Garmin watchdog + kontrola
#     souhlasu `zkontroluj_a_nahlas` (⛔ jen tady — nemá throttle, à 30 min
#     by dělala 12× víc WARNINGů).
# Dřív (do 1.40.x) tikalo vše à 6 h ⇒ data z Oury čekala až 6 h, dokud
# uživatel neťukl „Synchronizovat" (`docs/NAVRH-OURA-SYNC-2026-10-18.md`).
# Karta „⏰ Plánované úlohy" ukazuje dál `wearables_sync`, jen s intervalem
# 30 min (`record_tick(..., interval_sec=CHECK_INTERVAL_SEC)`).
OURA_FAST_INTERVAL_SEC = 30 * 60  # 30 min
FULL_TICK_INTERVAL_SEC = 6 * 60 * 60  # 6 hours
CHECK_INTERVAL_SEC = OURA_FAST_INTERVAL_SEC  # interval smyčky (= rychlý tik)
#: Každý kolikátý tik je plný (6 h / 30 min = 12). První tik po startu je plný.
FULL_TICK_EVERY = FULL_TICK_INTERVAL_SEC // CHECK_INTERVAL_SEC
OURA_FAST_DAYS_BACK = 2
OURA_FULL_DAYS_BACK = 7

# ── POZITIVNÍ DETEKCE OURY (2026-09-07) ──────────────────────────────────────
# ⭐ TENTÝŽ VZOR JAKO `tasks/libre_sync.py:_check_ingest_health` — ⛔ žádný
# druhý mechanismus. Smyčka se dívá na SVŮJ VLASTNÍ VÝSLEDEK a po dost dlouhém
# tichu o něm nahlas řekne; do dohledu se to dostane běžnou cestou
# (`logger.error` → telemetrie → `/errors` → notifikace „nová chyba").
#
# ⛔⛔ PROČ TO NESTAČILO MÍT V `record_success`: 1.–4. 9. 2026 byl backend tři
# dny slepý a karta „⏰ Plánované úlohy" svítila zeleně. `record_success` se
# totiž volá vždycky, když smyčka NEVYHODÍ VÝJIMKU — a Oura vrací poruchu
# NÁVRATOVOU HODNOTOU (`{"status": "error"}`), ne výjimkou. Zelená byla tedy
# správná odpověď na špatnou otázku („žije smyčka?" místo „tečou data?").
#
# ⚠️ KOTVA JE „KOLIK ŘÁDKŮ TIK ZAPSAL", ⛔ ne „status == ok". Přesně to je ten
# rozdíl, na kterém výpadek 1.–4. 9. propadl: `sync_oura_data` může vrátit
# `status="completed"` a přitom `sleep=readiness=heartrate=spo2=0` (Oura
# odpověděla 200 s prázdným `data`). Status by tedy watchdog uspal; počet
# zapsaných řádků ne. Zdravý běh přepisuje celé 7denní okno, takže počet je
# za normálního provozu VŽDY > 0.
#
# ⭐ PRÁH Z KADENCE, ⛔ ne z hlavy: smyčka běží à 6 h a prsten se synchronizuje
# ráno ⇒ normálně < 24 h. 48 h přežije jedno vynechání a druhé ohlásí (tatáž
# logika jako `NAS_COPY_STALE_AFTER_HOURS` v dohledu).
OURA_INGEST_STALE_AFTER_SEC = 48 * 60 * 60
# Aby jeden trvalý výpadek nedělal řádek při každém tiku (à 6 h).
OURA_STALE_LOG_THROTTLE_SEC = 12 * 60 * 60

_last_run: Dict[int, datetime] = {}
#: Kdy naposledy tik pro uživatele SKUTEČNĚ zapsal aspoň jeden řádek z Oury.
#: INT13 (V4-H 2026-09-26): když sync vrací ``latest_measurement_at``, znamená
#: tohle „kdy naposledy se POSUNUL čas posledního měření" (⛔ ne „kdy se
#: přepsaly staré dny v 7denním okně").
_last_oura_rows: Dict[int, datetime] = {}
#: INT13: poslední viděný čas MĚŘENÍ z Oury (watermark) per uživatel.
_last_oura_watermark: Dict[int, datetime] = {}
#: Kdy jsme naposledy o stárnutí křičeli (throttle).
_last_oura_stale_log: Dict[int, datetime] = {}

#: Kategorie, jejichž počty `sync_oura_data` vrací. Když je součet 0, tik
#: neudělal nic — i kdyby se tvářil jako „completed".
_OURA_ROW_KEYS = ("sleep", "readiness", "heartrate", "spo2")


def _oura_rows_written(res: dict) -> int:
    """Kolik řádků tenhle tik reálně zapsal. Neznámý tvar → 0 (⛔ ne „ok")."""
    total = 0
    for key in _OURA_ROW_KEYS:
        value = res.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            total += value
    return total


def _parse_watermark(value) -> datetime | None:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value:
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _oura_made_progress(user_id: int, res: dict) -> bool:
    """INT13: přiteklo NOVÉ měření?

    * Sync vrací ``latest_measurement_at`` (od V4-H) ⇒ pokrok = watermark se
      posunul dopředu. Přepsání starých dnů v 7denním okně ⛔ NENÍ pokrok —
      přesně tím dřív watchdog odsouval ``ingest_stale`` o dny.
      První viděný watermark (restart procesu) = začátek měření.
    * Starý tvar (klíč chybí — výjimka, chyba tokenu, starší kód) ⇒ původní
      kotva „zapsal aspoň jeden řádek".
    """
    if "latest_measurement_at" not in res:
        return _oura_rows_written(res) > 0
    wm = _parse_watermark(res.get("latest_measurement_at"))
    if wm is None:
        return False  # Oura nikdy nic nenaměřila ⇒ ⛔ není pokrok
    prev = _last_oura_watermark.get(user_id)
    _last_oura_watermark[user_id] = wm if prev is None or wm > prev else prev
    return prev is None or wm > prev


def _check_oura_ingest_health(user_id: int, res: dict, now: datetime) -> None:
    """POZITIVNÍ detekce: „teče Oura do DB?" — ⛔ ne „přišla chyba?".

    Hlásí ERROR jen tehdy, když je **důvod čekat data**: uživatel má Ouru
    připojenou. Kdo ji nikdy nepřipojil (``reason == "not_connected"``), žádná
    data dodat nemá a mlčení je správná odpověď — jinak by watchdog vyl všem
    a naučili bychom se ho ignorovat (tatáž úvaha jako ``sensor_present``
    u Libre).
    """
    status = res.get("status")
    reason = res.get("reason")

    # ⛔ Ouru nemá → nic se nečeká, měření se ani nezakládá.
    if status == "error" and reason == "not_connected":
        _last_oura_rows.pop(user_id, None)
        _last_oura_stale_log.pop(user_id, None)
        _last_oura_watermark.pop(user_id, None)
        return
    # Cooldown v `sync_oura_data` (smyčka 20 min) — tik vědomě nic nedělal.
    # ⛔ Nezapočítává se ani jako úspěch, ani jako mlčení.
    if status == "skipped":
        return

    # INT13: pokrok = nové MĚŘENÍ (watermark), ⛔ ne přepsané staré dny.
    if _oura_made_progress(user_id, res):
        _last_oura_rows[user_id] = now
        _last_oura_stale_log.pop(user_id, None)
        return

    last_ok = _last_oura_rows.get(user_id)
    if last_ok is None:
        # Po restartu procesu nemáme referenci → ber první tik jako začátek
        # měření (jinak by watchdog vystřelil hned po deployi).
        _last_oura_rows[user_id] = now
        return
    stale_sec = (now - last_ok).total_seconds()
    if stale_sec < OURA_INGEST_STALE_AFTER_SEC:
        return

    last_log = _last_oura_stale_log.get(user_id)
    if last_log and (now - last_log).total_seconds() < OURA_STALE_LOG_THROTTLE_SEC:
        return
    _last_oura_stale_log[user_id] = now
    logger.error(
        "wearables.oura.ingest_stale", user_id=user_id,
        stale_sec=int(stale_sec), last_status=status, last_reason=reason,
        latest_measurement_at=res.get("latest_measurement_at"),
    )


# ── POZITIVNÍ DETEKCE GARMINU (2026-09-09, rozbor tří stavů B-24) ────────────
# ⭐ Protějšek `_check_oura_ingest_health` pro Garmin CIQ. Stav ⛔ „hodinky
# spárované, ale nic nechodí" byl serverově NEVIDITELNÝ (mobil ho kryl jen přes
# `ever`, což po odpojení lhalo opačně). Kotva je v DB, ne v paměti procesu:
#   connected  = aktivní device token (registr: `garmin.detect_connected`)
#   last_data  = max(garmin_realtime_readings.timestamp)  (registr: anchor)
#   since      = min(created_at) aktivních tokenů (registr: `connected_since`)
#   last_seen  = device_tokens.last_seen_at — hodinky se OZÝVAJÍ (ping), i když
#                metriky nejdou → jiný stav než „hodinky mlčí“ (rozbor B-02)
# ⛔ Kdo Garmin nemá (žádný aktivní token) → nic se nečeká, měření se nezakládá.
# ⚠️ Práh 48 h jako u Oury: hodinky bez dosahu přes víkend nesmí křičet; po
# 48 h bez jediného vzorku už jde o poruchu (widget stojí / token mrtvý).
GARMIN_INGEST_STALE_AFTER_SEC = 48 * 60 * 60
GARMIN_STALE_LOG_THROTTLE_SEC = 12 * 60 * 60
_last_garmin_stale_log: Dict[int, datetime] = {}


def classify_garmin_ingest(*, connected: bool, last_data: datetime | None,
                           since: datetime | None, now: datetime) -> tuple[str, int]:
    """⭐ Čistá funkce (testovatelná): ``(stav, stáří_s)``.

    * ``not_connected`` — nemá hodinky → ⛔ nic se nehlásí,
    * ``ok``            — data < práh,
    * ``stale``         — data chodila, teď > práh (⛔ porucha),
    * ``never_arrived`` — spárováno > práh, nikdy nic (⛔ porucha),
    * ``pending``       — spárováno čerstvě, ještě nic (nehlásit).
    """
    if not connected:
        return "not_connected", 0
    if last_data is not None:
        age = int((now - last_data).total_seconds())
        return ("stale" if age >= GARMIN_INGEST_STALE_AFTER_SEC else "ok"), age
    if since is not None:
        age = int((now - since).total_seconds())
        return ("never_arrived" if age >= GARMIN_INGEST_STALE_AFTER_SEC else "pending"), age
    return "pending", 0


async def _check_garmin_ingest_health(db, user_id: int, now: datetime) -> str | None:
    """POZITIVNÍ detekce: „teče Garmin do DB?" — ⛔ ne „přišla chyba?".
    Vrací stav (pro testy); ERROR do logu jen pro ⛔ stavy, s throttlem."""
    from sqlalchemy import func, select

    from models.device_token import DeviceToken
    from services import wearable_source_registry as _wsr

    spec = _wsr.spec_for("garmin")
    connected = bool(await spec.detect_connected(db, user_id))
    if not connected:
        _last_garmin_stale_log.pop(user_id, None)
        return "not_connected"
    last_data, _anchor = await spec.freshness.anchor(db, user_id)
    since = await spec.connected_since(db, user_id) if spec.connected_since else None
    state, age = classify_garmin_ingest(connected=True, last_data=last_data,
                                        since=since, now=now)
    if state not in ("stale", "never_arrived"):
        _last_garmin_stale_log.pop(user_id, None)
        return state
    last_log = _last_garmin_stale_log.get(user_id)
    if last_log and (now - last_log).total_seconds() < GARMIN_STALE_LOG_THROTTLE_SEC:
        return state
    _last_garmin_stale_log[user_id] = now
    # Ozývají se hodinky vůbec? (token ping ≠ data) — rozliší widget bez
    # metrik od hodinek mimo dosah / bez sítě.
    last_seen = (await db.execute(
        select(func.max(DeviceToken.last_seen_at)).where(
            DeviceToken.user_id == user_id,
            DeviceToken.device_type == "garmin_ciq",
            DeviceToken.revoked_at.is_(None),
        )
    )).scalar()
    seen_age = int((now - last_seen).total_seconds()) if last_seen else None
    logger.error(
        "wearables.garmin.ingest_stale", user_id=user_id, state=state,
        stale_sec=age, last_seen_sec=seen_age,
        watch_pinging=(seen_age is not None and seen_age < GARMIN_INGEST_STALE_AFTER_SEC),
    )
    return state


async def _sync_user_oura(user_id: int, *, days_back: int, plny: bool) -> dict:
    """Oura pull jednoho uživatele ve VLASTNÍ session + watchdog toku dat.

    ⛔ Nikdy nevyhazuje (každý uživatel i zdroj zvlášť v try/except).
    ``plny`` jen řídí hlasitost logu úspěchu (rychlý tik à 30 min = DEBUG,
    ať INFO log nenaroste 12×); WARNING/ERROR jsou v obou tikách stejné.
    """
    from database import AsyncSessionLocal

    # ⭐ `res` se zakládá PŘED `try`, aby watchdog níž viděl i běh, který
    # skončil výjimkou (vzor `tasks/libre_sync.py:_sync_user`). Výjimka je pro
    # tok dat totéž co „nic nepřiteklo" — ⛔ nesmí ho uspat tím, že se přeskočí.
    res: dict = {"status": "exception"}
    try:
        from services.oura_sync_service import OURA_AUTO_COOLDOWN_SEC, sync_oura_data
        async with AsyncSessionLocal() as db:
            res = await sync_oura_data(
                db, user_id, days_back=days_back,
                cooldown_sec=OURA_AUTO_COOLDOWN_SEC,  # U12: 20 min < tik 30 min
            )
            # ⭐ 2026-09-04: SELHÁNÍ MUSÍ BÝT VIDĚT. Dřív se i `status=error`
            # (mrtvý token) a `status=partial` (spadlý endpoint Oury, prošlé
            # členství → 403) logovalo jako INFO, tedy nedohledatelně mezi vším
            # ostatním — a scheduler přitom hlásil úspěch (record_success).
            # ⛔ „not_connected" NENÍ porucha (uživatel Ouru prostě nemá) →
            # zůstává INFO, ať WARNING nezešediví.
            _status = res.get("status")
            _reason = res.get("reason")
            _failed = _status == "partial" or (
                _status == "error" and _reason != "not_connected")
            _ok_log = logger.info if plny else logger.debug
            (logger.warning if _failed else _ok_log)(
                "wearables.oura.done", user_id=user_id,
                status=_status, reason=_reason, errors=res.get("errors"),
                days_back=days_back)
    except Exception as e:
        logger.error("wearables.oura.error", user_id=user_id, error=str(e)[:200])
        res = {"status": "exception", "reason": type(e).__name__}
    # ⭐ 2026-09-07: „tik doběhl" ⛔ ≠ „data přitekla" — viz
    # `_check_oura_ingest_health`. Observabilita nikdy neshodí sync.
    # U12: watchdog běží v každém tiku; práh 48 h i throttle 12 h jsou v ČASE,
    # ⛔ ne v počtu tiků ⇒ rychlejší tik nepřidá ani řádek ERROR navíc.
    try:
        _check_oura_ingest_health(user_id, res, datetime.now(timezone.utc))
    except Exception:
        pass
    return res


async def _sync_user_wearables(user_id: int) -> None:
    """PLNÝ tik jednoho uživatele: Oura (7 dní) + Garmin real-time→daily
    agregace + Garmin watchdog, each in its OWN DB session + try/except (one
    failure never blocks the other)."""
    from database import AsyncSessionLocal

    # --- Oura: pull last 7 days (no-op if not connected / on cooldown) -------
    await _sync_user_oura(user_id, days_back=OURA_FULL_DAYS_BACK, plny=True)

    # --- Garmin: aggregate real-time (CIQ widget) → daily. Pure SQL, no API. --
    try:
        from config import settings
        from services.garmin_service import GarminService
        key = settings.cred_encryption_key
        if key:
            async with AsyncSessionLocal() as db:
                # AUD8-028 (2026-08): bez `days` = INKREMENTÁLNĚ přes watermark
                # (garmin_ciq_agg_state). Dřív se tady každých 6 h přepočítávala
                # CELÁ historie per-minutových vzorků.
                res = await GarminService(db, key).aggregate_realtime_to_daily(user_id)
                # TZ-PACIENT (2026-09-23): zóna, ve které se lámal den, jde
                # do logu — ať je vidět, kdy jel doložený fallback Praha.
                logger.info("wearables.garmin_agg.done", user_id=user_id,
                            days=res.get("days_written"),
                            tz=res.get("tz"), tz_source=res.get("tz_source"))
    except Exception as e:
        logger.error("wearables.garmin_agg.error", user_id=user_id, error=str(e)[:200])

    # ⭐ 2026-09-09: Garmin watchdog „spárováno, ale neteče" (B-24). Vlastní
    # session, observabilita nikdy neshodí sync.
    try:
        async with AsyncSessionLocal() as db:
            await _check_garmin_ingest_health(db, user_id, datetime.now(timezone.utc))
    except Exception as e:
        logger.warning("wearables.garmin.watchdog_error", user_id=user_id, error=str(e)[:200])

    _last_run[user_id] = datetime.now(timezone.utc)


async def sync_all_wearables() -> int:
    """One tick — fan out wearables sync across all users. Returns users processed."""
    from sqlalchemy import select

    from database import AsyncSessionLocal
    from models.user import User

    async with AsyncSessionLocal() as db:
        # AUD7-018 (2026-07): syncuj wearables JEN aktivním účtům. Deaktivace
        # nastaví users.is_active=False (data_subject_service.deactivate); bez
        # filtru by na deaktivovaném účtu dál běžela integrace (Garmin/Oura…).
        result = await db.execute(
            select(User.id).where(User.is_active == True)  # noqa: E712
        )
        user_ids = [r[0] for r in result.fetchall()]

        # 🔴 AUD-07/2 dodělávka (15. 9. 2026): i tahle úloha se konečně ptá.
        # ⚠️ Tady je filtr JEŠTĚ hrubší než u Dexcomu/Libre — bere **všechny
        # aktivní účty**, ⛔ ne jen ty s připojeným zdrojem. ⇒ Hlásí to
        # u každého, komu chybí souhlas, i když zrovna žádný wearable nemá.
        # ⭐ To je záměr: je to nejlevnější způsob, jak se ten stav vůbec
        # dozvědět. ⛔ Sběr se ani tady nezastavuje (viz `consent_pro_ulohy`).
        from utils.consent_pro_ulohy import zkontroluj_a_nahlas

        for user_id in user_ids:
            await zkontroluj_a_nahlas(db, user_id, "wearables_sync")

    logger.info("wearables.batch_start", users=len(user_ids))
    processed = 0
    for user_id in user_ids:
        try:
            await _sync_user_wearables(user_id)
            processed += 1
        except Exception as e:
            logger.error("wearables.user.error", user_id=user_id, error=str(e)[:200])
    logger.info("wearables.batch_complete", processed=processed, total=len(user_ids))
    return processed


async def sync_oura_fast() -> int:
    """⭐ U12 / R5 A: RYCHLÝ tik — jen Oura, okno :data:`OURA_FAST_DAYS_BACK`
    dní, jen aktivní účty s uloženým Oura tokenem. ⛔ Bez Garminu a ⛔ bez
    kontroly souhlasu (ta zůstává v plném tiku — viz hlavička modulu).
    Vrací počet zpracovaných uživatelů.

    🔇 Výběr uživatelů je jen FILTR ŠUMU, ⛔ ne brána sběru (ta je jediná
    v ``oura_auth_service.get_valid_token``): vynechá tokeny zastavené
    odvoláním souhlasu (``is_active=False``) a jistě mrtvá spojení
    (``needs_reconnect``). Ty dál zpracuje plný tik à 6 h jako dřív (stejné
    WARNINGy jako dřív) — à 30 min by jen 12× víc opakovaly totéž.
    """
    from sqlalchemy import select

    from database import AsyncSessionLocal
    from models.oura_token import OuraToken
    from models.user import User
    from services.oura_auth_service import needs_reconnect

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(OuraToken)
            .join(User, User.id == OuraToken.user_id)
            .where(User.is_active == True)  # noqa: E712 — AUD7-018
            .where(OuraToken.is_active == True)  # noqa: E712 — jen filtr šumu
        )
        _now = datetime.now(timezone.utc)
        user_ids = sorted({
            t.user_id for t in result.scalars().all()
            if not needs_reconnect(t, _now)
        })

    processed = 0
    for user_id in user_ids:
        try:
            await _sync_user_oura(user_id, days_back=OURA_FAST_DAYS_BACK, plny=False)
            processed += 1
        except Exception as e:
            logger.error("wearables.user.error", user_id=user_id, error=str(e)[:200])
    logger.debug("wearables.oura_fast.batch_complete",
                 processed=processed, total=len(user_ids))
    return processed


def je_plny_tik(poradi: int) -> bool:
    """Tik číslo ``poradi`` (0 = první po startu) je plný? Každý
    :data:`FULL_TICK_EVERY`-tý, počínaje prvním (= chování před U12 po startu)."""
    return poradi % FULL_TICK_EVERY == 0


async def schedule_wearables_sync() -> None:
    """Main loop — runs every :data:`CHECK_INTERVAL_SEC` (30 min, U12); každý
    :data:`FULL_TICK_EVERY`-tý tik je plný (6 h). Start via
    ``start_scheduler`` at app startup (alongside the other monitors)."""
    logger.info("wearables_sync.started", interval_sec=CHECK_INTERVAL_SEC,
                full_interval_sec=FULL_TICK_INTERVAL_SEC)
    poradi = 0
    # AUD8-035: `while True` -> podmínka na signál vypínání. Právě běžící tik
    # DOBĚHNE a další už nezačne, takže se engine nedisposne pod rozdělanou
    # DB prací (viz utils/tasks.shutdown_scheduler_tasks).
    while not scheduler_stopping():
        plny = je_plny_tik(poradi)
        poradi += 1
        record_tick(TASK_WEARABLES, interval_sec=CHECK_INTERVAL_SEC)
        try:
            # S-01: pracuje jen instance, která získá advisory lock; ostatní
            # tento tik přeskočí (spí dál). Single instance zámek získá vždy.
            async with scheduler_lock(TASK_WEARABLES) as got_lock:
                if got_lock:
                    processed = await (sync_all_wearables() if plny
                                       else sync_oura_fast())
                else:
                    logger.info("wearables_sync.skip_locked")
                    processed = 0
            record_success(TASK_WEARABLES, processed=processed or 0)
        except Exception as e:
            record_error(TASK_WEARABLES, e)
            logger.error(f"wearables_sync.loop_error: {e}")
        # AUD8-035: interval, který se při vypínání probudí hned (jinak by se
        # podmínka while vyhodnotila až za minuty/hodiny → nutný cancel).
        await scheduler_sleep(CHECK_INTERVAL_SEC)

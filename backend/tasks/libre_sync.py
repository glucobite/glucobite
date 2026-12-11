"""LibreLinkUp (LLU) sync — background poller (2026-07, server REDUNDANCE).

Čte LibreLinkUp cloud a ukládá do ``glucose_readings`` (``source='libre_api'``),
paralelně k telefonní Libre cestě → Libre „běží dvakrát" jako Dexcom, server sbírá
24/7 nezávisle na telefonu (žádné díry pro model). Creds bere z DB
(``libre_connections``, Fernet-šifrované) — posílá je MOBIL přes
``POST /libre/connect`` nebo seed skript. **Fail-closed** bez
``cred_encryption_key`` nebo bez aktivního připojení.

Vzor: :mod:`tasks.dexcom_sync` — tenký loop, vše v try/except, nikdy neshodí app.
"""
from datetime import datetime, timezone
from typing import Dict

from utils.logging import get_logger

# O-01: observabilita scheduler smyček (in-memory registry stavu).
from tasks.task_registry import (
    TASK_LIBRE,
    record_error,
    record_success,
    record_tick,
)

# S-01: multi-instance koordinace scheduler smyček přes Postgres advisory lock
# (single instance = zámek vždy volný → no-op).
from utils.db_locks import scheduler_lock

# AUD8-035: signál pro graceful zastavení scheduler smyček při shutdownu.
from utils.tasks import scheduler_sleep, scheduler_stopping

logger = get_logger(__name__)

# Libre má novou hodnotu ~každou minutu (foreground kadence) → poll na 60s, aby
# serverová data byla hustá (projdou i 10min label práh v kontraktu), NE spoléhat
# na 15min graphData. Token cache v poller service drží re-login v mezích Abbott
# rate-limitu. TUNABLE: kdyby Abbott login rate-limitoval (llu_http_429/430/4xx),
# zvedni interval (např. 120–300 s) — dedup překryv s telefonem řeší idempotency.
CHECK_INTERVAL_SEC = 60

# ── POZITIVNÍ DETEKCE (2026-08-16) ───────────────────────────────────────────
# Pravidlo projektu: pojistka hlídá STAV („sbírá se to?"), ne příznak selhání.
# Poller od 8/2026 některé stavy ztišuje (viz `no_sensor_no_graph` v polleru) a
# `record_success(TASK_LIBRE)` se volá i tehdy, když KAŽDÝ uživatel selhal —
# smyčka totiž „doběhla bez výjimky". Dohled by tak viděl zdravý scheduler nad
# nulovým přísunem dat. Tenhle watchdog kouká na opačnou stranu: kdy naposledy
# se pro uživatele reálně povedlo stáhnout data.
#
# Práh je velkorysý (víc než výpadek Abbotta na pár minut), aby nebudil zbytečně.
INGEST_STALE_AFTER_SEC = 20 * 60
# Aby jeden trvalý výpadek nedělal řádek v logu každou minutu.
STALE_LOG_THROTTLE_SEC = 30 * 60
# P10: stavy výběru člověka z polleru (`libre_link_up_poller.PATIENT_STATUS_*`,
# zde doslovně, ať se modul polleru nenačítá při importu úlohy).
_PATIENT_STATUSES = frozenset({"patient_missing", "patient_selection_required"})

_last_run: Dict[int, datetime] = {}
#: Kdy naposledy sync pro uživatele SKUTEČNĚ prošel (status "ok").
_last_ok: Dict[int, datetime] = {}
#: Kdy jsme naposledy o staleness křičeli (throttle).
_last_stale_log: Dict[int, datetime] = {}


def _check_ingest_health(user_id: int, res: dict, now: datetime) -> None:
    """POZITIVNÍ detekce: „teče Libre do DB?" — ne „přišla chyba?".

    Hlásí ERROR jen tehdy, když je důvod čekat data: Abbott odpovídá a sám
    říká, že senzor JE (``sensor_present``). Když senzor není nalepený, žádná
    data přijít nemají a mlčení je správná odpověď — jinak by watchdog vyl
    celou dobu, co je majitel na jiném CGM (a naučili bychom se ho ignorovat).
    """
    status = res.get("status")
    if status == "ok":
        _last_ok[user_id] = now
        _last_stale_log.pop(user_id, None)
        return
    if status == "disabled":
        _last_ok.pop(user_id, None)
        return

    # P10 (PREDAT V1-G1, vlna V5-B): „člověk z LLU účtu zmizel" / „účet
    # sleduje víc lidí a nikdo nebyl vybrán" ⇒ server ⛔ NEBERE ŽÁDNÁ data
    # (INT01/Q16 B — nikdy nehádá jiného člověka). Tohle se nespraví samo
    # čekáním, takže ⭐ vlastní hlasitá událost HNED (ne obecné
    # `libre.ingest_stale` až po 20 min, kde se příčina ztratila v detailu).
    # Throttle sdílí s `ingest_stale` — po `ok` se vynuluje.
    if status in _PATIENT_STATUSES:
        last_log = _last_stale_log.get(user_id)
        if last_log and (now - last_log).total_seconds() < STALE_LOG_THROTTLE_SEC:
            return
        _last_stale_log[user_id] = now
        last_ok = _last_ok.get(user_id)
        logger.error(
            "libre.ingest_patient_missing", user_id=user_id,
            stale_sec=int((now - last_ok).total_seconds()) if last_ok else None,
            last_status=status, last_reason=res.get("reason"),
            last_stage=res.get("stage"),
        )
        return

    last_ok = _last_ok.get(user_id)
    if last_ok is None:
        # Po restartu procesu ještě nemáme referenci → ber první tik jako start
        # měření (jinak by watchdog vystřelil hned po deployi).
        _last_ok[user_id] = now
        return
    if (now - last_ok).total_seconds() < INGEST_STALE_AFTER_SEC:
        return

    # Senzor podle Abbotta NENÍ → očekávaný klid, nehlásíme (viz docstring).
    # Posunutím hodin zároveň zajistíme, že po nalepení nového senzoru se
    # měří čerstvých INGEST_STALE_AFTER_SEC, a ne dní, co byl majitel na jiném
    # CGM (jinak by watchdog vystřelil hned první minutu na Libre).
    if res.get("sensor_present") is False:
        _last_ok[user_id] = now
        return

    last_log = _last_stale_log.get(user_id)
    if last_log and (now - last_log).total_seconds() < STALE_LOG_THROTTLE_SEC:
        return
    _last_stale_log[user_id] = now
    logger.error(
        "libre.ingest_stale", user_id=user_id,
        stale_sec=int((now - last_ok).total_seconds()),
        last_status=status, last_reason=res.get("reason"),
        last_stage=res.get("stage"), sensor_present=res.get("sensor_present"),
    )


async def _sync_user(user_id: int, key: str) -> None:
    """Sync jednoho uživatele (creds z DB, dešifruje service)."""
    from database import AsyncSessionLocal
    from services.libre_link_up_poller import LibreLinkUpPoller

    res: dict = {"status": "exception"}
    try:
        async with AsyncSessionLocal() as db:
            res = await LibreLinkUpPoller(db, key).sync_from_db(user_id)
            logger.info("libre.tick.done", user_id=user_id,
                        status=res.get("status"), accepted=res.get("accepted"))
    except Exception as e:
        # NIKDY nelogovat creds → jen typ chyby.
        logger.error("libre.tick.error", user_id=user_id, error=type(e).__name__)
        res = {"status": "exception", "reason": type(e).__name__}
    now = datetime.now(timezone.utc)
    try:
        _check_ingest_health(user_id, res, now)
    except Exception:  # observabilita nikdy neshodí poller
        pass
    _last_run[user_id] = now


async def sync_all_libre() -> int:
    """Jeden tik — projde všechny uživatele s aktivním LLU připojením.
    Vrací počet synchronizovaných uživatelů (0 = feature vypnutá / nikdo)."""
    from config import settings

    # Generický app-wide klíč (fallback na legacy garmin) → nic nového do .env.
    key = settings.cred_encryption_key
    if not key:
        return 0  # feature vypnutá (fail-closed)

    from sqlalchemy import select

    from database import AsyncSessionLocal
    from models.libre_connection import LibreConnection
    from models.user import User

    from utils.consent_pro_ulohy import zkontroluj_a_nahlas

    async with AsyncSessionLocal() as db:
        # 🔴 SECOPS01 (audit 2026-09-23, vlna V5-B): jen AKTIVNÍ ÚČTY.
        # Deaktivovaný účet (``data_subject_service.deactivate``) se nemůže
        # přihlásit ani sběr sám zastavit — a server mu dřív dál stahoval
        # glykémie každých pár minut. Stejný filtr má ``wearables_sync``
        # (AUD7-018). ⭐ Deaktivace je VRATNÁ: připojení ani šifrované údaje
        # se nemění, po znovuaktivaci účtu sběr sám naváže.
        # ⛔ Tohle NENÍ zámek souhlasu: aktivní účet bez souhlasu se sbírá
        # dál (viz níž `zkontroluj_a_nahlas`) — alarmová cesta.
        result = await db.execute(
            select(LibreConnection.user_id)
            .join(User, User.id == LibreConnection.user_id)
            .where(
                LibreConnection.is_active == True,  # noqa: E712
                User.is_active == True,  # noqa: E712
            )
        )
        user_ids = [r[0] for r in result.fetchall()]

        # 🔴 AUD-07/2 dodělávka (15. 9. 2026) — viz `tasks/dexcom_sync.py`.
        # ⭐ Ptá se, ⛔ ale nezastavuje: ❔ NEVÍME ⇒ sbírej a řekni to nahlas.
        for user_id in user_ids:
            await zkontroluj_a_nahlas(db, user_id, "libre_sync")

    for user_id in user_ids:
        await _sync_user(user_id, key)
    return len(user_ids)


async def schedule_libre_sync() -> None:
    """Hlavní loop — každých :data:`CHECK_INTERVAL_SEC`. Start přes
    ``asyncio.create_task`` při startu aplikace."""
    logger.info("libre_sync.started", interval_sec=CHECK_INTERVAL_SEC)
    # AUD8-035: `while True` -> podmínka na signál vypínání. Právě běžící tik
    # DOBĚHNE a další už nezačne, takže se engine nedisposne pod rozdělanou
    # DB prací (viz utils/tasks.shutdown_scheduler_tasks).
    while not scheduler_stopping():
        record_tick(TASK_LIBRE, interval_sec=CHECK_INTERVAL_SEC)
        try:
            # S-01: pracuje jen instance, která získá advisory lock; ostatní
            # tento tik přeskočí. Single instance zámek získá vždy.
            async with scheduler_lock(TASK_LIBRE) as got_lock:
                if got_lock:
                    processed = await sync_all_libre()
                else:
                    logger.info("libre_sync.skip_locked")
                    processed = 0
            record_success(TASK_LIBRE, processed=processed or 0)
        except Exception as e:
            record_error(TASK_LIBRE, e)
            logger.error(f"libre_sync.loop_error: {e}")
        # AUD8-035: interval, který se při vypínání probudí hned (jinak by se
        # podmínka while vyhodnotila až za minuty/hodiny → nutný cancel).
        await scheduler_sleep(CHECK_INTERVAL_SEC)

"""Dexcom Share sync — background poller (2026-07, server ZÁLOHA).

Čte Dexcom Share cloud každých ~5 min a ukládá do ``glucose_readings``
(``source='dexcom_share'``), paralelně k Libre i k telefonní real-time cestě.
Creds bere z DB (``dexcom_connections``, Fernet-šifrované) — posílá je MOBIL přes
``POST /dexcom/connect``. **Fail-closed** bez ``DEXCOM_ENCRYPTION_KEY`` nebo bez
aktivního připojení.

Vzor: :mod:`tasks.wearables_sync` — tenký loop, vše v try/except, nikdy neshodí
aplikaci.
"""
from datetime import datetime, timezone
from typing import Dict

from utils.logging import get_logger

# O-01: observabilita scheduler smyček (in-memory registry stavu).
from tasks.task_registry import (
    TASK_DEXCOM,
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

# Dexcom Share má novou hodnotu ~každých 5 min → poll na stejné kadenci.
# Dedup (idempotency_key) řeší překryvy s telefonní cestou i mezi tiky.
CHECK_INTERVAL_SEC = 5 * 60

# ⌚ W-CIF 2 (23. 10. 2026, majitel: „zarovnat server i hodinky"): tik se ČASUJE
# na očekávaný příchod další hodnoty (poslední čtení + 5 min + rezerva na nahrání
# do Dexcom Share), ⛔ ne naslepo à 5 min. Dřív se nezarovnaný server a nezarovnané
# hodinky sčítaly na ~8 min zpoždění na zápěstí.
# ⭐ Pojistky (⛔ víc dotazů na Dexcom, než je nutné):
#   * hodnota mešká ⇒ další pokus za `ALIGN_RETRY_SEC`, ne hned;
#   * poslední čtení starší než `ALIGN_MAX_AGE_SEC` (senzor vypadl / nic nepřišlo)
#     ⇒ zpátky na klidných `CHECK_INTERVAL_SEC`;
#   * jakákoli chyba výpočtu ⇒ `CHECK_INTERVAL_SEC` (= chování před W-CIF 2).
ALIGN_UPLOAD_LAG_SEC = 45
ALIGN_RETRY_SEC = 60
ALIGN_MAX_AGE_SEC = 15 * 60
# ⭐ K-F9D-1 (majitel 3. 11. 2026): na JEDNU meškající hodnotu nejvýš tolik
# pokusů navíc (à `ALIGN_RETRY_SEC`); pak zpátky na `CHECK_INTERVAL_SEC`.
# Dřív se při zpoždění zkoušelo každou minutu až do `ALIGN_MAX_AGE_SEC`
# (≈ 9 dotazů navíc na Dexcom za jednu opožděnou hodnotu).
# ⛔ Hodnota se tím neztratí: každý tik stahuje historii 24 h
# (`sync_from_db(minutes=1440)`), opožděná hodnota přijde nejpozději dalším
# běžným tikem (≤ `CHECK_INTERVAL_SEC`). Telefonní real-time cesta a alarmy
# v telefonu na tomhle serverovém časování nezávisí.
ALIGN_MAX_EXTRA_POLLS = 2

_last_run: Dict[int, datetime] = {}
#: K-F9D-1: kolik pokusů navíc už dostala meškající hodnota — klíč =
#: (uživatel, čas jeho nejnovějšího čtení). Nová hodnota = nový klíč (počítá
#: se znovu od nuly); klíče, které už nejsou nejnovější, se mažou.
_extra_polls: Dict[tuple, int] = {}


def next_sleep_seconds(newest: list, now: datetime,
                       extra_polls: Dict[tuple, int] | None = None) -> int:
    """Kolik spát do dalšího tiku podle nejnovějších čtení Dexcomu (per uživatel).

    Čistá funkce (testy bez DB). Vrací vždy číslo v ``[ALIGN_RETRY_SEC,
    CHECK_INTERVAL_SEC]``; prázdný seznam ⇒ ``CHECK_INTERVAL_SEC``.

    ``newest``: položky ``datetime`` nebo ``(uživatel, datetime)``.
    ``extra_polls`` (K-F9D-1): stav počítadla pokusů navíc (smyčka předává
    modulový ``_extra_polls``; mění se na místě). ``None`` = bez paměti
    (jedno volání) — tvar výsledku pro jedno volání beze změny.
    """
    stav = {} if extra_polls is None else extra_polls
    best = CHECK_INTERVAL_SEC
    aktivni = set()
    for polozka in newest:
        if isinstance(polozka, tuple):
            uid, ts = polozka
        else:
            uid, ts = None, polozka
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        age = (now - ts).total_seconds()
        if age < 0 or age > ALIGN_MAX_AGE_SEC:
            continue
        klic = (uid, ts)
        aktivni.add(klic)
        wait = CHECK_INTERVAL_SEC + ALIGN_UPLOAD_LAG_SEC - age
        if wait >= ALIGN_RETRY_SEC:
            best = min(best, int(wait))  # ještě nemá přijít ⇒ zarovnaný tik
            continue
        # Hodnota je na řadě / mešká ⇒ pokus navíc, ale ⛔ víc než
        # ALIGN_MAX_EXTRA_POLLS na jednu hodnotu (K-F9D-1).
        if stav.get(klic, 0) < ALIGN_MAX_EXTRA_POLLS:
            stav[klic] = stav.get(klic, 0) + 1
            best = min(best, ALIGN_RETRY_SEC)
    for klic in [k for k in stav if k not in aktivni]:
        del stav[klic]
    return max(ALIGN_RETRY_SEC, min(CHECK_INTERVAL_SEC, best))


async def _newest_dexcom_readings() -> list[tuple]:
    """Čas nejnovějšího čtení `dexcom_share` u každého uživatele s aktivním připojením."""
    from sqlalchemy import func, select

    from database import AsyncSessionLocal
    from models.dexcom_connection import DexcomConnection
    from models.glucose_reading import GlucoseReading

    async with AsyncSessionLocal() as db:
        rows = await db.execute(
            select(GlucoseReading.user_id, func.max(GlucoseReading.timestamp))
            .join(DexcomConnection, DexcomConnection.user_id == GlucoseReading.user_id)
            .where(
                DexcomConnection.is_active == True,  # noqa: E712
                GlucoseReading.source == "dexcom_share",
                GlucoseReading.is_deleted.is_(False),
            )
            .group_by(GlucoseReading.user_id)
        )
        # K-F9D-1: (uživatel, nejnovější čas) — počítadlo pokusů je per uživatel.
        return [(r[0], r[1]) for r in rows.fetchall() if r[1] is not None]


async def _sync_user(user_id: int, key: str) -> None:
    """Sync jednoho uživatele (creds z DB, dešifruje service)."""
    from database import AsyncSessionLocal
    from services.dexcom_share_service import DexcomShareService

    try:
        async with AsyncSessionLocal() as db:
            res = await DexcomShareService(db, key).sync_from_db(user_id)
            logger.info("dexcom.tick.done", user_id=user_id,
                        status=res.get("status"), accepted=res.get("accepted"))
    except Exception as e:
        # NIKDY nelogovat creds → jen typ chyby.
        logger.error("dexcom.tick.error", user_id=user_id, error=type(e).__name__)
    _last_run[user_id] = datetime.now(timezone.utc)


async def sync_all_dexcom() -> int:
    """Jeden tik — projde všechny uživatele s aktivním Dexcom připojením.
    Vrací počet synchronizovaných uživatelů (0 = feature vypnutá / nikdo)."""
    from config import settings

    # Generický app-wide klíč (fallback na legacy garmin) → nic nového do .env.
    key = settings.cred_encryption_key
    if not key:
        return 0  # feature vypnutá (fail-closed)

    from sqlalchemy import select

    from database import AsyncSessionLocal
    from models.dexcom_connection import DexcomConnection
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
            select(DexcomConnection.user_id)
            .join(User, User.id == DexcomConnection.user_id)
            .where(
                DexcomConnection.is_active == True,  # noqa: E712
                User.is_active == True,  # noqa: E712
            )
        )
        user_ids = [r[0] for r in result.fetchall()]

        # 🔴 AUD-07/2 dodělávka (15. 9. 2026): úloha se konečně PTÁ na souhlas.
        # ⭐ Ale ⛔ NEZASTAVUJE se — u uživatele jen s Dexcomem je tenhle sběr
        # JEDINÝM zdrojem nočních alarmů, takže chybějící ŘÁDEK V DATABÁZI
        # (obnova staré zálohy, ruční zásah) by znamenal noc bez alarmů.
        # ⇒ ❔ NEVÍME ⇒ sbírej dál a **řekni to nahlas**.
        # ⚠️ Kdo souhlas VÝSLOVNĚ odvolá, ten už tady není — odvolání mu
        # nastavilo `is_active = False` (`services/integrations_disconnect`).
        for user_id in user_ids:
            await zkontroluj_a_nahlas(db, user_id, "dexcom_sync")

    for user_id in user_ids:
        await _sync_user(user_id, key)
    return len(user_ids)


async def schedule_dexcom_sync() -> None:
    """Hlavní loop — každých :data:`CHECK_INTERVAL_SEC`. Start přes
    ``asyncio.create_task`` při startu aplikace."""
    logger.info("dexcom_sync.started", interval_sec=CHECK_INTERVAL_SEC)
    # AUD8-035: `while True` -> podmínka na signál vypínání. Právě běžící tik
    # DOBĚHNE a další už nezačne, takže se engine nedisposne pod rozdělanou
    # DB prací (viz utils/tasks.shutdown_scheduler_tasks).
    while not scheduler_stopping():
        record_tick(TASK_DEXCOM, interval_sec=CHECK_INTERVAL_SEC)
        try:
            # S-01: pracuje jen instance, která získá advisory lock; ostatní
            # tento tik přeskočí (spí dál). Single instance zámek získá vždy.
            async with scheduler_lock(TASK_DEXCOM) as got_lock:
                if got_lock:
                    processed = await sync_all_dexcom()
                else:
                    logger.info("dexcom_sync.skip_locked")
                    processed = 0
            record_success(TASK_DEXCOM, processed=processed or 0)
        except Exception as e:
            record_error(TASK_DEXCOM, e)
            logger.error(f"dexcom_sync.loop_error: {e}")
        # ⌚ W-CIF 2: spánek zarovnaný na příchod další hodnoty (⛔ chyba ⇒ 5 min).
        sleep_s = CHECK_INTERVAL_SEC
        try:
            sleep_s = next_sleep_seconds(
                await _newest_dexcom_readings(), datetime.now(timezone.utc),
                _extra_polls,  # K-F9D-1: nejvýš 2 pokusy navíc na hodnotu
            )
        except Exception as e:  # noqa: BLE001
            logger.warning("dexcom_sync.align_failed", error=type(e).__name__)
        # AUD8-035: interval, který se při vypínání probudí hned (jinak by se
        # podmínka while vyhodnotila až za minuty/hodiny → nutný cancel).
        await scheduler_sleep(sleep_s)

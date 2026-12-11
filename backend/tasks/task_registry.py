"""O-01: In-memory registry stavu background scheduler smyček (observabilita).

Aplikace startuje ~10 background scheduler smyček přes ``asyncio.create_task``
(risk / post_meal / outcome / recalc / wearables / dexcom / libre / bolus_outcome
/ notification_outcome / proactive). Každá běží jako NESUPERVIZOVANÁ ``while True``
smyčka — doteď byl jejich stav neviditelný: provozovatel nepoznal, že recalc,
Dexcom poller nebo proactive-alert monitor týden tiše neběžel.

Tento modul drží PROCESNÍ (in-memory) snapshot liveness každé smyčky: kdy
naposledy startovala, tiknula, uspěla, selhala (sanitizovaně), kolik má po sobě
jdoucích selhání a kumulativní počet zpracovaných položek. Endpoint
``GET /api/health/ops`` čte :func:`snapshot`.

Design:
- Pouze in-memory. Stav se při restartu procesu vynuluje — což je záměr: čerstvý
  start je sám o sobě signál a nechceme kvůli pouhé liveness zavádět DB/tabulku.
- ``record_*`` NIKDY nevyhodí. Observabilita nesmí shodit monitor smyčku, proto
  je tělo každé funkce obalené v try/except, který chybu spolkne.
- Chyby se ukládají SANITIZOVANĚ — jen název třídy výjimky. Do ops statusu se
  NEDOSTANE žádné PHI, tokeny, DSN ani hodnoty glykémie (plný text výjimky
  zůstává jen v per-task ``logger.error`` logu, který se tímto modulem nemění).
- ``threading.Lock`` chrání multi-field zápisy, aby souběžný :func:`snapshot`
  nikdy neviděl polorozepsaný záznam (smyčky i endpoint běží na jednom event
  loopu, ale alembic check v endpointu jede v thread-poolu — lock je pojistka).
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Dict, List, Optional

from utils.logging import get_logger

logger = get_logger(__name__)

# --- Kanonické názvy monitorů (jediný zdroj pravdy; importují je tasky) -------
TASK_RISK = "risk_monitor"
TASK_OUTCOME = "outcome_monitor"
TASK_POST_MEAL = "post_meal_monitor"
TASK_RECALC = "recalc_monitor"
TASK_WEARABLES = "wearables_sync"
TASK_DEXCOM = "dexcom_sync"
TASK_LIBRE = "libre_sync"  # 2026-07: serverový LibreLinkUp poller (redundance Libre)
TASK_BOLUS_OUTCOME = "bolus_outcome_monitor"
TASK_NOTIFICATION_OUTCOME = "notification_outcome_monitor"
TASK_PROACTIVE = "proactive_alerts_monitor"
# 2026-07: SHADOW deployment „Modelu A" — izolovaný sběr predikce↔realita (user 1).
TASK_MODEL_SHADOW = "model_shadow"
# 2026-08: flush serverové telemetrie chyb (paměťový buffer → app_error_log).
# Je tady schválně: kdyby smyčka umřela, přestaly by přibývat serverové chyby
# a dohled by ukazoval prázdno — což vypadá jako „nic se nerozbilo".
# Registrace = pozitivní detekce („funguje sběr?"), viz
# docs/KB-PRAVIDLO-pozitivni-detekce-2026-07-30.md.
TASK_SERVER_ERROR_FLUSH = "server_error_flush"
# ⭐ NEW16 (V2b-A2, 2026-09-25, Q4 A 🔁): TÝDENNÍ přestavba historie jídel
# (14 dní zpět) — pojistka k přestavbě po každé změně (C04).
TASK_MEAL_PROTOCOL_REBUILD = "meal_protocol_rebuild_monitor"
# ⭐ F9 (23. 10. 2026): darování dat — chystá balíčky do odchozí složky
# (výchozí VYPNUTO ⇒ tik jen hlásí úspěch bez DB dotazu).
TASK_DONATION_EXPORT = "donation_export_monitor"

# Očekávaná množina monitorů — :func:`snapshot` z ní odvodí ``missing_tasks``
# (monitor, který nikdy netiknul → nejspíš se vůbec nespustil / spadl při importu
# před prvním tikem). Musí odpovídat startup() v main.py.
EXPECTED_TASKS: tuple[str, ...] = (
    TASK_RISK,
    TASK_OUTCOME,
    TASK_POST_MEAL,
    TASK_RECALC,
    TASK_WEARABLES,
    TASK_DEXCOM,
    TASK_LIBRE,
    TASK_BOLUS_OUTCOME,
    TASK_NOTIFICATION_OUTCOME,
    TASK_PROACTIVE,
    TASK_MODEL_SHADOW,
    TASK_SERVER_ERROR_FLUSH,
    TASK_MEAL_PROTOCOL_REBUILD,
    TASK_DONATION_EXPORT,
)

# Práh staleness: monitor je "stale", když od posledního ÚSPĚCHU uběhlo víc než
# násobek jeho intervalu (+ rezerva). Velkorysý násobek, aby běžný jitter nebo
# jeden dlouhý tik nefalšoval alarm.
_STALE_INTERVAL_MULTIPLIER = 2.5
_STALE_FLOOR_SEC = 120

# ── 2026-09-24: VÝSLEDKY (hit / miss / ❔ nevíme) ────────────────────────────
#
# ⭐⭐ *Alarm, jehož úspěšnost nikdo neměří, se nedá zlepšit — jen vypnout.*
#
# Do dneška registr uměl říct JEN „smyčka běží" (tick / success / error). ⛔ To,
# jestli byla upozornění TREFNÁ, se z něj přečíst ⛔ nedalo — per-notifikační
# ``notification_log.outcome`` sice existuje (píše ho
# ``tasks/notification_outcome_monitor``), ⛔ ale dohled ho nevidí a nikdo ho
# neagreguje. ⇒ ``record_outcome`` je PROCESNÍ součet těchže výsledků.
#
# ⭐ TŘI HODNOTY, ⛔ NE DVĚ. „Nevíme" ⛔ NENÍ „miss" — planý poplach a
# nevyhodnotitelný případ jsou různé odpovědi (táž doktrína jako
# ``utils/consent_pro_ulohy``: ✅ víme OK · ⚠️ víme problém · ❔ NEVÍME).
# 🪤 Kdyby ❔ spadlo do ⛔ „miss", vyrobil by výpadek CGM **statistiku o
# planých poplaších** — a někdo by podle ní alarmy utlumil.
OUTCOME_HIT = "hit"  # upozornění se naplnilo
OUTCOME_MISS = "miss"  # planý poplach
OUTCOME_UNKNOWN = "unknown"  # ❔ nevíme (chybí data / nezařaditelné) — ⛔ NE miss
_OUTCOME_VALUES: frozenset[str] = frozenset(
    (OUTCOME_HIT, OUTCOME_MISS, OUTCOME_UNKNOWN)
)

# ── 2026-09-24 (b): KTERÉ smyčky výsledek MĚŘÍ — jediný zdroj pravdy ────────
#
# ⭐ Rozhodnutí per smyčka (⛔ nepřidávat tam, kde se nic nepředpovídá):
#   ✅ notification_outcome_monitor — JEDINÁ smyčka, která vyhodnocuje
#      PŘEDPOVĚĎ/VAROVÁNÍ proti realitě (hypo/high/post_meal/proaktivní
#      alerty — všechny jdou přes `notification_log`, tj. i ty, které
#      vyvolal `proactive_alerts_monitor` nebo mobil po `post_meal_monitor`).
#   ⛔ outcome_monitor (meal protocols) — `success` je výsledek JÍDLA
#      (TIR/rescue/nadir po jídle), ⛔ ne trefnost žádné předpovědi. Špatný
#      den pacienta by se tu četl jako „smyčka se mýlí".
#   ⛔ bolus_outcome_monitor — návrh dávky ⛔ nic nepředpovídá; `outcome` je
#      dict metrik (hypo/TIR/delta) bez definice „trefná dávka". Vymyslet ji
#      = nový klinický práh v bolusové oblasti (⛔ pravidlo nesahat), a navíc by
#      pacientův override dávky padal na vrub návrhu.
#   ⛔ proactive_alerts_monitor / post_meal_monitor / risk_monitor — jsou
#      ALARMOVÁ CESTA (vyvolání/doručení). ⛔ Tam `record_outcome` ⛔ nepatří
#      (kotva v `tests/test_vysledek_upozorneni_2026_09_24.py`); jejich
#      výsledky se měří až o 90 min později v notification_outcome_monitor.
#   ⛔ model_shadow — regrese (predikce mmol/L vs. realita), MAE už má
#      vlastní karty na `/models`; „hit" by vyžadoval nový toleranční práh.
#   ⛔ recalc / wearables / dexcom / libre / server_error_flush — ingest,
#      ⛔ nic nepředpovídají.
# ``snapshot()`` z toho odvodí ``outcome_measured`` per smyčka, aby dohled
# odlišil ❔ „měří, ale zatím nevíme" od ⚪ „tahle smyčka výsledek neměří".
OUTCOME_TASKS: tuple[str, ...] = (TASK_NOTIFICATION_OUTCOME,)

# Idempotence: týž vyhodnocený alarm se smí započítat JEN JEDNOU. Smyčka běží
# dokola a tentýž řádek může projít víc tiků (retry, souběh instancí, restart
# transakce) — bez tohohle by se „úspěšnost" dala nafouknout opakováním.
# 🪤 Množina je OHRANIČENÁ (FIFO) — ⛔ neohraničený set v procesu, který běží
# měsíce, je pomalu rostoucí únik paměti. Po přetečení se nejstarší klíče
# zapomenou ⇒ velmi starý alarm by se teoreticky započítal znovu; při stropu
# níž a hodinové kadenci vyhodnocování je to prakticky nedosažitelné.
_SEEN_MAX = 20000
_seen_keys: Dict[str, None] = {}  # dict = insert-order ⇒ FIFO výhoz


_lock = threading.Lock()
_tasks: Dict[str, dict] = {}


def _outcomes_enabled() -> bool:
    """Kill-switch (config ``TASK_OUTCOME_RECORDING_ENABLED``). Čte se při KAŽDÉM
    zápisu, aby šlo vypnout bez restartu deploye. ⛔ Nikdy nevyhodí — když se
    config nepodaří načíst, bereme to jako VYPNUTO (nic se nezapíše, nic se
    nerozbije)."""
    try:
        from config import settings

        return bool(getattr(settings, "task_outcome_recording_enabled", False))
    except Exception:
        return False


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _sanitize_error(err: object) -> str:
    """Sanitizace chyby pro ops status: POUZE název třídy výjimky. Žádné PHI,
    tokeny, DSN ani hodnoty glykémie se do ops statusu nedostanou (plný text je
    jen v per-task logu)."""
    try:
        return type(err).__name__
    except Exception:
        return "UnknownError"


def _get_or_create(name: str) -> dict:
    rec = _tasks.get(name)
    if rec is None:
        rec = {
            "started_at": _now(),
            "last_tick_at": None,
            "last_success_at": None,
            "last_error_at": None,
            "last_error": None,
            "consecutive_failures": 0,
            "processed_count": 0,
            "tick_count": 0,
            "success_count": 0,
            "error_count": 0,
            "interval_sec": None,
            # 2026-09-24: výsledky upozornění (viz record_outcome).
            "outcome_hit": 0,
            "outcome_miss": 0,
            "outcome_unknown": 0,
        }
        _tasks[name] = rec
    return rec


def record_tick(name: str, interval_sec: Optional[float] = None) -> None:
    """Začátek jednoho cyklu smyčky. ``interval_sec`` (nepovinné) = očekávaný
    interval smyčky; použije se pro výpočet staleness ve :func:`snapshot`.
    Nikdy nevyhodí."""
    try:
        with _lock:
            rec = _get_or_create(name)
            rec["last_tick_at"] = _now()
            rec["tick_count"] += 1
            if interval_sec is not None:
                try:
                    rec["interval_sec"] = float(interval_sec)
                except (TypeError, ValueError):
                    pass
    except Exception:  # observabilita nesmí shodit monitor
        pass


def record_success(name: str, processed: int = 0) -> None:
    """Cyklus doběhl bez výjimky. ``processed`` = počet zpracovaných položek
    tento tik (kumulativně se sčítá do ``processed_count``). Resetuje
    ``consecutive_failures``. Nikdy nevyhodí."""
    try:
        with _lock:
            rec = _get_or_create(name)
            rec["last_success_at"] = _now()
            rec["success_count"] += 1
            rec["consecutive_failures"] = 0
            try:
                rec["processed_count"] += int(processed or 0)
            except (TypeError, ValueError):
                pass
    except Exception:
        pass


def record_error(name: str, err: object) -> None:
    """Cyklus vyhodil výjimku. Ukládá se JEN sanitizovaný název třídy výjimky
    (viz :func:`_sanitize_error`) — plný text jde do per-task logu. Inkrementuje
    ``consecutive_failures``. Historické ``last_error``/``last_error_at`` se při
    úspěchu ZÁMĚRNĚ nemažou (aby bylo vidět "selhalo v X, od té doby OK").
    Nikdy nevyhodí."""
    try:
        with _lock:
            rec = _get_or_create(name)
            rec["last_error_at"] = _now()
            rec["last_error"] = _sanitize_error(err)
            rec["error_count"] += 1
            rec["consecutive_failures"] += 1
    except Exception:
        pass


def record_outcome(
    name: str,
    outcome: str,
    key: Optional[str] = None,
) -> None:
    """Zaznamenej, JAK DOPADLO jedno upozornění / predikce dané smyčky.

    ``outcome`` je jedna z :data:`OUTCOME_HIT` / :data:`OUTCOME_MISS` /
    :data:`OUTCOME_UNKNOWN`. ⭐ Neznámá hodnota ⛔ nespadne do „miss" — započítá
    se jako ❔ ``unknown``. ``key`` (např. ``"notif:123"``) zajišťuje
    **idempotenci**: týž klíč se započítá JEN JEDNOU. Bez klíče se idempotence
    neřeší (volající si ji hlídá sám).

    🔴🔴 ALARMOVÁ CESTA — tahle funkce ⛔ NIKDY NEVYHODÍ a ⛔ nic nečeká.
    Je to čistě procesní paměť (⛔ žádná DB, ⛔ žádná síť) a volá se **až PO**
    doručení a vyhodnocení upozornění. ⇒ Selhání zápisu výsledku ⛔ nemůže
    shodit, zdržet ani umlčet alarm. Pojistka:
    ``tests/test_vysledek_upozorneni_2026_09_24.py``.

    ⚖️ SOUHLAS: tady se ⛔ NEKONTROLUJE — a je to záměr. Registr drží POUZE
    součty per smyčka (⛔ žádné ``user_id``, ⛔ žádné hodnoty glykémie), takže
    v něm ⛔ není co spojit s pacientem. Souhlas (``care_analytics``) hlídá
    VOLAJÍCÍ, který má pacienta v ruce — viz
    ``tasks/notification_outcome_monitor._zapis_vysledek``.
    """
    try:
        if not _outcomes_enabled():
            return
        hodnota = outcome if outcome in _OUTCOME_VALUES else OUTCOME_UNKNOWN
        with _lock:
            if key is not None:
                if key in _seen_keys:
                    return  # už započítáno — ⛔ ne podruhé
                _seen_keys[key] = None
                while len(_seen_keys) > _SEEN_MAX:
                    _seen_keys.pop(next(iter(_seen_keys)))
            rec = _get_or_create(name)
            rec["outcome_" + hodnota] = rec.get("outcome_" + hodnota, 0) + 1
    except Exception:  # observabilita ⛔ nesmí shodit monitor ani alarm
        pass


def _outcome_view(rec: dict, name: Optional[str] = None) -> dict:
    """Součty výsledků + odvozená úspěšnost pro :func:`snapshot`.

    ⭐ ``hit_rate_pct`` je ``None``, dokud není co počítat — ⛔ ne 0.0.
    *Nula procent úspěšnosti je tvrzení; „zatím nevíme" je pravda.*
    ⭐ Jmenovatel je ``hit + miss``, ⛔ **bez** ❔ ``unknown`` — nevyhodnotitelné
    případy ⛔ nesmí ředit úspěšnost směrem dolů. Jejich počet je vidět zvlášť.
    ⭐ ``outcome_measured`` (2026-09-24 b) = smyčka je v :data:`OUTCOME_TASKS`,
    tj. výsledek vůbec MĚŘÍ — dohled tak odliší ❔ „zatím nevíme" od
    ⚪ „neměří" (⛔ obojí by jinak vypadalo jako samé nuly).
    """
    hit = int(rec.get("outcome_hit", 0) or 0)
    miss = int(rec.get("outcome_miss", 0) or 0)
    unknown = int(rec.get("outcome_unknown", 0) or 0)
    rozhodnuto = hit + miss
    return {
        "outcome_measured": bool(name in OUTCOME_TASKS) if name else False,
        "outcome_hit": hit,
        "outcome_miss": miss,
        "outcome_unknown": unknown,
        "outcome_total": hit + miss + unknown,
        "outcome_hit_rate_pct": (
            round(100.0 * hit / rozhodnuto, 1) if rozhodnuto else None
        ),
    }


def reset_for_tests() -> None:
    """⚠️ JEN pro testy — vynuluje procesní stav registru (včetně idempotenčních
    klíčů). V provozu se ⛔ nevolá; stav se čistí restartem procesu."""
    with _lock:
        _tasks.clear()
        _seen_keys.clear()


def _is_stale(rec: dict, secs_success: Optional[float], secs_tick: Optional[float]) -> bool:
    """Monitor je stale, když od posledního úspěchu (nebo tiku, pokud ještě nikdy
    neuspěl) uběhlo víc než násobek jeho intervalu (+ rezerva). Bez známého
    intervalu staleness nepočítáme (vrací False)."""
    interval = rec.get("interval_sec")
    ref = secs_success if secs_success is not None else secs_tick
    if ref is None:
        return False
    if not interval or interval <= 0:
        return False
    threshold = max(interval * _STALE_INTERVAL_MULTIPLIER, interval + _STALE_FLOOR_SEC)
    return ref > threshold


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


def snapshot() -> dict:
    """Serializovatelný snapshot všech monitorů + odvozené příznaky
    (``stale_tasks`` = přestaly tikat, ``missing_tasks`` = nikdy netikly,
    ``failing_tasks`` = po sobě jdoucí selhání). Čte ho ``/api/health/ops``.
    Nikdy nevyhodí (v nejhorším vrátí minimální dict)."""
    try:
        now = _now()
        with _lock:
            names = set(_tasks.keys()) | set(EXPECTED_TASKS)
            out: Dict[str, dict] = {}
            stale: List[str] = []
            failing: List[str] = []

            for name in sorted(names):
                rec = _tasks.get(name)
                if rec is None:
                    # Očekávaný monitor, který nikdy netiknul → viz missing_tasks.
                    out[name] = {
                        "started_at": None,
                        "last_tick_at": None,
                        "last_success_at": None,
                        "last_error_at": None,
                        "last_error": None,
                        "consecutive_failures": 0,
                        "processed_count": 0,
                        "tick_count": 0,
                        "success_count": 0,
                        "error_count": 0,
                        "interval_sec": None,
                        "seconds_since_success": None,
                        "seconds_since_tick": None,
                        "stale": False,
                        "ever_ran": False,
                        # ❔ Smyčka nikdy netikla ⇒ o výsledcích ⛔ netvrdíme nic.
                        **_outcome_view({}, name),
                    }
                    continue

                secs_success = (
                    (now - rec["last_success_at"]).total_seconds()
                    if rec["last_success_at"] else None
                )
                secs_tick = (
                    (now - rec["last_tick_at"]).total_seconds()
                    if rec["last_tick_at"] else None
                )
                is_stale = _is_stale(rec, secs_success, secs_tick)
                out[name] = {
                    "started_at": _iso(rec["started_at"]),
                    "last_tick_at": _iso(rec["last_tick_at"]),
                    "last_success_at": _iso(rec["last_success_at"]),
                    "last_error_at": _iso(rec["last_error_at"]),
                    "last_error": rec["last_error"],
                    "consecutive_failures": rec["consecutive_failures"],
                    "processed_count": rec["processed_count"],
                    "tick_count": rec["tick_count"],
                    "success_count": rec["success_count"],
                    "error_count": rec["error_count"],
                    "interval_sec": rec["interval_sec"],
                    "seconds_since_success": round(secs_success, 1) if secs_success is not None else None,
                    "seconds_since_tick": round(secs_tick, 1) if secs_tick is not None else None,
                    "stale": is_stale,
                    "ever_ran": True,
                    # 2026-09-24: jak dopadla upozornění téhle smyčky.
                    **_outcome_view(rec, name),
                }
                if is_stale:
                    stale.append(name)
                if rec["consecutive_failures"] > 0:
                    failing.append(name)

            missing = sorted(set(EXPECTED_TASKS) - set(_tasks.keys()))
            return {
                "generated_at": now.isoformat(),
                "expected_task_count": len(EXPECTED_TASKS),
                "running_task_count": len(_tasks),
                "missing_tasks": missing,
                "stale_tasks": sorted(set(stale)),
                "failing_tasks": sorted(set(failing)),
                "all_ok": (not missing and not stale and not failing),
                "tasks": out,
            }
    except Exception as exc:  # snapshot nikdy nevyhodí
        logger.error("task_registry.snapshot_failed", error=type(exc).__name__)
        return {
            "generated_at": _now().isoformat(),
            "error": "snapshot_failed",
            "tasks": {},
        }

"""AUD8-015 (2026-08): fronta, stav generovani reportu a offload CPU prace.

PROC TENHLE MODUL EXISTUJE
--------------------------
Backend bezi na JEDNOM uvicorn workeru (``docker/Dockerfile`` — zamerne, viz
rozhodnuti majitele "vic workeru neresime"). Generovani doktorskeho reportu je
dlouhy CPU-bound usek. Dokud bezi na event loopu, NIC jineho se neobslouzi:
mobil, dohledove centrum i CGM/alarm cesty cekaji. Presne to se stalo v provozu
2026-08-03 (report 503, appka "hooodne pomala", dashboard neslo prihlasit).

Modul resi tri veci a NIC jineho:

1. ``run_cpu(fn, ...)`` — pusti CISTOU (bez DB) CPU funkci v thread poolu.
   Vypocet je pak sice porad v GIL, ale CPython prepina vlakna po
   ``sys.getswitchinterval()`` (default 5 ms), takze event loop dostane slovo
   kazdych par milisekund misto az po skonceni celeho bloku. Rozdil pro alarmy
   je zasadni: misto jednoho zamrznuti na sekundy jde o rozkousany beh.
   Vypnout jde kdykoli env ``REPORT_CPU_OFFLOAD=0`` (fallback = puvodni
   synchronni volani, zadna zmena vysledku).

2. ``render_slot(...)`` — OMEZENA fronta na tezky render. Nahrazuje drivejsi
   "semafor obsazeny -> okamzite 503" (AUD7-015). Souběžnost tezkych renderu
   zustava stejne omezena (default 1), ale dalsi zadost se nejdriv chvili
   POSTAVI DO FRONTY; teprve kdyz je fronta plna nebo cekani vyprsi, vrati se
   busy — a to uz se stavem, ne holym kodem.

3. Stav generovani (``ReportJob``) — od kdy bezi, v jake fazi, jak dlouho to
   obvykle trva a odhad %. Aplikace ma rikat, co dela.

CO TENHLE MODUL NEDELA
----------------------
* Nemeni zadny klinicky vypocet ani obsah reportu.
* Nesaha na cache reportu (GB-024 / AUD7-014) — ta zustava jedinym zdrojem
  hotoveho artefaktu; fronta jen ridi, kdo smi stavet cache MISS.
* Nepouziva ProcessPoolExecutor. Duvody viz ``run_cpu``.

Stav je per-proces (jeden worker = jeden proces). Pri vice workerech by fronta
byla per-worker; to je vedome a zdokumentovane omezeni, ne nedopatreni.
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import functools
import logging
import os
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

# Zona pro "bezi od HH:MM" v hlasce. Stejny default jako REPORT_TZ v
# routers/export_report.py; env prebije (napr. pri nasazeni mimo CZ).
try:
    _STATUS_TZ = ZoneInfo(os.getenv("REPORT_TZ", "Europe/Prague"))
except Exception:  # pragma: no cover — nevalidni zona v env
    _STATUS_TZ = timezone.utc


def _env_int(name: str, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(os.getenv(name, str(default)))))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float, lo: float, hi: float) -> float:
    try:
        return max(lo, min(hi, float(os.getenv(name, str(default)))))
    except (TypeError, ValueError):
        return default


def _env_flag(name: str, default: bool = True) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


# Kolik tezkych renderu smi bezet ZAROVEN. Default 1 = presne jako AUD7-015.
# Puvodni jmeno env promenne zustava, at se nasazeni nemusi menit.
MAX_CONCURRENT_RENDERS = _env_int("REPORT_MAX_CONCURRENT_RENDERS", 1, 1, 8)
# Kolik zadosti smi CEKAT ve fronte na volny slot. 0 = chovani pred AUD8-015
# (okamzity busy). Default 2: kratka fronta staci na "dva taby / refresh",
# a pritom nedrzi vic nez par DB spojeni a par sekund navic.
MAX_QUEUED_RENDERS = _env_int("REPORT_MAX_QUEUED_RENDERS", 2, 0, 16)
# Jak dlouho se ceka na slot, nez se vrati busy se stavem.
QUEUE_WAIT_SECONDS = _env_float("REPORT_QUEUE_WAIT_SECONDS", 20.0, 0.0, 120.0)
# Nouzovy vypinac offloadu CPU do vlakna (kdyby cokoli delalo problemy).
CPU_OFFLOAD_ENABLED = _env_flag("REPORT_CPU_OFFLOAD", True)


# ── Faze buildu (poradi = poradi v _build_report_artifact) ───────────────────
# floor_pct = minimalni "hotovo z X %", ktere faze garantuje; pouziva se, aby
# ukazatel nikdy necouval, kdyz odhad z historie sedne spatne.
PHASES: tuple[tuple[str, str, str, int], ...] = (
    ("queued",   "Čeká ve frontě",                "Queued",                    0),
    # ⭐ F1-4 (majitel 7. 10. 2026 „c"): čekací stránka reportu VYKÁ (dřív „tvá data").
    ("data",     "Načítám a počítám vaše data",   "Loading and computing data", 5),
    ("agp",      "Skládám denní profil (AGP)",    "Building the AGP profile",  70),
    ("history",  "Přidávám historii reportů",     "Adding report history",     80),
    ("render",   "Sestavuji report",              "Rendering the report",      85),
    ("store",    "Ukládám a odesílám",            "Storing and sending",       95),
)
_PHASE_INDEX = {key: i for i, (key, _cs, _en, _f) in enumerate(PHASES)}


@dataclass
class ReportJob:
    """Bezici (nebo cekajici) generovani jednoho reportu."""

    user_id: int
    period_days: int
    locale: str
    started_monotonic: float = field(default_factory=time.monotonic)
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    phase_index: int = 0
    estimate_s: float | None = None
    # SECOPS14 (V5-C): CPU práce (vlákna z `run_cpu`) spuštěné v tomhle slotu.
    # Slot se uvolní až po doběhnutí VŠECH — i když request mezitím zrušili.
    cpu_futures: set = field(default_factory=set, repr=False, compare=False)

    # ── prubeh ──────────────────────────────────────────────────────────────
    def set_phase(self, phase_key: str) -> None:
        """Posun ukazatele. Neznamy klic = no-op (nikdy nesmi shodit report)."""
        idx = _PHASE_INDEX.get(phase_key)
        if idx is not None and idx > self.phase_index:
            self.phase_index = idx

    @property
    def elapsed_s(self) -> float:
        return max(0.0, time.monotonic() - self.started_monotonic)

    def percent(self) -> int | None:
        """Odhad "hotovo z X %". None = odhad nemame (poprve po startu)."""
        floor_pct = PHASES[self.phase_index][3]
        if not self.estimate_s or self.estimate_s <= 0:
            return floor_pct or None
        by_time = int(self.elapsed_s / self.estimate_s * 100)
        return max(0, min(97, max(floor_pct, by_time)))

    def eta_s(self) -> int | None:
        if not self.estimate_s or self.estimate_s <= 0:
            return None
        return max(0, int(round(self.estimate_s - self.elapsed_s)))

    def status(self) -> dict:
        """Serializovatelny stav pro hlasku uzivateli (BEZ jakychkoli PHI)."""
        key, cs, en, _floor = PHASES[self.phase_index]
        try:
            started_local = self.started_at.astimezone(_STATUS_TZ).strftime("%H:%M")
        except Exception:  # pragma: no cover
            started_local = self.started_at.strftime("%H:%M")
        return {
            "running": True,
            "period_days": self.period_days,
            "started_at": self.started_at.isoformat(),
            "started_hhmm": started_local,
            "elapsed_s": int(self.elapsed_s),
            "typical_s": int(self.estimate_s) if self.estimate_s else None,
            "eta_s": self.eta_s(),
            "percent": self.percent(),
            "phase": key,
            "phase_cs": cs,
            "phase_en": en,
            "queued": queue_depth(),
        }


class ReportBusyError(Exception):
    """Slot na tezky render se nepodarilo ziskat ani po cekani ve fronte.

    Na rozdil od puvodniho AUD7-015 nese ``status`` — endpoint z nej postavi
    stranku "probiha, hotovo z X %", ne holy kod. ``status`` muze byt None,
    kdyz mezitim vsechno doběhlo (zavod) — pak se hlaska degraduje na obecnou.
    """

    def __init__(self, status: dict | None = None):
        super().__init__("report render slot unavailable")
        self.status = status


# ── globalni stav (per proces / per worker) ─────────────────────────────────
# SECOPS14: slot, ve kterém právě běží tahle korutina (a její `run_cpu`).
_CURRENT_JOB: contextvars.ContextVar["ReportJob | None"] = contextvars.ContextVar(
    "gb_report_current_job", default=None)
_SEMAPHORE = asyncio.Semaphore(MAX_CONCURRENT_RENDERS)
_QUEUE_DEPTH = 0
_ACTIVE: list[ReportJob] = []
# Klouzavy prumer (EMA) delky buildu podle delky obdobi — zdroj "obvykle ~N s".
_DURATION_EMA: dict[int, float] = {}
_EMA_ALPHA = 0.35


def queue_depth() -> int:
    return _QUEUE_DEPTH


def active_jobs() -> list[ReportJob]:
    return list(_ACTIVE)


def typical_duration_s(period_days: int) -> float | None:
    return _DURATION_EMA.get(int(period_days))


def record_duration(period_days: int, seconds: float) -> None:
    """Zapis delku dokonceneho buildu do EMA (zdroj odhadu pro dalsi beh)."""
    if seconds <= 0:
        return
    key = int(period_days)
    prev = _DURATION_EMA.get(key)
    _DURATION_EMA[key] = seconds if prev is None else (
        _EMA_ALPHA * seconds + (1 - _EMA_ALPHA) * prev)


def current_status(user_id: int | None = None,
                   period_days: int | None = None) -> dict | None:
    """Stav bezicicho buildu — prednostne toho, ktery odpovida dotazu.

    Kdyz zadny nebezi, vraci None. Nikdy nevraci PHI (jen casy a delku obdobi).
    """
    jobs = _ACTIVE
    if not jobs:
        return None
    for job in jobs:
        if ((user_id is None or job.user_id == user_id)
                and (period_days is None or job.period_days == period_days)):
            status = job.status()
            status["same_report"] = True
            return status
    # Bezi CIZI report. Volajici z toho smi vedet jen "server je zabrany" —
    # nic, co by identifikovalo jiny report. 2026-08-04: proto se z odpovedi
    # vypousti `period_days` (delka obdobi CIZIHO pacienta) i casy jeho behu;
    # ty by se navic na predstrance zobrazily jako "vas report bezi uz N s",
    # coz by byla nepravda.
    status = jobs[0].status()
    status["same_report"] = False
    for foreign in ("period_days", "started_at", "started_hhmm", "elapsed_s",
                    "eta_s", "percent", "typical_s"):
        status.pop(foreign, None)
    return status


def reset_state_for_tests() -> None:
    """Testovaci helper — vycisti frontu i EMA (produkce to nevola)."""
    global _SEMAPHORE, _QUEUE_DEPTH
    _SEMAPHORE = asyncio.Semaphore(MAX_CONCURRENT_RENDERS)
    _QUEUE_DEPTH = 0
    _ACTIVE.clear()
    _DURATION_EMA.clear()


@asynccontextmanager
async def render_slot(user_id: int, period_days: int, locale: str):
    """Ziskej slot pro TEZKY render; jinak ``ReportBusyError`` se stavem.

    Poradi kroku (a proc):
      1. Nezablokujici pokus o slot — kdyz je volno (bezny stav), nic se nemeni
         oproti AUD7-015 a request nestraci ani milisekundu navic.
      2. Kdyz volno neni: pokud uz ve fronte ceka ``MAX_QUEUED_RENDERS`` zadosti,
         vratime busy HNED (to je ta puvodni pojistka proti hromadeni buildu).
      3. Jinak cekame max ``QUEUE_WAIT_SECONDS``. Cekani je LEVNE (spici
         coroutine, zadne CPU), takze mezitim server normalne obsluhuje mobil,
         dashboard i CGM/alarmy.
      4. Kdyz cekani vyprsi, vratime busy — ale se stavem bezicicho buildu.

    Cekajici request drzi svou DB session (FastAPI dependency) — proto je
    fronta zamerne kratka a cekani v radu desitek sekund, ne minut.
    """
    global _QUEUE_DEPTH

    # SECOPS14: semafor, ze kterého bereme, je ten, kterému slot VRÁTÍME
    # (`reset_state_for_tests` může globální objekt mezitím vyměnit).
    sem = _SEMAPHORE
    acquired = False
    if not sem.locked():
        # Volny slot: acquire() na nezamcenem semaforu nesuspenduje, takze mezi
        # kontrolou a ziskanim se nemuze vklinit jina korutina (stejna uvaha
        # jako v puvodnim AUD7-015 kodu).
        await sem.acquire()
        acquired = True

    if not acquired:
        if _QUEUE_DEPTH >= MAX_QUEUED_RENDERS or QUEUE_WAIT_SECONDS <= 0:
            raise ReportBusyError(current_status(user_id, period_days))
        _QUEUE_DEPTH += 1
        try:
            await asyncio.wait_for(sem.acquire(), QUEUE_WAIT_SECONDS)
            acquired = True
        except (asyncio.TimeoutError, TimeoutError) as exc:
            raise ReportBusyError(current_status(user_id, period_days)) from exc
        finally:
            _QUEUE_DEPTH -= 1

    # Od tohoto bodu MUSI byt release() v `finally` — nedrzeny slot by znamenal,
    # ze uz nikdo nikdy nevygeneruje report az do restartu kontejneru (presne ten
    # stav, ktery tady resime). Proto je uvnitr try uz i vytvoreni ReportJobu.
    job = None
    ctx_token = None
    try:
        job = ReportJob(user_id=user_id, period_days=period_days, locale=locale,
                        estimate_s=typical_duration_s(period_days))
        job.set_phase("data")
        _ACTIVE.append(job)
        ctx_token = _CURRENT_JOB.set(job)
        yield job
        record_duration(period_days, job.elapsed_s)
    finally:
        if ctx_token is not None:
            with contextlib.suppress(ValueError, RuntimeError):
                _CURRENT_JOB.reset(ctx_token)
        _uvolni_slot_az_dobehne(sem, job)


def _odeber_job(job: "ReportJob | None") -> None:
    if job is None:
        return
    try:
        _ACTIVE.remove(job)
    except ValueError:  # pragma: no cover — obranne
        pass


def _uvolni_slot_az_dobehne(sem: asyncio.Semaphore, job: "ReportJob | None") -> None:
    """SECOPS14 (audit 2026-09-23, V5-C): slot vrátit, až doběhne CPU vlákno.

    Zrušení korutiny (klient zavřel stránku, timeout) ⛔ nezastaví vlákno
    z ``asyncio.to_thread`` — to počítá dál. Dřív se semafor uvolnil hned
    ⇒ další render začal SOUBĚŽNĚ s „mrtvým" výpočtem a jediný worker měl
    dva těžké výpočty najednou (přesně to, co fronta má hlídat).

    Teď: když v slotu běží nedoběhlá CPU práce, slot (i stav „běží") se
    uvolní až v callbacku po jejím doběhnutí. ⛔ Nečeká se tu (``finally``
    zrušené korutiny nesmí viset) — vrátí se hned. Vlákno, které se
    zasekne, drží slot, dokud nedoběhne; zaseknuté vlákno by ale stejně
    drželo CPU i GIL, další render by jen přilil olej. Viditelné v logu
    (``report.render_slot_waits_for_cpu``).
    """
    cekajici = [f for f in (job.cpu_futures if job is not None else ()) if not f.done()]
    if not cekajici:
        _odeber_job(job)
        sem.release()
        return

    logger.warning(
        "report.render_slot_waits_for_cpu",
        extra={"pending": len(cekajici),
               "elapsed_s": int(job.elapsed_s) if job is not None else None},
    )
    zbyva = {"n": len(cekajici)}

    def _hotovo(_f) -> None:
        zbyva["n"] -= 1
        if zbyva["n"] == 0:
            _odeber_job(job)
            sem.release()

    for f in cekajici:
        f.add_done_callback(_hotovo)


async def run_cpu(func, *args, **kwargs):
    """Pust cistou CPU funkci mimo event loop (thread pool).

    THREAD, NE PROCES — a proc:

    * Vstupy tezkych casti reportu jsou ORM/Row objekty a ziva ``AsyncSession``.
      Do procesu se session prenest NEDA a Row objekty by se musely picklovat
      tam i zpet; pri 90dennim reportu jde o statisice radku, takze samotny
      pickling by stal vic nez vypocet, ktery ma usetrit.
    * Kontejner ma limit 2 GB (``docker/docker-compose.yml``). Fork procesu s
      naimportovanym scipy/lightgbm/SQLAlchemy je stovky MB — riziko OOM kill
      celeho backendu, tedy i alarmu, je horsi nez problem, ktery resime.
    * Funkce ctou contextvars (``_report_tz_var``, ``_report_locale_var``).
      ``asyncio.to_thread`` kontext KOPIRUJE, takze timezone/locale zustavaji
      spravne; do procesu by se musely predavat rucne.
    * GIL: ano, vypocet drzi GIL. Ale CPython ho uvolnuje po
      ``sys.getswitchinterval()`` (5 ms), takze event loop se dostane ke slovu
      radove kazdych par ms. Meritko, ktere nas zajima, je "nezpozdi se alarm o
      sekundy", ne "vyuzij druhe jadro".

    Po odstraneni kvadratickych smycek (viz PERF-FIX AUD8-015 v export_report)
    uz zadna jednotliva cast neni tak drahá, aby proces davat smysl.
    """
    if not CPU_OFFLOAD_ENABLED:
        return func(*args, **kwargs)
    job = _CURRENT_JOB.get()
    if job is None:
        # Mimo render slot (skripty, testy, nahled) — jako dřív.
        return await asyncio.to_thread(func, *args, **kwargs)
    # SECOPS14: totéž co `asyncio.to_thread` (kopie contextvars, výchozí
    # executor), ale future si slot PAMATUJE a čeká se na ni přes `shield`
    # ⇒ zrušení volajícího nezahodí informaci, že vlákno pořád běží.
    loop = asyncio.get_running_loop()
    ctx = contextvars.copy_context()
    fut = loop.run_in_executor(None, functools.partial(ctx.run, func, *args, **kwargs))
    job.cpu_futures.add(fut)
    fut.add_done_callback(_uklid_cpu_future(job))
    return await asyncio.shield(fut)


def _uklid_cpu_future(job: ReportJob):
    def _cb(f) -> None:
        job.cpu_futures.discard(f)
        # Výsledek/výjimku zrušeného volajícího už nikdo nepřečte — ať asyncio
        # nehlásí „exception was never retrieved".
        if not f.cancelled():
            f.exception()
    return _cb

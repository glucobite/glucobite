"""AUD8-015 (2026-08): report nesmi zablokovat server.

KONTEXT — co se stalo 3. 8. 2026
--------------------------------
Majitel si nechal generovat report a zaroven pouzival appku. Server prestal
odpovidat: report vracel 503, mobil byl "hooodne pomaly" a do dohledoveho centra
se neslo prihlasit. Pomohl az restart kontejneru.

Pricinou NEBYL semafor ani jeden uvicorn worker sam o sobe, ale nekolik
KVADRATICKYCH smycek v ``routers/export_report.py``, ktere na 90dennim reportu
bezely jednotky az desitky minut CISTEHO CPU na event loopu. Po tu dobu se
neobslouzilo NIC — vcetne CGM ingestu a alarmu.

CO TENHLE MODUL HLIDA
---------------------
1. EKVIVALENCE — zrychlene funkce vraci BYTE-IDENTICKY vysledek jako puvodni
   (kvadraticke) implementace, ktere jsou tu zamerne opsane jako reference.
   Tohle je to podstatne: report je zdravotnicky dokument, optimalizace nesmi
   zmenit ani jedno cislo.
2. VYKON — zrychlene funkce se na realisticke velikosti dat vejdou do stropu,
   ktery je radove nizsi nez puvodni beh (zabrani navratu regrese).
3. FRONTA A STAV — misto holeho 503 "zkuste to znovu" dostane uzivatel stav
   generovani; souběžná zadost o TYZ report nespusti druhy vypocet.
4. OFFLOAD — ``run_cpu`` opravdu pousti praci mimo event loop a zachovava
   contextvars (timezone/locale reportu).

Spusteni (z adresare backend/):
    DATABASE_URL=... JWT_SECRET_KEY=... ADMIN_PASSWORD=... \
        pytest tests/test_report_perf_aud8_015.py -q --noconftest
"""
from __future__ import annotations

import asyncio
import contextvars
import math
import random
import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from routers import export_report as er
from services import report_jobs


# ═══════════════════════════════════════════════════════════════════════════
# Generatory modelovych dat
# ═══════════════════════════════════════════════════════════════════════════
def _import_report_html():
    """routers.report_html se na Pythonu < 3.12 NENAIMPORTUJE — sablona reportu
    pouziva PEP 701 f-stringy. Server i CI bezi na 3.12, kde testy nize probehnou;
    na starsim interpretu se preskoci (SyntaxError, ne ImportError, takze
    pytest.importorskip by nestacil)."""
    try:
        from routers import report_html
    except SyntaxError:
        pytest.skip("routers.report_html vyzaduje Python 3.12 (PEP 701 f-stringy)")
    return report_html


class _Reading:
    """Minimalni nahrada za SQLAlchemy Row (.timestamp, .value)."""

    __slots__ = ("timestamp", "value")

    def __init__(self, ts, value):
        self.timestamp = ts
        self.value = value


class _Dose:
    __slots__ = ("timestamp", "amount", "insulin_type", "insulin_name",
                 "meal_event_id", "id", "notes", "is_prime")

    def __init__(self, ts, amount, meal_event_id=None):
        self.timestamp = ts
        self.amount = amount
        self.insulin_type = "rapid"
        self.insulin_name = "Novorapid"
        self.meal_event_id = meal_event_id
        self.id = 0
        self.notes = None
        self.is_prime = False


def _cgm(days: int, cadence_min: int, seed: int = 7,
         duplicates: bool = False, gaps: bool = False) -> tuple:
    """Realisticka CGM rada. `duplicates`/`gaps` testuji hranicni pripady,
    na kterych by se bisect od linearniho skenu mohl rozejit."""
    rnd = random.Random(seed)
    end = datetime.now(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=days)
    rows = []
    value = 7.0
    for i in range(int(days * 24 * 60 / cadence_min)):
        ts = start + timedelta(minutes=i * cadence_min)
        value = (7.0 + 3.0 * math.sin(i / 37) + rnd.gauss(0, 0.6)
                 + (value - 7.0) * 0.4)
        value = round(max(2.2, min(21.0, value)), 2)
        if gaps and rnd.random() < 0.08:
            continue  # vypadek senzoru
        rows.append(_Reading(ts, value))
        if duplicates and rnd.random() < 0.03:
            # dva zdroje, stejny timestamp, jina hodnota — nejhorsi pripad pro
            # "nejblizsi cteni" (remiza v |rozdilu|)
            rows.append(_Reading(ts, round(value + rnd.gauss(0, 0.4), 2)))
    return start, end, rows


# ═══════════════════════════════════════════════════════════════════════════
# 1) EKVIVALENCE — referencni (puvodni, kvadraticke) implementace
# ═══════════════════════════════════════════════════════════════════════════
def _ref_detect_phantom_meals(rapid_doses, cgm_rows, meal_times):
    """PUVODNI _detect_phantom_meals — jediny rozdil je linearni _nearest_cgm."""

    def _nearest_cgm(target_ts):
        best = None
        for r in cgm_rows:
            if abs((r.timestamp - target_ts).total_seconds()) <= 450:
                if best is None or abs((r.timestamp - target_ts).total_seconds()) < abs(
                        (best.timestamp - target_ts).total_seconds()):
                    best = r
        return best

    boluses = []
    for dose in rapid_doses:
        ts = dose.timestamp
        if dose.meal_event_id is not None:
            continue
        cgm_at_t = _nearest_cgm(ts)
        if cgm_at_t is None:
            continue
        confidence = None
        cgm_rise = None
        cgm_45 = _nearest_cgm(ts - timedelta(minutes=45))
        if cgm_45 is not None:
            rise_45 = round(cgm_at_t.value - cgm_45.value, 2)
            if dose.amount > 5.0 and rise_45 > 2.5:
                confidence, cgm_rise = "high", rise_45
        if confidence is None:
            cgm_60 = _nearest_cgm(ts - timedelta(minutes=60))
            if cgm_60 is not None:
                rise_60 = round(cgm_at_t.value - cgm_60.value, 2)
                if dose.amount > 5.0 and rise_60 > 1.5:
                    confidence, cgm_rise = "medium", rise_60
        if confidence is None:
            cgm_90 = _nearest_cgm(ts - timedelta(minutes=90))
            if cgm_90 is not None:
                rise_90 = round(cgm_at_t.value - cgm_90.value, 2)
                if dose.amount > 5.0 and rise_90 > 1.0:
                    confidence, cgm_rise = "low", rise_90
        if confidence is None and dose.amount > 5.0:
            pre30 = _nearest_cgm(ts - timedelta(minutes=30))
            pre_rise = round(
                cgm_at_t.value - (pre30.value if pre30 is not None else cgm_at_t.value), 2)
            if pre_rise <= 1.0:
                delayed = [r.value for r in (
                    _nearest_cgm(ts + timedelta(minutes=90)),
                    _nearest_cgm(ts + timedelta(minutes=135)),
                    _nearest_cgm(ts + timedelta(minutes=180)),
                ) if r is not None]
                if delayed:
                    rise_d = round(max(delayed) - cgm_at_t.value, 2)
                    if rise_d >= 1.5:
                        confidence, cgm_rise = "low-delayed", rise_d
        if confidence:
            boluses.append({"timestamp": ts.isoformat(),
                            "amount": round(dose.amount, 1),
                            "cgm_rise": cgm_rise, "confidence": confidence})
    return {
        "count": len(boluses),
        "high_confidence": sum(1 for b in boluses if b["confidence"] == "high"),
        "medium_confidence": sum(1 for b in boluses if b["confidence"] == "medium"),
        "low_confidence": sum(1 for b in boluses if b["confidence"] == "low"),
        "low_delayed_confidence": sum(1 for b in boluses if b["confidence"] == "low-delayed"),
        "boluses": boluses,
    }


def _ref_window_values(cgm_rows, lo, hi):
    """Puvodni linearni filtr `lo <= ts <= hi` (M203 rebound / TAR pravidlo 10)."""
    return [r.value for r in cgm_rows if lo <= r.timestamp <= hi]


@pytest.mark.parametrize("duplicates,gaps", [(False, False), (True, False),
                                             (False, True), (True, True)])
def test_phantom_meals_identical_to_reference(duplicates, gaps):
    """Zrychleny _detect_phantom_meals == puvodni implementace, znak po znaku.

    Hlida se i remiza: puvodni sken bral PRVNI (nejstarsi) cteni s minimalnim
    |rozdilem|, bisect okno musi delat totez — proto scenar s duplicitnimi
    timestampy.
    """
    for seed in range(6):
        start, _end, rows = _cgm(7, 5, seed=seed, duplicates=duplicates, gaps=gaps)
        rnd = random.Random(seed + 100)
        doses = sorted(
            (_Dose(start + timedelta(minutes=rnd.randrange(0, 7 * 1440)),
                   round(rnd.uniform(1.0, 14.0), 1),
                   meal_event_id=(1 if rnd.random() < 0.3 else None))
             for _ in range(60)),
            key=lambda d: d.timestamp)
        assert er._detect_phantom_meals(doses, rows, []) == \
            _ref_detect_phantom_meals(doses, rows, [])


def test_rc_slice_incl_matches_linear_filter():
    """Bisect rez pouzity pro M203 rebound a TAR pravidlo 10 == linearni filtr.

    Obe puvodni podminky byly INKLUZIVNI na obou koncich, takze se testuji i
    okamziky presne na hranici okna (tam je posun o jeden vzorek nejsnazsi).
    """
    _start, _end, rows = _cgm(3, 5, seed=11, gaps=True)
    ts_list = [r.timestamp for r in rows]
    rnd = random.Random(5)
    for _ in range(200):
        base = rows[rnd.randrange(len(rows))].timestamp
        lo = base + timedelta(minutes=rnd.choice([0, 25, -30, 7]))
        hi = lo + timedelta(minutes=rnd.choice([10, 15, 120, 0]))
        assert [r.value for r in er._rc_slice_incl(ts_list, rows, lo, hi)] == \
            _ref_window_values(rows, lo, hi)


@pytest.mark.parametrize("gaps", [False, True])
def test_eating_window_night_slice_identical(gaps):
    """Nocni okno (22:00–06:00) v _calc_eating_window: bisect rez == puvodni sken.

    Porovnava se PRESNY seznam hodnot pro kazdy den — kdyby bisect utnul jediny
    vzorek na hranici, zmenil by se prumer nocni glykemie, a tim i korelace
    "pozdni vecere vs. nocni CGM", kterou lekarka v reportu cte.
    """
    start, _end, rows = _cgm(14, 5, seed=3, gaps=gaps)
    tz = er.REPORT_TZ
    ts_norm = [r.timestamp if r.timestamp.tzinfo else
               r.timestamp.replace(tzinfo=timezone.utc) for r in rows]
    first_day = ts_norm[0].astimezone(tz).date()
    for offset in range(14):
        day = first_day + timedelta(days=offset)
        nxt = day + timedelta(days=1)
        night_start = datetime(day.year, day.month, day.day, 22, 0, tzinfo=tz)
        night_end = datetime(nxt.year, nxt.month, nxt.day, 6, 0, tzinfo=tz)
        # puvodne: linearni sken pres VSECHNA cteni
        reference = [r.value for r, ts in zip(rows, ts_norm)
                     if night_start <= ts <= night_end]
        # nyni: bisect rez (stejna logika jako v produkcnim kodu)
        import bisect as _b
        lo = _b.bisect_left(ts_norm, night_start)
        hi = _b.bisect_right(ts_norm, night_end)
        fast = [rows[i].value for i in range(lo, hi)
                if night_start <= ts_norm[i] <= night_end]
        assert fast == reference, f"den {day}: nocni okno se rozeslo"

    # A cela sekce se porad spocita (regresni pojistka na signaturu vystupu).
    meals = [start + timedelta(minutes=i * 300 + 40) for i in range(56)]
    doses = [_Dose(start + timedelta(minutes=i * 300 + 45), 6.0) for i in range(56)]
    out = er._calc_eating_window(meals, rows, rapid_doses=doses)
    assert out["days_with_data"] > 0
    assert "night_cgm_correlation_n" in out


# ═══════════════════════════════════════════════════════════════════════════
# 2) VYKON — strop proti navratu regrese
# ═══════════════════════════════════════════════════════════════════════════
def test_phantom_meals_is_not_quadratic_anymore():
    """90 dni Dexcomu (25 920 cteni) — puvodne 9,4 s, nyni jednotky ms.

    Strop 1,0 s je zamerne velkorysy (CI byva pomalejsi nez vyvojovy stroj),
    ale porad radove pod puvodnim behem — regrese na kvadraticky sken by ho
    prestrelila 10x.
    """
    start, _end, rows = _cgm(90, 5, seed=1)
    doses = [_Dose(start + timedelta(minutes=i * 300 + 45), 5.5 + (i % 7))
             for i in range(360)]
    began = time.perf_counter()
    er._detect_phantom_meals(doses, rows, [])
    assert time.perf_counter() - began < 1.0


def test_eating_window_is_not_quadratic_anymore():
    """90 dni Dexcomu — puvodne 1,6 s, nyni desitky ms. Strop 1,0 s."""
    start, _end, rows = _cgm(90, 5, seed=1)
    meals = [start + timedelta(minutes=i * 300 + 40) for i in range(360)]
    doses = [_Dose(start + timedelta(minutes=i * 300 + 45), 6.0) for i in range(360)]
    began = time.perf_counter()
    er._calc_eating_window(meals, rows, rapid_doses=doses)
    assert time.perf_counter() - began < 1.0


# ═══════════════════════════════════════════════════════════════════════════
# 3) OFFLOAD CPU mimo event loop
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_run_cpu_executes_in_worker_thread():
    main_thread = threading.get_ident()
    where = await report_jobs.run_cpu(threading.get_ident)
    assert where != main_thread


_probe_var: contextvars.ContextVar[str] = contextvars.ContextVar("probe", default="")


@pytest.mark.asyncio
async def test_run_cpu_propagates_contextvars():
    """Klicove pro report: _report_tz_var / _report_locale_var musi platit i ve
    vlakne, jinak by se casy v reportu prepocitaly do jine zony."""
    _probe_var.set("Europe/Prague")
    assert await report_jobs.run_cpu(_probe_var.get) == "Europe/Prague"


@pytest.mark.asyncio
async def test_run_cpu_can_be_disabled(monkeypatch):
    """Nouzovy vypinac: REPORT_CPU_OFFLOAD=0 → puvodni synchronni chovani."""
    monkeypatch.setattr(report_jobs, "CPU_OFFLOAD_ENABLED", False)
    assert await report_jobs.run_cpu(threading.get_ident) == threading.get_ident()


@pytest.mark.asyncio
async def test_event_loop_stays_responsive_during_offloaded_cpu():
    """Dukaz, proc to delame: behem offloadovaneho vypoctu event loop TIKA.

    Simulujeme CGM/alarm cestu (korutina, ktera se ma probouzet po 10 ms) a
    zaroven pustime ~0,4 s ciste Python prace pres run_cpu. Kdyby bezela na
    smycce, tik by se nekonal ANI JEDNOU; pres vlakno jich musi probehnout
    radove desitky (CPython prepina vlakna po ~5 ms).
    """
    ticks = 0
    stop = False

    async def heartbeat():
        nonlocal ticks
        while not stop:
            await asyncio.sleep(0.01)
            ticks += 1

    def burn():
        total = 0
        deadline = time.perf_counter() + 0.4
        while time.perf_counter() < deadline:
            total += sum(i * i for i in range(1000))
        return total

    task = asyncio.create_task(heartbeat())
    await report_jobs.run_cpu(burn)
    stop = True
    await asyncio.sleep(0)
    task.cancel()
    assert ticks >= 5, f"event loop se behem offloadu nehnul (tiku: {ticks})"


# ═══════════════════════════════════════════════════════════════════════════
# 4) FRONTA + STAV GENEROVANI
# ═══════════════════════════════════════════════════════════════════════════
@pytest.fixture(autouse=True)
def _clean_jobs_state():
    report_jobs.reset_state_for_tests()
    yield
    report_jobs.reset_state_for_tests()


@pytest.mark.asyncio
async def test_second_render_waits_in_queue_instead_of_instant_503(monkeypatch):
    """Kratka fronta: druha zadost NEDOSTANE hned busy, ale pocka na slot."""
    monkeypatch.setattr(report_jobs, "MAX_QUEUED_RENDERS", 2)
    monkeypatch.setattr(report_jobs, "QUEUE_WAIT_SECONDS", 5.0)
    order = []

    async def build(tag, hold):
        async with report_jobs.render_slot(1, 14, "cs"):
            order.append(f"start:{tag}")
            await asyncio.sleep(hold)
            order.append(f"end:{tag}")

    first = asyncio.create_task(build("A", 0.15))
    await asyncio.sleep(0.02)
    second = asyncio.create_task(build("B", 0.01))
    await asyncio.gather(first, second)
    # B pockal na dobehnuti A — zadny busy, zadny soubezny tezky render.
    assert order == ["start:A", "end:A", "start:B", "end:B"]


@pytest.mark.asyncio
async def test_queue_is_bounded_and_busy_carries_status(monkeypatch):
    """Kdyz je fronta plna, prijde ReportBusyError — ale SE STAVEM."""
    monkeypatch.setattr(report_jobs, "MAX_QUEUED_RENDERS", 0)
    monkeypatch.setattr(report_jobs, "QUEUE_WAIT_SECONDS", 5.0)

    started = asyncio.Event()
    release = asyncio.Event()

    async def long_build():
        async with report_jobs.render_slot(42, 90, "cs"):
            started.set()
            await release.wait()

    task = asyncio.create_task(long_build())
    await started.wait()

    with pytest.raises(report_jobs.ReportBusyError) as excinfo:
        async with report_jobs.render_slot(42, 90, "cs"):
            pytest.fail("druhy tezky render nesmel dostat slot")

    status = excinfo.value.status
    assert status is not None, "busy odpoved musi nest stav, ne byt prazdna"
    assert status["running"] is True
    assert status["same_report"] is True
    assert status["period_days"] == 90
    assert len(status["started_hhmm"]) == 5           # "HH:MM"
    assert status["elapsed_s"] >= 0
    assert status["phase_cs"]                          # neprazdna hlaska
    # Zadna klinicka data ve stavu (odesila se neautentizovanou cestou).
    assert "value" not in status and "glucose" not in status

    release.set()
    await task


@pytest.mark.asyncio
async def test_queue_wait_timeout_returns_status_not_hang(monkeypatch):
    """Cekani je OMEZENE — po vyprseni prijde busy se stavem, ne zaseknuti."""
    monkeypatch.setattr(report_jobs, "MAX_QUEUED_RENDERS", 2)
    monkeypatch.setattr(report_jobs, "QUEUE_WAIT_SECONDS", 0.05)

    started = asyncio.Event()
    release = asyncio.Event()

    async def long_build():
        async with report_jobs.render_slot(7, 30, "cs"):
            started.set()
            await release.wait()

    task = asyncio.create_task(long_build())
    await started.wait()
    began = time.perf_counter()
    with pytest.raises(report_jobs.ReportBusyError) as excinfo:
        async with report_jobs.render_slot(7, 30, "cs"):
            pass
    waited = time.perf_counter() - began
    assert 0.04 <= waited < 2.0, f"cekani ve fronte nebylo omezene ({waited:.2f} s)"
    assert excinfo.value.status is not None
    release.set()
    await task


@pytest.mark.asyncio
async def test_progress_estimate_appears_after_first_run(monkeypatch):
    """"Obvykle trva ~N s" se uci z predchozich behu (EMA)."""
    monkeypatch.setattr(report_jobs, "MAX_QUEUED_RENDERS", 0)
    assert report_jobs.typical_duration_s(14) is None
    async with report_jobs.render_slot(1, 14, "cs"):
        await asyncio.sleep(0.05)
    typical = report_jobs.typical_duration_s(14)
    assert typical is not None and typical > 0

    # Druhy beh uz zna odhad → umi rict procenta i ETA.
    async with report_jobs.render_slot(1, 14, "cs") as job:
        await asyncio.sleep(0.01)
        status = job.status()
    assert status["typical_s"] is not None
    assert isinstance(status["percent"], int)
    assert status["eta_s"] is not None


@pytest.mark.asyncio
async def test_slot_is_released_even_when_build_fails(monkeypatch):
    """Vyjimka v buildu nesmi natrvalo sezrat slot (jinak by report umrel az
    do restartu — presne ten stav, ktery resime)."""
    monkeypatch.setattr(report_jobs, "MAX_QUEUED_RENDERS", 0)
    with pytest.raises(RuntimeError):
        async with report_jobs.render_slot(1, 14, "cs"):
            raise RuntimeError("build selhal")
    # Slot je zase volny.
    async with report_jobs.render_slot(1, 14, "cs"):
        pass
    assert report_jobs.active_jobs() == []


# ═══════════════════════════════════════════════════════════════════════════
# 5) SOUBEZNA ZADOST O TYZ REPORT NESPUSTI DRUHY VYPOCET
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_concurrent_requests_for_same_report_build_once(monkeypatch):
    """Ctyri soubezne zadosti o TYZ report → JEDEN build, tri cache HITy.

    Testuje se PRODUKCNI ``_get_or_build_report_artifact`` (jen s podvrzenou
    cache a builderem), protoze prave tam ta ochrana zije. Na Pythonu 3.10
    (sandbox) se ``routers.report_html`` nenaimportuje kvuli PEP 701 f-stringum
    — proto importorskip; server i CI bezi na 3.12, kde test probehne.
    """
    rh = _import_report_html()

    builds = 0
    store: dict[str, str] = {}

    async def fake_build(rt, locale, db, job=None):
        nonlocal builds
        builds += 1
        await asyncio.sleep(0.15)   # simulace tezkeho renderu
        return "<html>report</html>"

    async def fake_revision(user_id, db):
        return "rev-1"

    async def fake_read(cache_key):
        return store.get(cache_key)

    async def fake_write(cache_key, artifact):
        store[cache_key] = artifact

    monkeypatch.setattr(rh, "_build_report_artifact", fake_build)
    monkeypatch.setattr(rh, "_report_data_revision", fake_revision)
    monkeypatch.setattr(rh, "_read_cached_artifact", fake_read)
    monkeypatch.setattr(rh, "_write_cached_artifact", fake_write)
    monkeypatch.setattr(rh, "_purge_expired_report_cache_sync", lambda: None)
    rh._REPORT_CACHE_LOCKS.clear()

    now = datetime.now(timezone.utc)
    rt = SimpleNamespace(id=1, user_id=1, period_days=14,
                         created_at=now, expires_at=now + timedelta(days=7))

    class _FakeDb:
        async def scalar(self, *_a, **_kw):
            return 1  # token je porad platny

    results = await asyncio.gather(*[
        rh._get_or_build_report_artifact(rt, "cs", _FakeDb()) for _ in range(4)
    ])

    assert builds == 1, f"soubezne zadosti spustily {builds} vypoctu misto jednoho"
    statuses = [status for _artifact, status in results]
    assert statuses.count("MISS") == 1
    assert statuses.count("HIT") == 3
    assert all(artifact == "<html>report</html>" for artifact, _ in results)


@pytest.mark.asyncio
async def test_busy_response_tells_the_user_what_is_happening(monkeypatch):
    """Misto holeho kodu musi uzivatel dostat stav — cesky i anglicky."""
    rh = _import_report_html()

    status = {
        "running": True, "period_days": 90, "started_at": "2026-08-03T19:00:00+00:00",
        "started_hhmm": "21:00", "elapsed_s": 12, "typical_s": 45, "eta_s": 33,
        # 🟡 F1-4 (7. 10. 2026): fáze vyká — dřív „Načítám a počítám tvá data".
        "percent": 27, "phase": "data", "phase_cs": "Načítám a počítám vaše data",
        "phase_en": "Loading and computing data", "queued": 1, "same_report": True,
    }
    request = SimpleNamespace(headers={"accept": "text/html"})
    resp = rh._report_busy_response(request, "cs", status)
    body = resp.body.decode("utf-8")
    assert resp.status_code == 503                      # chovani klientu beze zmeny
    assert resp.headers["Retry-After"] == "30"          # ETA 33 s -> strop 30
    assert "21:00" in body                              # "bezi od HH:MM"
    assert "27" in body                                 # "hotovo z X %"
    assert "45" in body                                 # "obvykle ~N s"
    assert "Načítám a počítám vaše data" in body        # aktualni faze
    # 🟡 F1-4: záporná kontrola — čekací stránka netyká
    assert "tvá data" not in body and "nemusíš" not in body

    # Strojovy klient (mobil) dostane stejna data strojove.
    json_req = SimpleNamespace(headers={"accept": "application/json"})
    json_resp = rh._report_busy_response(json_req, "cs", status)
    assert json_resp.status_code == 503
    assert b'"percent"' in json_resp.body

    # Anglicka mutace.
    en = rh._report_busy_response(request, "en", status).body.decode("utf-8")
    assert "Loading and computing data" in en

    # Zavod (build dobehl mezitim) — hlaska se degraduje, nespadne.
    none_resp = rh._report_busy_response(request, "cs", None)
    assert none_resp.status_code == 503

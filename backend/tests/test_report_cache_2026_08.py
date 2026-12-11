"""2026-08-04: report se generoval TRIKRAT + tiche selhani sekce ``nutrition``.

CO SE STALO V PROVOZU
---------------------
Produkcni log jednoho 90denniho reportu (4. 8. 2026)::

    09:12:00 -> 09:12:17   (17 s)  ep1   GET /export/report-data   (nahled v appce)
    09:12:31 -> 09:12:48   (17 s)  ep2   GET /report/{token}       (HTML pro lekare)
    09:12:52 -> 09:13:09   (17 s)  ep2   tentyz odkaz znovu

Majitel to popsal presne: "nejdriv to pracuje dlouho na telefonu, aby z toho
vypadnul link, a ten kdyz otevru, tak to pracuje znovu."

TRI NEZAVISLE PRICINY (kazda ma nize svuj test)
-----------------------------------------------
1. ``GET /export/report-data`` (nahled) NEMEL zadnou cache — a pocita PRESNE
   TOTEZ co HTML report (L-05 sjednotilo oba buildery na ``build_report_data``).
2. Klic cache HTML artefaktu obsahoval identitu TOKENU (``rt.created_at``).
   Kazde klepnuti na "Generovat report" zaklada NOVY token, takze i BYTE-
   IDENTICKY artefakt dostal jiny klic a stavel se cely znovu.
3. Otisk dat (``_report_data_revision``) zahrnoval i tabulky, ze kterych report
   NIC necte — pripojeni Dexcom/Libre/Garmin/Oura, ktera si pri kazdem pollu
   (~1-5 min) bumpnou ``updated_at``. Cache se tak rozpadala z duvodu, ktery
   nemuze zmenit ani jedno cislo v reportu.

CO SE NESMI ZTRATIT
-------------------
Cache nesmi NIKDY vratit report starsi nez posledni zmena dat. Testy nize proto
hlidaji obe strany: ze se stejna prace nedela dvakrat, A ZAROVEN ze po zmene
dat (i po pulnoci) vznikne novy vypocet.

Spusteni (z adresare backend/):
    DATABASE_URL=... JWT_SECRET_KEY=... ADMIN_PASSWORD=... \
        pytest tests/test_report_cache_2026_08.py -q --noconftest
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from routers import export_report as er


def _import_report_html():
    """``routers.report_html`` se na Pythonu < 3.12 nenaimportuje (PEP 701
    f-stringy v sablone). Server i CI bezi na 3.12."""
    try:
        from routers import report_html
    except SyntaxError:  # pragma: no cover — jen stary interpret
        pytest.skip("routers.report_html vyžaduje Python 3.12 (PEP 701 f-stringy)")
    return report_html


class _FakeDb:
    """Minimalni nahrada session: token je porad platny, zona je prazska."""

    def __init__(self):
        self.scalars_returned = 0

    async def scalar(self, *_a, **_kw):
        self.scalars_returned += 1
        return "Europe/Prague"


def _token(created_at, *, token_id=1, user_id=1, period_days=14):
    return SimpleNamespace(
        id=token_id, user_id=user_id, period_days=period_days,
        created_at=created_at,
        expires_at=created_at + timedelta(days=2))


class _CacheHarness:
    """Podvrzena cache + builder kolem PRODUKCNIHO _get_or_build_report_artifact.

    Pocitaji se SKUTECNA volani builderu, ne jen odpovedi — presne to je otazka
    "spustilo se to znovu?".
    """

    def __init__(self, rh, monkeypatch, revision="rev-1", window="2026-08-04"):
        self.rh = rh
        self.builds = 0
        self.store: dict[str, str] = {}
        self.revision = revision
        self.window = window
        self.payload = "<html>report v1</html>"

        async def fake_build(rt, locale, db, job=None):
            self.builds += 1
            return self.payload

        async def fake_revision(user_id, db):
            return self.revision

        async def fake_window(user_id, db):
            return self.window

        async def fake_read(cache_key):
            return self.store.get(cache_key)

        async def fake_write(cache_key, artifact):
            self.store[cache_key] = artifact

        monkeypatch.setattr(rh, "_build_report_artifact", fake_build)
        monkeypatch.setattr(rh, "_report_data_revision", fake_revision)
        monkeypatch.setattr(rh, "_report_window_key", fake_window)
        monkeypatch.setattr(rh, "_read_cached_artifact", fake_read)
        monkeypatch.setattr(rh, "_write_cached_artifact", fake_write)
        monkeypatch.setattr(rh, "_purge_expired_report_cache_sync", lambda: None)
        rh._REPORT_CACHE_LOCKS.clear()
        rh._LAST_SEEN_REVISION.clear()

    async def get(self, rt, locale="cs"):
        return await self.rh._get_or_build_report_artifact(rt, locale, _FakeDb())


# ═══════════════════════════════════════════════════════════════════════════
# 1) TYZ REPORT SE NESMI POCITAT DVAKRAT
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_same_link_opened_twice_builds_once(monkeypatch):
    """Druhe otevreni TEHOZ odkazu nesmi spustit druhy vypocet."""
    rh = _import_report_html()
    h = _CacheHarness(rh, monkeypatch)
    rt = _token(datetime.now(timezone.utc))

    _a1, s1 = await h.get(rt)
    _a2, s2 = await h.get(rt)

    assert h.builds == 1, f"druhé otevření spustilo {h.builds} výpočtu místo jednoho"
    assert (s1, s2) == ("MISS", "HIT")


@pytest.mark.asyncio
async def test_new_token_same_data_reuses_cached_artifact(monkeypatch):
    """PRICINA C.2: nove kliknuti na "Generovat report" = novy token.

    Obsah reportu na tokenu nezavisi (platnost odkazu se dosazuje az po vytazeni
    z cache), takze novy token musi dostat HOTOVY artefakt. Drive tady vznikal
    cely dalsi 17s build.
    """
    rh = _import_report_html()
    h = _CacheHarness(rh, monkeypatch)
    now = datetime.now(timezone.utc)

    _a1, s1 = await h.get(_token(now, token_id=1))
    # o minutu pozdeji zalozeny DALSI token pro tentyz report
    _a2, s2 = await h.get(_token(now + timedelta(minutes=1), token_id=2))

    assert h.builds == 1, "novy token spustil zbytecny druhý výpočet"
    assert (s1, s2) == ("MISS", "HIT")


@pytest.mark.asyncio
async def test_concurrent_requests_still_build_once(monkeypatch):
    """Ochrana pred soubeznym duplicitnim buildem (AUD7-015) zustava v platnosti."""
    rh = _import_report_html()
    h = _CacheHarness(rh, monkeypatch)

    async def slow_build(rt, locale, db, job=None):
        h.builds += 1
        await asyncio.sleep(0.1)
        return h.payload

    monkeypatch.setattr(rh, "_build_report_artifact", slow_build)
    rt = _token(datetime.now(timezone.utc))
    results = await asyncio.gather(*[h.get(rt) for _ in range(4)])

    assert h.builds == 1
    assert [s for _a, s in results].count("HIT") == 3


# ═══════════════════════════════════════════════════════════════════════════
# 2) ...ALE PO ZMENE DAT SE POCITAT MUSI (zadny zastaraly report)
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_data_change_invalidates_cache(monkeypatch):
    """Zmena otisku dat = novy vypocet a NOVY obsah, ne stara kopie."""
    rh = _import_report_html()
    h = _CacheHarness(rh, monkeypatch)
    rt = _token(datetime.now(timezone.utc))

    a1, _ = await h.get(rt)
    h.revision = "rev-2"          # pribyla/zmizela data uzivatele
    h.payload = "<html>report v2</html>"
    a2, s2 = await h.get(rt)

    assert h.builds == 2, "po změně dat se report NEPREPOCITAL — hrozi zastaraly report"
    assert s2 == "MISS"
    assert a1 != a2 and "v2" in a2


@pytest.mark.asyncio
async def test_midnight_rollover_invalidates_cache(monkeypatch):
    """Report konci lokalni pulnoci → po pulnoci je to JINE okno.

    Bez teto casti klice mohla cache s TTL 15 min pretahnout okno predchoziho
    dne do noveho dne.
    """
    rh = _import_report_html()
    h = _CacheHarness(rh, monkeypatch)
    rt = _token(datetime.now(timezone.utc))

    await h.get(rt)
    h.window = "2026-08-05"       # prehoupla se lokalni pulnoc
    _a, s2 = await h.get(rt)

    assert h.builds == 2 and s2 == "MISS"


@pytest.mark.asyncio
async def test_locale_is_not_shared(monkeypatch):
    """Ceska a anglicka mutace se nesmi navzajem servirovat."""
    rh = _import_report_html()
    h = _CacheHarness(rh, monkeypatch)
    rt = _token(datetime.now(timezone.utc))

    await h.get(rt, locale="cs")
    _a, s2 = await h.get(rt, locale="en")

    assert h.builds == 2 and s2 == "MISS"


@pytest.mark.asyncio
async def test_different_period_is_not_shared(monkeypatch):
    """14denni a 90denni report jsou jine dokumenty."""
    rh = _import_report_html()
    h = _CacheHarness(rh, monkeypatch)
    now = datetime.now(timezone.utc)

    await h.get(_token(now, period_days=14))
    _a, s2 = await h.get(_token(now, period_days=90, token_id=2))

    assert h.builds == 2 and s2 == "MISS"


def test_cache_key_ignores_token_but_not_data():
    """Primo na klici: token neni soucasti identity, data a okno ano."""
    rh = _import_report_html()
    base = dict(user_id=1, period_days=14, locale="cs",
                data_revision="rev-1", window_key="2026-08-04")
    k = rh._report_cache_key(**base)

    assert k == rh._report_cache_key(**base)                       # deterministicky
    assert k != rh._report_cache_key(**{**base, "data_revision": "rev-2"})
    assert k != rh._report_cache_key(**{**base, "window_key": "2026-08-05"})
    assert k != rh._report_cache_key(**{**base, "locale": "en"})
    assert k != rh._report_cache_key(**{**base, "period_days": 90})
    assert k != rh._report_cache_key(**{**base, "user_id": 2})
    # HTML artefakt a spoctena data spolu nesmi splynout
    assert k != rh._report_cache_key(**base, kind="data")
    # klic musi zustat per-user (na tom stoji invalidace i GDPR mazani)
    assert k.startswith("u1-")


# ═══════════════════════════════════════════════════════════════════════════
# 3) OTISK DAT: co do nej patri a co ne
# ═══════════════════════════════════════════════════════════════════════════
def test_sync_bookkeeping_is_out_of_revision_but_clinical_data_is_in():
    """PRICINA C.3.

    Vyloucit se smi JEN tabulka, ze ktere report nic necte. Test hlida obe
    strany: bookkeeping pripojeni je venku, klinicka data uvnitr.
    """
    rh = _import_report_html()
    excluded = rh._REVISION_EXCLUDED_TABLES

    for table in ("dexcom_connections", "libre_connections", "garmin_connections",
                  "oura_tokens", "garmin_ciq_agg_state"):
        assert table in excluded, f"{table} bumpne updated_at při každém pollu"
    for table in ("report_tokens", "report_snapshots", "audit_logs"):
        assert table in excluded, "vystupni/pristupova metadata (AUD7-014)"

    for table in ("glucose_readings", "insulin_doses", "meal_events", "meals",
                  "user_profiles", "rescue_events", "lab_results",
                  "hba1c_readings", "weight_readings", "blood_pressure_readings",
                  "sensor_sessions", "garmin_daily_data", "health_connect_daily"):
        assert table not in excluded, (
            f"{table} report ČTE — jeho změna MUSÍ cache zneplatnit")


def test_excluded_bookkeeping_tables_are_really_unused_by_the_report():
    """Pojistka proti tichemu rozjeti: kdyby report zacal cist napr.
    "posledni synchronizace zdroje", musi se tabulka z vyluk VYNDAT."""
    rh = _import_report_html()
    sources = "\n".join(
        (Path(er.__file__).read_text(encoding="utf-8"),
         Path(rh.__file__).read_text(encoding="utf-8")))
    for model in ("DexcomConnection", "LibreConnection", "GarminConnection",
                  "OuraToken", "GarminCiqAggState"):
        assert model not in sources, (
            f"{model} se v reportu používá → nesmí být ve vyjimkach otisku dat")


# ═══════════════════════════════════════════════════════════════════════════
# 4) SDILENE JADRO: nahled v appce a HTML report pocitaji JEDNOU
# ═══════════════════════════════════════════════════════════════════════════
class _CoreHarness:
    """Podvrzena cache jadra + pocitadlo skutecnych volani ``build_report_data``."""

    def __init__(self, rh, monkeypatch, revision="rev-1"):
        self.calls = 0
        self.store: dict[str, str] = {}
        self.revision = revision
        self.dumped = "{}"

        async def fake_core(user, days, db, **kw):
            self.calls += 1
            return SimpleNamespace(marker="core")

        async def fake_revision(user_id, db):
            return self.revision

        async def fake_window(user_id, db):
            return "2026-08-04"

        async def fake_read(cache_key):
            return self.store.get(cache_key)

        async def fake_write(cache_key, artifact):
            self.store[cache_key] = artifact

        monkeypatch.setattr(er, "build_report_data", fake_core)
        monkeypatch.setattr(rh, "_report_data_revision", fake_revision)
        monkeypatch.setattr(rh, "_report_window_key", fake_window)
        monkeypatch.setattr(rh, "_read_cached_artifact", fake_read)
        monkeypatch.setattr(rh, "_write_cached_artifact", fake_write)
        monkeypatch.setattr(er, "_core_cache_dump", lambda data: self.dumped)
        monkeypatch.setattr(er, "_core_cache_parse", lambda raw: (
            {"tz": "Europe/Prague", "locale": "cs",
             "cgm_primary": None, "cgm_segments": []},
            SimpleNamespace(marker="core")))
        er._CORE_CACHE_LOCKS.clear()


class _ProfileDb:
    """Session, ktera umi jen to, co cache jadra potrebuje (profil uzivatele)."""

    async def execute(self, *_a, **_kw):
        return SimpleNamespace(scalar_one_or_none=lambda: None)


@pytest.mark.asyncio
async def test_preview_and_html_report_share_one_core_build(monkeypatch):
    """PRICINA C.1: nahled (ep1) a otevreni odkazu (ep2) = JEDEN vypocet."""
    rh = _import_report_html()
    h = _CoreHarness(rh, monkeypatch)
    user = SimpleNamespace(id=1, email="x@example.com")

    await er.build_report_data_cached(user, 14, _ProfileDb(), request=None, locale="cs")
    await er.build_report_data_cached(user, 14, _ProfileDb(), request=None, locale="cs")
    await er.build_report_data_cached(user, 14, _ProfileDb(), request=None, locale="cs")

    assert h.calls == 1, f"jadro reportu se spocitalo {h.calls}x místo jednou"


@pytest.mark.asyncio
async def test_core_cache_recomputes_after_data_change(monkeypatch):
    """Sdilene jadro nesmi prezit zmenu dat."""
    rh = _import_report_html()
    h = _CoreHarness(rh, monkeypatch)
    user = SimpleNamespace(id=1, email="x@example.com")

    await er.build_report_data_cached(user, 14, _ProfileDb(), locale="cs")
    h.revision = "rev-2"
    await er.build_report_data_cached(user, 14, _ProfileDb(), locale="cs")

    assert h.calls == 2, "po změně dat se jadro reportu nepreposcitalo"


@pytest.mark.asyncio
async def test_core_cache_failure_never_hides_the_report(monkeypatch):
    """Rozbita cache = pomalejsi report, NE chybejici report."""
    rh = _import_report_html()
    h = _CoreHarness(rh, monkeypatch)

    async def boom(cache_key):
        raise OSError("disk plný")

    monkeypatch.setattr(rh, "_read_cached_artifact", boom)
    user = SimpleNamespace(id=1, email="x@example.com")

    data = await er.build_report_data_cached(user, 14, _ProfileDb(), locale="cs")
    assert data.marker == "core" and h.calls == 1


@pytest.mark.asyncio
async def test_concurrent_core_requests_build_once(monkeypatch):
    """Nahled a otevreni odkazu ve stejnou chvili → porad jeden vypocet."""
    rh = _import_report_html()
    h = _CoreHarness(rh, monkeypatch)

    async def slow_core(user, days, db, **kw):
        h.calls += 1
        await asyncio.sleep(0.1)
        return SimpleNamespace(marker="core")

    monkeypatch.setattr(er, "build_report_data", slow_core)
    user = SimpleNamespace(id=1, email="x@example.com")
    await asyncio.gather(*[
        er.build_report_data_cached(user, 14, _ProfileDb(), locale="cs")
        for _ in range(3)
    ])
    assert h.calls == 1


@pytest.mark.asyncio
async def test_core_cache_hit_restores_context_for_the_caller(monkeypatch):
    """PAST: ``run_cpu`` (asyncio.to_thread) kontext jen KOPIRUJE.

    Kdyby se contextvary dosazovaly uvnitr vlakna, volajici by po cache HITu
    zustal BEZ CGM arbitraze a 12mesicni trend by cetl jinou mnozinu radku nez
    zbytek reportu — tise, bez jakekoli chyby. Tenhle test jde skrz REALNOU
    obalku (dump + parse + dosazeni kontextu), jen s podvrzenym uloznym
    prostorem.
    """
    from zoneinfo import ZoneInfo

    rh = _import_report_html()
    store: dict[str, str] = {}
    calls = {"n": 0}
    boundary = datetime(2026, 7, 20, tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)

    async def fake_core(user, days, db, **kw):
        calls["n"] += 1
        # presne to, co dela skutecny builder: nastavi kontext buildu
        er._report_tz_var.set(ZoneInfo("Europe/Prague"))
        er._report_locale_var.set("cs")
        er._cgm_primary_var.set("dexcom_g7")
        er._cgm_segments_var.set([
            er._CgmSegment(None, boundary, "libre_ble", 10, 1440),
            er._CgmSegment(boundary, None, "dexcom_g7", 20, 288)])
        return er.ReportDataResponse(
            period_days=days, period_from=now.isoformat(),
            period_to=now.isoformat(), generated_at=now.isoformat(),
            cgm=er.ReportCGMData(), insulin=er.ReportInsulinData(),
            quality=er.ReportDataQuality(), advanced={"ok": True})

    async def fake_revision(user_id, db):
        return "rev-1"

    async def fake_window(user_id, db):
        return "2026-08-04"

    monkeypatch.setattr(er, "build_report_data", fake_core)
    monkeypatch.setattr(rh, "_report_data_revision", fake_revision)
    monkeypatch.setattr(rh, "_report_window_key", fake_window)
    monkeypatch.setattr(rh, "_read_cached_artifact",
                        lambda key: asyncio.sleep(0, store.get(key)))
    monkeypatch.setattr(rh, "_write_cached_artifact",
                        lambda key, art: asyncio.sleep(0, store.__setitem__(key, art)))
    er._CORE_CACHE_LOCKS.clear()
    user = SimpleNamespace(id=1, email="x@example.com")

    await er.build_report_data_cached(user, 14, _ProfileDb(), locale="cs")

    # kontext "zapomeneme" — HIT ho musi obnovit u VOLAJICIHO
    er._report_tz_var.set(er.REPORT_TZ)
    er._cgm_primary_var.set(None)
    er._cgm_segments_var.set([])

    data = await er.build_report_data_cached(user, 14, _ProfileDb(), locale="cs")

    assert calls["n"] == 1, "cache jadra netrefila"
    assert data.advanced == {"ok": True}
    assert er._cgm_primary_var.get() == "dexcom_g7"
    segments = er._cgm_segments_var.get()
    assert [s.source for s in segments] == ["libre_ble", "dexcom_g7"]
    assert segments[1].start == boundary
    assert er._report_tz_var.get().key == "Europe/Prague"


def test_core_cache_envelope_roundtrip_keeps_report_context():
    """Obalka musi vratit i KONTEXT buildu (zona + CGM arbitraz).

    Kdyby se contextvary neobnovily, navazujici 12mesicni trend by cetl JINOU
    mnozinu CGM radku nez zbytek reportu (fallback "vse krome manual/mock") a
    cisla by se rozesla — presne ta trida chyb, kvuli ktere contextvary vznikly.
    """
    from zoneinfo import ZoneInfo

    start = datetime(2026, 7, 1, tzinfo=timezone.utc)
    er._report_tz_var.set(ZoneInfo("Europe/Prague"))
    er._report_locale_var.set("en")
    er._cgm_primary_var.set("dexcom_g7")
    er._cgm_segments_var.set([
        er._CgmSegment(None, start, "libre_ble", 1234, 1440),
        er._CgmSegment(start, None, "dexcom_g7", 567, 288),
    ])
    data = er.ReportDataResponse(
        period_days=14, period_from=start.isoformat(),
        period_to=start.isoformat(), generated_at=start.isoformat(),
        cgm=er.ReportCGMData(), insulin=er.ReportInsulinData(),
        quality=er.ReportDataQuality(), advanced={"x": 1})
    raw = er._core_cache_dump(data)

    # kontext "zapomeneme" a necháme ho obnovit z cache
    er._report_tz_var.set(er.REPORT_TZ)
    er._report_locale_var.set("cs")
    er._cgm_primary_var.set(None)
    er._cgm_segments_var.set([])

    restored = er._core_cache_load(raw)
    assert restored.advanced == {"x": 1}
    assert restored.period_days == 14
    assert er._report_tz_var.get().key == "Europe/Prague"
    assert er._report_locale_var.get() == "en"
    assert er._cgm_primary_var.get() == "dexcom_g7"
    segments = er._cgm_segments_var.get()
    assert [s.source for s in segments] == ["libre_ble", "dexcom_g7"]
    assert segments[0].start is None and segments[0].end == start

    # ⚠️ ÚKLID (2026-08-27). Tenhle test schválně nechával contextvary
    # nastavené z cache — a `_report_locale_var` zůstalo na "en" pro CELÝ
    # zbytek procesu. Sedm testů v `test_report_misc_2026_07.py`
    # (`tdd_kg_interp`, který jede přes `_tr`) proto padalo, jakmile se
    # oba moduly spustily v jednom běhu — a vypadalo to jako regrese
    # reportu, přestože šlo o hygienu testů.
    er._report_locale_var.set("cs")
    er._report_tz_var.set(er.REPORT_TZ)
    er._cgm_primary_var.set(None)
    er._cgm_segments_var.set([])
    assert segments[1].expected_per_day == 288
    # obalka jine verze se NEPOUZIJE (nikdy necist stary tvar)
    assert er._core_cache_load(raw.replace('"v":1', '"v":999', 1)) is None


# ═══════════════════════════════════════════════════════════════════════════
# 5) TICHA CHYBA V SEKCI ``nutrition``
# ═══════════════════════════════════════════════════════════════════════════
def test_meal_event_has_no_carbs_column():
    """Presna pricina AttributeError: sacharidy na UDALOSTI jidla neexistuji.

    Zije jen v KATALOGU (``meals.carbs_grams``) a prepocitava se na porci —
    ``services/dose_enrichment.resolve_meal_carbs``. ``estimated_carbs`` je mrtvy
    stub (v DB vzdy NULL), takze ani ten se pouzit neda.
    """
    from models.meal import Meal
    from models.meal_event import MealEvent

    assert not hasattr(MealEvent, "carbs_grams")
    assert hasattr(Meal, "carbs_grams")
    assert hasattr(Meal, "default_portion_value")
    assert hasattr(Meal, "default_portion_unit")


def test_report_never_touches_a_nonexistent_model_attribute():
    """Staticka pojistka proti CELE TRIDE teto chyby.

    ``advanced["..."] = ...`` sekce jsou obalene ``try/except Exception``, takze
    preklep ve jmenu sloupce se v provozu projevi jen jako TICHE chybejici cast
    reportu. Tenhle test projde vsechny ``Model.atribut`` odkazy v builderu a
    overi, ze na modelu opravdu existuji.
    """
    from models.glucose_reading import GlucoseReading
    from models.insulin_dose import InsulinDose
    from models.meal import Meal
    from models.meal_event import MealEvent

    models = {"MealEvent": MealEvent, "Meal": Meal,
              "GlucoseReading": GlucoseReading, "InsulinDose": InsulinDose}
    source = Path(er.__file__).read_text(encoding="utf-8")
    missing = []
    for name, model in models.items():
        for attr in set(re.findall(rf"\b{name}\.([a-z_][a-z0-9_]*)\b", source)):
            if not hasattr(model, attr):
                missing.append(f"{name}.{attr}")
    assert not missing, f"report sahá na neexistujici sloupce: {sorted(missing)}"


def test_degraded_section_is_visible_in_the_html_report():
    """Pravidlo pozitivni detekce: kdyz sekce SELHALA, report to musi RICT.

    Do 4. 8. 2026 se ``degraded_sections`` propisovalo jen do JSON a do logu —
    ctenar HTML reportu nemel jak poznat rozdil mezi "tahle data neexistuji" a
    "vypocet spadl".
    """
    rh = _import_report_html()
    now = datetime.now(timezone.utc)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(), insulin=er.ReportInsulinData(),
        quality=er.ReportDataQuality(degraded_sections=["nutrition: AttributeError"]),
        advanced={})
    markup = rh._build_html(data, [], expires_str="e", remaining_str="r",
                            snapshots=[], locale="cs")
    assert "nutrition: AttributeError" in markup
    assert "nepodařilo spočítat" in markup

    # Kdyz je vse v poradku, zadny strasak se neukazuje.
    data.quality.degraded_sections = []
    clean = rh._build_html(data, [], expires_str="e", remaining_str="r",
                           snapshots=[], locale="cs")
    assert "nepodařilo spočítat" not in clean


# ═══════════════════════════════════════════════════════════════════════════
# 6) DEBUG LOGY NEPATRI DO PROVOZU
# ═══════════════════════════════════════════════════════════════════════════
def test_debug_logs_are_off_by_default():
    """``MEAL_DEBUG``/``EATING_WINDOW_DEBUG`` logovaly casy jidel a 90 hodnot
    na urovni WARNING pri KAZDEM renderu."""
    assert er._REPORT_DEBUG_LOGS is False, (
        "vyvojove debug logy reportu se zapinaji jen přes REPORT_DEBUG_LOGS=1")
    source = Path(er.__file__).read_text(encoding="utf-8")
    for marker in ("MEAL_DEBUG", "EATING_WINDOW_DEBUG"):
        for line in source.splitlines():
            if marker in line and "logger." in line:
                pytest.fail(f"{marker} se loguje přímo: {line.strip()}")


# ═══════════════════════════════════════════════════════════════════════════
# 7) ZRYCHLENI NESMI ZMENIT ANI JEDNO CISLO
# ═══════════════════════════════════════════════════════════════════════════
class _R:
    __slots__ = ("timestamp", "value")

    def __init__(self, ts, value):
        self.timestamp = ts
        self.value = value


def _reference_add_recovery_times(events, readings):
    """Puvodni (kvadraticka) implementace — referencni chovani."""
    for ev in events:
        ev["recovery_time_min"] = None
    if not events or not readings:
        return
    sorted_r = sorted(readings, key=lambda r: r.timestamp)
    for ev in events:
        start = datetime.fromisoformat(ev["start"])
        end = start + timedelta(minutes=ev["duration_min"] + 10)
        hypo_r = [r for r in sorted_r if start <= r.timestamp <= end and r.value < 3.9]
        if not hypo_r:
            continue
        nadir_r = min(hypo_r, key=lambda r: r.value)
        nadir_ts = nadir_r.timestamp
        prev_above = False
        for r in sorted_r:
            if r.timestamp <= nadir_ts:
                continue
            if r.value >= 4.0:
                if prev_above:
                    ev["recovery_time_min"] = round(
                        (r.timestamp - nadir_ts).total_seconds() / 60)
                    break
                prev_above = True
            else:
                prev_above = False


def test_add_recovery_times_is_identical_to_the_original():
    """Bisect misto dvou plnych skenu na kazdou hypo udalost (9,4 s -> 0,13 s
    na 90dennim reportu). Vysledek musi byt IDENTICKY vcetne shod a duplicit."""
    import random

    rnd = random.Random(20260804)
    base = datetime(2026, 5, 1, tzinfo=timezone.utc)
    readings = []
    value = 6.0
    for i in range(6000):
        value = min(15.0, max(2.2, value + rnd.gauss(0, 0.45)))
        readings.append(_R(base + timedelta(minutes=i), round(value, 1)))
    # duplicitni timestampy (dva zdroje CGM) + plocha mista se shodnou hodnotou
    readings += [_R(readings[i].timestamp, readings[i].value) for i in range(0, 6000, 97)]
    readings += [_R(base + timedelta(minutes=i), 3.5) for i in range(1000, 1010)]

    events = er.detect_hypo_events(sorted(readings, key=lambda r: r.timestamp))
    assert events, "test potřebuje aspoň jednu hypo událost"

    import copy
    expected = copy.deepcopy(events)
    actual = copy.deepcopy(events)
    _reference_add_recovery_times(expected, readings)
    er._add_recovery_times(actual, readings)

    assert ([e["recovery_time_min"] for e in expected]
            == [e["recovery_time_min"] for e in actual])
    # prazdne vstupy nesmi spadnout
    er._add_recovery_times([], readings)
    er._add_recovery_times(copy.deepcopy(events), [])


def test_within_last_2h_matches_the_original_any_loop():
    """"Bylo jidlo v poslednich 2 h?" pres bisect == puvodni any() smycka,
    vcetne obou hranic intervalu (dolni inkluzivni, horni vylucna)."""
    import bisect as _b
    import random

    rnd = random.Random(7)
    base = datetime(2026, 6, 1, tzinfo=timezone.utc)
    meals = sorted(base + timedelta(minutes=rnd.randrange(0, 20000))
                   for _ in range(200))
    two_h = timedelta(hours=2)

    samples = [base + timedelta(minutes=rnd.randrange(0, 20000)) for _ in range(2000)]
    for m in meals:  # presne hranicni pripady
        samples += [m, m + timedelta(seconds=1), m + two_h,
                    m + two_h + timedelta(seconds=1), m - timedelta(seconds=1)]

    for ts in samples:
        original = any(0 < (ts - mt).total_seconds() <= 7200 for mt in meals)
        fast = _b.bisect_left(meals, ts) > _b.bisect_left(meals, ts - two_h)
        assert original == fast, f"rozdíl pro {ts}"


# ═══════════════════════════════════════════════════════════════════════════
# 5) HORIZONT OTISKU DAT (2026-08-04)
#
# PROBLEM: `_report_data_revision` pocital otisk pres VSECHNY radky uzivatele.
# Dexcom pridava mereni kazdych 5 minut -> jiny count(*) -> jiny otisk -> jiny
# klic cache -> plny prepocet (~10 s). Cache reportu tak nevydrzela ani do
# dalsiho mereni, prestoze 30/90denni retrospektivni report konci LOKALNI
# PULNOCI a cerstve mereni uz je za hranici jeho okna.
#
# CO SE NESMI ZTRATIT: AUD7-014 — cache nesmi servirovat SMAZANA PHI. Testy
# nize hlidaji OBE strany: mereni ZA horizontem cache nerozbije, ale smazani
# NEBO zmena ceholiv UVNITR okna ji rozbije okamzite.
# ═══════════════════════════════════════════════════════════════════════════
from sqlalchemy import (  # noqa: E402
    Column, DateTime, Integer, MetaData, Table, create_engine, delete as sa_delete,
    insert as sa_insert, update as sa_update,
)


def _revision_fixture():
    """Mala nahradni "databaze" s jednou tabulkou tvaru glucose_readings.

    `_report_data_revision` chodi pres `Base.metadata.sorted_tables`, takze
    staci podvrhnout metadata — pocita se PRODUKCNI kod, ne jeho kopie.
    """
    md = MetaData()
    table = Table(
        "glucose_readings", md,
        Column("id", Integer, primary_key=True),
        Column("user_id", Integer),
        Column("created_at", DateTime(timezone=True)),
        Column("updated_at", DateTime(timezone=True)),
        Column("timestamp", DateTime(timezone=True)),
    )
    engine = create_engine("sqlite://")
    md.create_all(engine)
    return md, table, engine


class _SqlDb:
    """Adapter: async rozhrani session nad synchronnim SQLite spojenim."""

    def __init__(self, conn):
        self.conn = conn

    async def execute(self, stmt, *a, **kw):
        return self.conn.execute(stmt)

    async def scalar(self, *_a, **_kw):
        return 1  # token je porad platny (kontrola pred zapisem cache)


def _seed_history(conn, table, now):
    """Historie uvnitr reportoveho okna (30 mereni po 5 minutach, > 1 h zpet)."""
    conn.execute(sa_insert(table), [
        {
            "user_id": 1,
            "created_at": now - timedelta(hours=2, minutes=5 * i),
            "updated_at": now - timedelta(hours=2, minutes=5 * i),
            "timestamp": now - timedelta(hours=2, minutes=5 * i),
        }
        for i in range(30)
    ])


def test_revision_horizon_is_quantized_above_the_cgm_period():
    """Kvantum horizontu musi byt VETSI nez perioda CGM pollu (Dexcom 5 min),
    jinak by se otisk menil dal a cache by nemela sanci prezit."""
    rh = _import_report_html()
    assert rh._REVISION_HORIZON_QUANTUM_SECONDS > 5 * 60

    base = datetime(2026, 8, 4, 10, 0, tzinfo=timezone.utc)
    q = rh._REVISION_HORIZON_QUANTUM_SECONDS
    # Cokoli uvnitr tehoz kvanta ma STEJNY horizont (jinak by kazdy request
    # dostal jiny klic), hranice kvanta ho posune.
    assert rh._revision_horizon(base) == rh._revision_horizon(
        base + timedelta(seconds=q - 1))
    assert rh._revision_horizon(base + timedelta(seconds=q)) > rh._revision_horizon(base)
    assert rh._revision_horizon(base) <= base


def test_table_without_created_at_is_never_time_filtered():
    """Fail-safe: bez casove kotvy se tabulka pocita CELA (smerem k prepoctu),
    nikdy se tise nevypusti z otisku."""
    rh = _import_report_html()
    md = MetaData()
    t = Table("weird", md, Column("user_id", Integer),
              Column("updated_at", DateTime(timezone=True)))
    assert rh._revision_time_filter(t, datetime.now(timezone.utc)) is None


@pytest.mark.asyncio
async def test_new_cgm_reading_after_horizon_keeps_the_revision(monkeypatch):
    """JADRO OPRAVY: mereni, ktere dorazi ZA horizontem, otiskem nehne."""
    rh = _import_report_html()
    md, table, engine = _revision_fixture()
    monkeypatch.setattr(rh, "Base", SimpleNamespace(metadata=md))
    now = datetime.now(timezone.utc)

    with engine.begin() as conn:
        _seed_history(conn, table, now)
        db = _SqlDb(conn)
        before = await rh._report_data_revision(1, db)
        # Dexcom prave pridal dalsi mereni (created_at i timestamp = ted)
        conn.execute(sa_insert(table), [
            {"user_id": 1, "created_at": now, "updated_at": now, "timestamp": now}])
        after = await rh._report_data_revision(1, db)

    assert before == after, "nove měření za horizontem pořád rozbiji cache reportu"


@pytest.mark.asyncio
async def test_hard_delete_inside_window_still_changes_the_revision(monkeypatch):
    """AUD7-014: HARD-DELETE radku uvnitr okna MUSI otisk zmenit — jinak by
    sifrovana cache mohla dal servirovat smazana zdravotni data."""
    rh = _import_report_html()
    md, table, engine = _revision_fixture()
    monkeypatch.setattr(rh, "Base", SimpleNamespace(metadata=md))
    now = datetime.now(timezone.utc)

    with engine.begin() as conn:
        _seed_history(conn, table, now)
        db = _SqlDb(conn)
        before = await rh._report_data_revision(1, db)
        # smaze se STARSI (ne maximalni) radek — presne pripad z AUD7-014
        conn.execute(sa_delete(table).where(table.c.id == 5))
        after = await rh._report_data_revision(1, db)

    assert before != after, "smazani řádku uvnitř okna neinvalidovalo cache (AUD7-014)"


@pytest.mark.asyncio
async def test_update_inside_window_still_changes_the_revision(monkeypatch):
    """Oprava hodnoty uvnitr okna (bez zmeny poctu radku) taky musi MISSnout."""
    rh = _import_report_html()
    md, table, engine = _revision_fixture()
    monkeypatch.setattr(rh, "Base", SimpleNamespace(metadata=md))
    now = datetime.now(timezone.utc)

    with engine.begin() as conn:
        _seed_history(conn, table, now)
        db = _SqlDb(conn)
        before = await rh._report_data_revision(1, db)
        conn.execute(sa_update(table).where(table.c.id == 5).values(updated_at=now))
        after = await rh._report_data_revision(1, db)

    assert before != after, "změna řádku uvnitř okna neinvalidovala cache"


@pytest.mark.asyncio
async def test_backfilled_history_invalidates_immediately(monkeypatch):
    """Zpetne dolita historie (created_at = ted, ale klinicky cas STARY) je
    obsahem reportu -> nesmi cekat na dalsi horizont, musi MISSnout hned."""
    rh = _import_report_html()
    md, table, engine = _revision_fixture()
    monkeypatch.setattr(rh, "Base", SimpleNamespace(metadata=md))
    now = datetime.now(timezone.utc)

    with engine.begin() as conn:
        _seed_history(conn, table, now)
        db = _SqlDb(conn)
        before = await rh._report_data_revision(1, db)
        conn.execute(sa_insert(table), [
            {"user_id": 1, "created_at": now, "updated_at": now,
             "timestamp": now - timedelta(days=3)}])
        after = await rh._report_data_revision(1, db)

    assert before != after, "import historie se do reportu nepromitl (stary report)"


class _RealRevisionHarness:
    """Jako _CacheHarness, ale otisk dat se pocita SKUTECNE (nad SQLite)."""

    def __init__(self, rh, monkeypatch, md):
        self.rh = rh
        self.builds = 0
        self.store: dict[str, str] = {}

        async def fake_build(rt, locale, db, job=None):
            self.builds += 1
            return "<html>report</html>"

        async def fake_window(user_id, db):
            return "2026-08-04"

        async def fake_read(cache_key):
            return self.store.get(cache_key)

        async def fake_write(cache_key, artifact):
            self.store[cache_key] = artifact

        monkeypatch.setattr(rh, "Base", SimpleNamespace(metadata=md))
        monkeypatch.setattr(rh, "_build_report_artifact", fake_build)
        monkeypatch.setattr(rh, "_report_window_key", fake_window)
        monkeypatch.setattr(rh, "_read_cached_artifact", fake_read)
        monkeypatch.setattr(rh, "_write_cached_artifact", fake_write)
        monkeypatch.setattr(rh, "_purge_expired_report_cache_sync", lambda: None)
        rh._REPORT_CACHE_LOCKS.clear()
        rh._LAST_SEEN_REVISION.clear()

    async def get(self, rt, db):
        return await self.rh._get_or_build_report_artifact(rt, "cs", db)


@pytest.mark.asyncio
async def test_end_to_end_hit_after_new_reading_miss_after_delete(monkeypatch):
    """Cela cesta cache: nove mereni za horizontem = HIT, smazani radku = MISS."""
    rh = _import_report_html()
    md, table, engine = _revision_fixture()
    h = _RealRevisionHarness(rh, monkeypatch, md)
    now = datetime.now(timezone.utc)
    rt = _token(now)

    with engine.begin() as conn:
        _seed_history(conn, table, now)
        db = _SqlDb(conn)

        _a, s1 = await h.get(rt, db)
        assert s1 == "MISS" and h.builds == 1        # prvni sestaveni

        conn.execute(sa_insert(table), [
            {"user_id": 1, "created_at": now, "updated_at": now, "timestamp": now}])
        _a, s2 = await h.get(rt, db)
        assert s2 == "HIT", "nove CGM měření pořád vyhazuje cache reportu"
        assert h.builds == 1, f"report se prepocital {h.builds}x kvuli novemu měření"

        conn.execute(sa_delete(table).where(table.c.id == 5))
        _a, s3 = await h.get(rt, db)
        assert s3 == "MISS", "smazana data by se dal servirovala z cache (AUD7-014)"
        assert h.builds == 2


# ═══════════════════════════════════════════════════════════════════════════
# 6) PREDSTRANKA "Připravujeme report" (GB-REP-PRELOAD, 2026-08-04)
#
# PROBLEM (slovy majitele): "Pri otvirani toho HTML reportu proste nic nenaskoci
# a jen cekas na prazdne strance, jako kdyby nesel internet."
#
# CO SE MUSI DRZET (a co hlidaji testy nize):
#   * cache HIT  -> predstranka se NEUKAZE VUBEC, jde rovnou report;
#   * studeny start -> odpoved je OKAMZITA (ne az za ~10 s) a je to predstranka;
#   * TOKEN se nikde v predstrance neobjevi (ani v tele, ani v titulku);
#   * neplatny/revokovany odkaz -> lidska ceska veta, zadny technicky vypis
#     a zadne rozliseni "neexistuje" vs "vyprsel";
#   * zadna PHI a zadna vymyslena procenta v predstrance;
#   * strojovy klient (mobil, curl) ma PRESNE puvodni chovani;
#   * bez JS to funguje pres <noscript> + <meta refresh>;
#   * deset otevrenych zalozek = JEDEN vypocet.
# ═══════════════════════════════════════════════════════════════════════════
import json  # noqa: E402
import time  # noqa: E402

from fastapi import HTTPException  # noqa: E402
from starlette.requests import Request  # noqa: E402

# Zamerne "vypada jako opravdovy bearer" — testy overuji, ze se NIKDE neobjevi.
_GOOD_TOKEN = "s3cr3t-report-token-abcdef0123456789"
_BAD_TOKEN = "expired-or-revoked-token-999"


def _request(accept: str = "text/html,application/xhtml+xml,*/*;q=0.8",
             path: str | None = None) -> Request:
    return Request({
        "type": "http", "http_version": "1.1", "method": "GET",
        "scheme": "https", "server": ("gluco.test", 443), "root_path": "",
        "path": path or f"/report/{_GOOD_TOKEN}", "query_string": b"",
        "client": ("203.0.113.9", 51234),
        "headers": [(b"accept", accept.encode()), (b"host", b"gluco.test"),
                    (b"accept-language", b"cs-CZ,cs;q=0.9")],
    })


def _visible_text(markup: str) -> str:
    """Text, ktery ctenar OPRAVDU vidi — bez <style>, <script> a znacek."""
    without = re.sub(r"<(script|style)\b.*?</\1>", " ", markup,
                     flags=re.S | re.I)
    without = re.sub(r"<noscript>.*?</noscript>", " ", without, flags=re.S | re.I)
    return re.sub(r"<[^>]+>", " ", without)


class _FakeSession:
    """Session pro pozadi ulohy: token je platny, ostatni dotazy jsou zaslepene."""

    def __init__(self, token):
        self._token = token

    async def get(self, _model, _pk):
        return self._token

    async def scalar(self, *_a, **_kw):
        return 1

    async def execute(self, *_a, **_kw):  # pragma: no cover — obranne
        raise AssertionError("pozadi uloha nesmí sahat na neodstinene dotazy")

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False


class _Preload:
    """Harness kolem PRODUKCNICH endpointu ``get_html_report[_status]``.

    Odstineno je jen okoli (DB, sifrovana cache, samotny builder) — rozhodovani
    "predstranka vs. report", planovani ulohy i vsechny texty se pocitaji
    skutecnym kodem.
    """

    def __init__(self, rh, monkeypatch, *, build_delay=0.0, build_error=None):
        self.rh = rh
        self.builds = 0
        self.store: dict[str, str] = {}
        self.accesses = 0
        self.build_delay = build_delay
        self.build_error = build_error
        self.token = _token(datetime.now(timezone.utc))
        # Pozadi uloha kontroluje platnost odkazu ZNOVU (expirace+revokace),
        # takze fake token musi mit i revoked_at.
        self.token.revoked_at = None

        async def fake_validate(token, db, locale=None):
            if token != _GOOD_TOKEN:
                raise HTTPException(status_code=404, detail="report.not_found")
            return self.token

        async def fake_locale(rt, request, db):
            return "cs"

        async def fake_build(rt, locale, db, job=None):
            self.builds += 1
            if self.build_delay:
                await asyncio.sleep(self.build_delay)
            if self.build_error:
                raise self.build_error
            return "<html>REPORT-BODY 7,2 mmol/L</html>"

        async def fake_revision(user_id, db):
            return "rev-preload"

        async def fake_window(user_id, db):
            return "2026-08-04"

        async def fake_read(cache_key):
            return self.store.get(cache_key)

        async def fake_write(cache_key, artifact):
            self.store[cache_key] = artifact

        async def fake_access(rt, db, request):
            self.accesses += 1

        import database as _database
        monkeypatch.setattr(_database, "AsyncSessionLocal",
                            lambda: _FakeSession(self.token))
        monkeypatch.setattr(rh, "_validate_token", fake_validate)
        monkeypatch.setattr(rh, "_resolve_report_locale", fake_locale)
        monkeypatch.setattr(rh, "_build_report_artifact", fake_build)
        monkeypatch.setattr(rh, "_report_data_revision", fake_revision)
        monkeypatch.setattr(rh, "_report_window_key", fake_window)
        monkeypatch.setattr(rh, "_read_cached_artifact", fake_read)
        monkeypatch.setattr(rh, "_write_cached_artifact", fake_write)
        monkeypatch.setattr(rh, "_purge_expired_report_cache_sync", lambda: None)
        monkeypatch.setattr(rh, "_record_access", fake_access)
        rh._REPORT_CACHE_LOCKS.clear()
        rh._LAST_SEEN_REVISION.clear()
        rh._REPORT_PREPARE_TASKS.clear()
        rh._REPORT_PREPARE_KEYS.clear()
        rh._REPORT_PREPARE_ERRORS.clear()

    async def open(self, token=_GOOD_TOKEN, accept=None):
        req = _request(accept) if accept else _request()
        return await self.rh.get_html_report(token, req, db=_FakeDb())

    async def status(self, token=_GOOD_TOKEN):
        return await self.rh.get_html_report_status(
            token, _request(accept="application/json"), db=_FakeDb())

    async def prime(self):
        """Predstav si, ze uz se report jednou postavil (= je v cache)."""
        await self.rh._get_or_build_report_artifact(self.token, "cs", _FakeDb())

    async def drain(self, timeout=10.0):
        """Pockej, az dobehnou vsechny naplanovane ulohy na pozadi."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            tasks = [t for t in self.rh._REPORT_PREPARE_TASKS.values()
                     if not t.done()]
            if not tasks:
                await asyncio.sleep(0)
                return
            await asyncio.wait(tasks, timeout=timeout)
        raise AssertionError("uloha na pozadi nedobehla")


@pytest.mark.asyncio
async def test_cached_report_never_shows_the_interstitial(monkeypatch):
    """POZADAVEK 4: report v cache -> rovnou obsah, zadna predstranka."""
    rh = _import_report_html()
    h = _Preload(rh, monkeypatch)
    await h.prime()

    resp = await h.open()

    assert resp.status_code == 200
    body = resp.body.decode()
    assert "REPORT-BODY" in body
    assert "Připravujeme" not in body, "predstranka se ukazala i při cache HIT"
    assert h.builds == 1, "cache HIT presto něco pocital"
    assert h.accesses == 1, "audit pristupu se nezapsal u ODESLANEHO reportu"


@pytest.mark.asyncio
async def test_cold_start_answers_immediately_with_the_interstitial(monkeypatch):
    """POZADAVEK 1: studeny start neceka na dopocet — odpoved je hned."""
    rh = _import_report_html()
    h = _Preload(rh, monkeypatch, build_delay=2.0)

    t0 = time.monotonic()
    resp = await h.open()
    elapsed = time.monotonic() - t0

    assert resp.status_code == 202
    assert elapsed < 1.0, f"odpoved trvala {elapsed:.2f} s — ctenar zase ceka"
    body = resp.body.decode()
    assert "Připravujeme váš report" in body
    assert "GlucoBite" in body
    assert "REPORT-BODY" not in body
    assert h.accesses == 0, "audit report.viewed se zapsal, aniz se odeslala PHI"

    # ...a jakmile uloha dobehne, dalsi otevreni uz je hotovy report.
    await h.drain()
    assert h.builds == 1
    second = await h.open()
    assert second.status_code == 200
    assert "REPORT-BODY" in second.body.decode()


@pytest.mark.asyncio
async def test_interstitial_leaks_neither_token_nor_phi(monkeypatch):
    """OMEZENI: token se nesmi objevit v tele, v titulku ani v hlavickach;
    v predstrance nesmi byt zadna PHI a zadna vymyslena procenta."""
    rh = _import_report_html()
    h = _Preload(rh, monkeypatch, build_delay=2.0)
    resp = await h.open()
    body = resp.body.decode()
    await h.drain()

    assert _GOOD_TOKEN not in body, "TOKEN JE VE ZDROJAKU PREDSTRANKY"
    assert _GOOD_TOKEN not in json.dumps(dict(resp.headers))
    title = re.search(r"<title>(.*?)</title>", body, re.S).group(1)
    assert _GOOD_TOKEN not in title and "token" not in title.lower()
    # Referer: odchozi odkaz nesmi token vynest na cizi server.
    assert 'name="referrer" content="no-referrer"' in body
    assert "no-referrer" in rh._PREPARE_JS  # i samotne doptavani

    text = _visible_text(body)
    assert "mmol" not in text and "REPORT-BODY" not in text
    assert re.search(r"\d+\s*%", text) is None, "predstranka ukazuje procenta"
    assert "Hotovo z" not in text
    assert resp.headers["cache-control"] == "no-store"
    assert "noindex" in resp.headers["x-robots-tag"]


@pytest.mark.asyncio
async def test_invalid_and_revoked_links_get_one_human_sentence(monkeypatch):
    """POZADAVEK 5: lekarka dostane ceskou vetu a navod, ne technicky vypis —
    a text NEROZLISUJE 'neexistuje' od 'vyprsel/revokovan' (zadny oracle)."""
    rh = _import_report_html()
    h = _Preload(rh, monkeypatch)

    a = await h.open(token=_BAD_TOKEN)
    b = await h.open(token="úplné-jiný-nesmysl")

    assert a.status_code == b.status_code == 404
    body = a.body.decode()
    assert body == b.body.decode(), "chybova stranka rozlisuje typ neplatnosti"
    assert "Odkaz na report už není platný" in body
    assert "vygeneroval nový odkaz" in body, "chybí navod, co má lekarka delat"
    for leak in ("Traceback", "HTTPException", "report.not_found",
                 _BAD_TOKEN, "500", "404"):
        assert leak not in body, f"chybova stranka prozrazuje {leak!r}"
    assert h.builds == 0, "neplatny odkaz spustil výpočet"


@pytest.mark.asyncio
async def test_machine_clients_keep_the_original_synchronous_behaviour(monkeypatch):
    """OMEZENI: mobil/curl (Accept bez text/html) nesmi zmenit chovani."""
    rh = _import_report_html()
    h = _Preload(rh, monkeypatch)

    resp = await h.open(accept="*/*")

    assert resp.status_code == 200, "strojovy klient dostal predstranku"
    assert "REPORT-BODY" in resp.body.decode()
    assert h.builds == 1

    with pytest.raises(HTTPException) as exc:
        await h.open(token=_BAD_TOKEN, accept="application/json")
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_ten_open_tabs_start_exactly_one_build(monkeypatch):
    """Deduplikace: opakovane otevreni (nebo meta refresh bez JS) nesmi
    spustit druhy vypocet."""
    rh = _import_report_html()
    h = _Preload(rh, monkeypatch, build_delay=1.0)

    for _ in range(10):
        resp = await h.open()
        assert resp.status_code == 202
    await h.drain()

    assert h.builds == 1, f"report se pocital {h.builds}x místo jednou"


@pytest.mark.asyncio
async def test_status_endpoint_says_ready_only_when_it_really_is(monkeypatch):
    """Doptavani: dokud neni artefakt v cache, stav je 'working'; jakmile je,
    je 'ready'. Odpoved neobsahuje zadna PHI ani kus reportu."""
    rh = _import_report_html()
    h = _Preload(rh, monkeypatch, build_delay=1.0)

    await h.open()                      # studeny start -> uloha bezi
    working = json.loads((await h.status()).body)
    assert working["state"] == "working"
    assert working["message"]
    assert "percent" not in working, "stav vymysli procenta"
    assert not any(k in working for k in ("name", "glucose", "tir", "html"))

    await h.drain()
    ready = json.loads((await h.status()).body)
    assert ready == {"state": "ready"}


@pytest.mark.asyncio
async def test_status_endpoint_honours_revocation(monkeypatch):
    """Doptavani nesmi byt obchvat kontroly tokenu: neplatny -> 404, a to
    JESTE PREDTIM, nez se cokoli spocita nebo prozradi."""
    rh = _import_report_html()
    h = _Preload(rh, monkeypatch)

    with pytest.raises(HTTPException) as exc:
        await h.status(token=_BAD_TOKEN)

    assert exc.value.status_code == 404
    assert h.builds == 0
    assert not rh._REPORT_PREPARE_TASKS, "neplatny odkaz naplanoval výpočet"


@pytest.mark.asyncio
async def test_repeated_background_failure_ends_with_a_human_error_page(monkeypatch):
    """POZADAVEK 5: kdyz build spadne, predstranka se NEZACYKLI — druhy pokus
    jde synchronne a skonci srozumitelnou ceskou hlaskou."""
    rh = _import_report_html()
    h = _Preload(rh, monkeypatch, build_error=RuntimeError("rozbity build"))

    first = await h.open()
    assert first.status_code == 202
    await h.drain()

    second = await h.open()
    assert second.status_code == 503
    body = second.body.decode()
    assert "Report se teď nepodařilo připravit" in body
    assert "zkuste prosím načíst stránku" in body
    assert "rozbity build" not in body and "RuntimeError" not in body


@pytest.mark.asyncio
async def test_page_works_without_javascript(monkeypatch):
    """POZADAVEK 6: bez JS musi stranka fungovat jako dosud."""
    rh = _import_report_html()
    h = _Preload(rh, monkeypatch, build_delay=1.0)
    body = (await h.open()).body.decode()
    await h.drain()

    assert "<noscript><meta http-equiv=\"refresh\"" in body, \
        "bez JS by ctenar zustal na predstrance navzdy"
    assert "meta http-equiv=\"refresh\"" not in body.split("<noscript>")[0], \
        "meta refresh je i mimo <noscript> — s JS by prerusil doptavani"
    assert "načtěte ji prosím ručně" in body


def test_every_real_build_phase_has_a_truthful_sentence():
    """POZADAVEK 3: hlasky nesmi lhat — kazda odpovida SKUTECNE fazi builderu
    a bez znalosti behu se pouzije neutralni veta, ktera plati vzdy."""
    rh = _import_report_html()
    from services import report_jobs

    for key, _cs, _en, _floor in report_jobs.PHASES:
        assert key in rh._PREPARE_PHASE_TEXT_CS, f"fáze {key} nemá ceskou vetu"
        assert key in rh._PREPARE_PHASE_TEXT_EN, f"fáze {key} nemá anglickou vetu"

    assert rh._prepare_phase_message(None, True) == rh._PREPARE_PHASE_FALLBACK_CS
    assert rh._prepare_phase_message({}, True) == rh._PREPARE_PHASE_FALLBACK_CS
    # Bezi CIZI report — rikat "nacitame vase data" by byla lez.
    foreign = rh._prepare_phase_message(
        {"phase": "data", "same_report": False}, True)
    assert foreign == rh._PREPARE_PHASE_TEXT_CS["queued"]
    # Neznama (budouci) faze nesmi vyrobit prazdnou nebo vymyslenou vetu.
    assert rh._prepare_phase_message(
        {"phase": "něco-noveho", "same_report": True}, True) == \
        rh._PREPARE_PHASE_FALLBACK_CS


@pytest.mark.rate_limit_on
def test_status_polling_does_not_eat_the_reports_own_rate_limit():
    """Doptavani ma vlastni kbelik podle tokenu, ale STEJNY kbelik podle IP —
    ochrana proti hadani odkazu se tedy nemeni, jen se predstranka nezakousne
    do limitu, ktery patri samotnemu reportu.

    Marker `rate_limit_on` (2026-09-03): conftest limiter pro celou sadu VYPINA,
    aby si testy navzajem nevycerpavaly kbelik. Bez markeru by se tenhle test
    tise PRESKAKOVAL vsude, kde je ENVIRONMENT=test — tedy prakticky vzdy.
    """
    from middleware import rate_limit as rl
    if not rl._ENABLED:  # pragma: no cover — jen pri behu s --noconftest
        pytest.skip("rate limit je v tomhle prostredi vypnuty")
    rl._buckets.clear()
    req = _request()
    try:
        for _ in range(40):          # ~3 minuty doptavani jedne zalozky
            rl.public_report_status_rate_limit(req, _GOOD_TOKEN)
        rl.public_report_rate_limit(req, _GOOD_TOKEN)   # report se porad otevre
    finally:
        rl._buckets.clear()

    # A limit na SAMOTNY report zustava presne tam, kde byl (30/min).
    try:
        with pytest.raises(HTTPException) as exc:
            for _ in range(31):
                rl.public_report_rate_limit(req, _GOOD_TOKEN)
        assert exc.value.status_code == 429
    finally:
        rl._buckets.clear()


def test_foreign_job_never_leaks_its_timings_into_our_page():
    """Kdyz render slot drzi report JINEHO pacienta, nesmi se jeho casy
    (ani delka jeho obdobi) objevit v nasi odpovedi — a uz vubec ne jako
    "vas report bezi uz N s"."""
    rh = _import_report_html()
    from services import report_jobs

    job = report_jobs.ReportJob(user_id=99, period_days=90, locale="cs")
    report_jobs._ACTIVE.append(job)
    try:
        mine = report_jobs.current_status(user_id=1, period_days=14)
        assert mine is not None and mine["same_report"] is False
        for leaked in ("period_days", "started_at", "started_hhmm",
                       "elapsed_s", "eta_s", "percent", "typical_s"):
            assert leaked not in mine, f"cizi report prozradil {leaked!r}"

        page = rh._report_pending_response(_request(), "cs", mine).body.decode()
        assert 'data-elapsed="0"' in page, "pocitadlo prevzalo cizi čas"
        assert "Čekáme na volnou kapacitu serveru" in page
    finally:
        report_jobs._ACTIVE.remove(job)


def test_background_prepare_tasks_are_capped():
    """STABILITA: kazda uloha na pozadi drzi jedno DB spojeni. Strop je proto
    tvrdy — jinak by N studenych reportu pripravilo CGM/alarm cesty o pool."""
    rh = _import_report_html()
    assert 1 <= rh._REPORT_PREPARE_MAX_TASKS <= 8


@pytest.mark.asyncio
async def test_capacity_cap_defers_instead_of_dropping(monkeypatch):
    """Pri plnem stropu se uloha nezalozi, ale ctenar porad dostane
    predstranku — a dalsi tik doptavani ulohu zalozi, jakmile je misto."""
    rh = _import_report_html()
    h = _Preload(rh, monkeypatch, build_delay=0.4)
    monkeypatch.setattr(rh, "_REPORT_PREPARE_MAX_TASKS", 0)

    resp = await h.open()
    assert resp.status_code == 202
    assert not rh._REPORT_PREPARE_TASKS and h.builds == 0

    monkeypatch.setattr(rh, "_REPORT_PREPARE_MAX_TASKS", 4)
    again = json.loads((await h.status()).body)
    assert again["state"] == "working"
    await h.drain()
    assert h.builds == 1, "po uvolneni kapacity se uloha nezalozila"

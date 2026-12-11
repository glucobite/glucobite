"""Vlna V5-C (realizace auditu 2026-09-23) — cache reportů, joby, logy, nginx, migrace env
+ přesunuté položky reportu z V3/V4 (``vlny/PREDAT.md``).

⭐ Každý test s hvězdičkou „DNES SPADNE → PO OPRAVĚ PROJDE" (DK7). Ověřeno
puštěním proti kódu PŘED V5-C — viz záznam
``docs/audit-realizace-2026-09-25/vlny/zaznamy/V5-C.md``.

Nálezy: SECOPS10/11 (nginx pojistky), SECOPS12 (invalidace cache reportu
maže skutečné soubory), SECOPS13 (cache jádra se po smazání účtu nezapíše),
SECOPS14 (zrušený render drží slot, dokud běží jeho vlákno), LOG01 (Q22 B —
bez čísel dávek/sacharidů v logu), LOG02 (odvolání souhlasu během dotazu),
MIG01 (metadata pro Alembic znají všechny tabulky); V3-1 (počet jídel
vynechaných pro pokrytí), V3-2 (ISF pro Overcorrection z ``isf_service``),
V3-4 (zbylé terapeutické rady ⇒ popis dat + „probrat s lékařem"), V3-7 (TAR
epizody: konec dat + mezera senzoru), V3-8 (AUC jídel z jednoho senzoru, bez
zamrzlých bodů), V4-7 (fotka katalogu: chyba úložiště 503, ne 415), V4-19
(denní zátěž v reportu: neznámo ≠ 0, stejná pravidla jako ranní skóre).

JAK SPOUŠTĚT (sandbox, skutečná PostgreSQL)::

    GB_PGDATA=/tmp/pg_v5c bash scripts/dev-sandbox-postgres.sh tests/test_provoz_backend_2026_09_2x.py
"""
from __future__ import annotations

import asyncio
import ast
import io
import json
import re
import subprocess
import sys
import threading
import uuid
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import insert, select

from config import settings
from models.glucose_reading import GlucoseReading
from models.meal_event import MealEvent
from models.meal_response import MealResponse
from models.missed_bolus_event import MissedBolusEvent
from models.user_profile import UserProfile
from routers import export_report as er
import routers.report_html as rh
from services import report_jobs
from tests import _cesty_repa as cr

UTC = timezone.utc
BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent


# ═════════════════════════════════════════════════════════════════════════════
# SECOPS12 — invalidace cache reportu maže SKUTEČNÉ soubory
# ═════════════════════════════════════════════════════════════════════════════

def test_secops12_invalidace_smaze_skutecny_soubor_cache(monkeypatch, tmp_path):
    """⭐ Dnes spadne: klíč ``u7-<sha>`` se ukládá jako ``7/report-cache/<sha>.bin``,
    ale invalidace hledá ``u7-*.bin`` ⇒ nesmaže nikdy nic (odvolaný odkaz /
    smazání dat nechá report v cache až do TTL)."""
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path), raising=False)
    muj = rh._report_cache_path(rh._report_cache_key(7, 14, "cs", "rev", "2026-09-26"))
    cizi = rh._report_cache_path(rh._report_cache_key(8, 14, "cs", "rev", "2026-09-26"))
    rh._write_cache_sync(muj, "<html>muj</html>")
    rh._write_cache_sync(cizi, "<html>cizi</html>")
    assert muj.exists() and cizi.exists()

    smazano = rh._invalidate_report_cache_sync(7)

    assert smazano >= 1
    assert not muj.exists(), "invalidace nesmazala soubor cache reportu"
    assert cizi.exists(), "invalidace smazala cache CIZÍHO uživatele"


# ═════════════════════════════════════════════════════════════════════════════
# SECOPS13 — po smazání účtu se cache jádra reportu nezapíše (a nevznikne adresář)
# ═════════════════════════════════════════════════════════════════════════════

class _DbUcet:
    """Session pro ``build_report_data_cached``: profil + existence účtu."""

    def __init__(self, ucet_existuje: bool):
        self.ucet_existuje = ucet_existuje

    async def execute(self, *_a, **_kw):
        return SimpleNamespace(scalar_one_or_none=lambda: None)

    async def scalar(self, *_a, **_kw):
        return 1 if self.ucet_existuje else None


def _jadro_harness(monkeypatch):
    zapsano: dict[str, str] = {}

    async def fake_core(user, days, db, **kw):
        return SimpleNamespace(marker="core")

    async def fake_revision(user_id, db):
        return "rev-1"

    async def fake_window(user_id, db):
        return "2026-09-26"

    async def fake_read(cache_key):
        return None

    async def fake_write(cache_key, artifact):
        zapsano[cache_key] = artifact

    monkeypatch.setattr(er, "build_report_data", fake_core)
    monkeypatch.setattr(rh, "_report_data_revision", fake_revision)
    monkeypatch.setattr(rh, "_report_window_key", fake_window)
    monkeypatch.setattr(rh, "_read_cached_artifact", fake_read)
    monkeypatch.setattr(rh, "_write_cached_artifact", fake_write)
    monkeypatch.setattr(er, "_core_cache_dump", lambda data: "{}")
    er._CORE_CACHE_LOCKS.clear()
    return zapsano


async def test_secops13_smazany_ucet_cache_jadra_nezapise(monkeypatch):
    """⭐ Dnes spadne: jádro reportu se po výpočtu uloží do cache bez kontroly,
    že účet mezitím nebyl smazán ⇒ zápis znovu založí ``<uid>/report-cache``."""
    zapsano = _jadro_harness(monkeypatch)
    user = SimpleNamespace(id=31, email="x@example.com")

    data = await er.build_report_data_cached(user, 14, _DbUcet(False), locale="cs")

    assert data.marker == "core", "report se musí vrátit i tak"
    assert zapsano == {}, "cache jádra se zapsala pro smazaný účet"


async def test_secops13_existujici_ucet_cache_zapise(monkeypatch):
    zapsano = _jadro_harness(monkeypatch)
    user = SimpleNamespace(id=31, email="x@example.com")
    await er.build_report_data_cached(user, 14, _DbUcet(True), locale="cs")
    assert len(zapsano) == 1


# ═════════════════════════════════════════════════════════════════════════════
# SECOPS14 — zrušený render drží slot, dokud jeho CPU vlákno doběhne
# ═════════════════════════════════════════════════════════════════════════════

async def test_secops14_zruseny_render_drzi_slot_do_dobehnuti_vlakna(monkeypatch):
    """⭐ Dnes spadne: klient odpojí ⇒ coroutine zrušena ⇒ ``finally`` uvolní
    semafor, ALE vlákno z ``asyncio.to_thread`` počítá dál ⇒ druhý render
    začne souběžně (dva těžké výpočty najednou na jediném workeru)."""
    report_jobs.reset_state_for_tests()
    monkeypatch.setattr(report_jobs, "CPU_OFFLOAD_ENABLED", True)
    vlakno_bezi = threading.Event()
    pust = threading.Event()

    def tezka_prace():
        vlakno_bezi.set()
        pust.wait(10)
        return 1

    async def prvni():
        async with report_jobs.render_slot(1, 14, "cs"):
            await report_jobs.run_cpu(tezka_prace)

    druhy_vstoupil = asyncio.Event()

    async def druhy():
        async with report_jobs.render_slot(2, 14, "cs"):
            druhy_vstoupil.set()

    t2 = None
    try:
        t1 = asyncio.create_task(prvni())
        assert await asyncio.to_thread(vlakno_bezi.wait, 5)
        t1.cancel()
        with suppress(asyncio.CancelledError):
            await t1
        t2 = asyncio.create_task(druhy())
        await asyncio.sleep(0.3)
        assert not druhy_vstoupil.is_set(), (
            "druhý render začal, zatímco vlákno zrušeného pořád počítá")
        pust.set()
        await asyncio.wait_for(t2, 5)
        assert druhy_vstoupil.is_set(), "po doběhnutí vlákna se slot neuvolnil"
    finally:
        pust.set()
        if t2 is not None and not t2.done():
            t2.cancel()
            with suppress(BaseException):
                await t2
        report_jobs.reset_state_for_tests()


async def test_secops14_bezny_render_beze_zmeny(monkeypatch):
    report_jobs.reset_state_for_tests()
    monkeypatch.setattr(report_jobs, "CPU_OFFLOAD_ENABLED", True)
    async with report_jobs.render_slot(1, 14, "cs"):
        assert await report_jobs.run_cpu(lambda a, b: a + b, 2, 3) == 5
    async with report_jobs.render_slot(2, 14, "cs"):
        pass
    assert report_jobs.active_jobs() == []
    report_jobs.reset_state_for_tests()


# ═════════════════════════════════════════════════════════════════════════════
# LOG01 — Q22 B: v logu jen FAKT, ne čísla dávek a sacharidů
# ═════════════════════════════════════════════════════════════════════════════

class _ZachytLog:
    def __init__(self):
        self.udalosti: list[tuple[str, str, dict]] = []

    def _zapis(self, uroven):
        def _f(event, *args, **kw):
            self.udalosti.append((uroven, event, kw))
        return _f

    def __getattr__(self, name):
        if name in {"info", "warning", "error", "debug", "exception", "critical"}:
            return self._zapis(name)
        raise AttributeError(name)

    def najdi(self, event):
        return [kw for _u, e, kw in self.udalosti if e == event]


async def test_log01_dose_limited_bez_cisel_davky(db, test_user, monkeypatch):
    """⭐ Dnes spadne: ``suggest.dose_limited`` loguje ``original/final/portions``.
    Situace z C05: TDD 40 ⇒ strop G2 16 U, IOB 16 U, jídlo 200 g ⇒ pojistka
    zasáhne. Po opravě v logu zůstane jen „pojistka zasáhla" + která + jídlo."""
    from services import bolus_calculator_service as bcs

    async def _iob(db, user_id):
        return 16.0

    async def _tdd(db, user_id):
        return 40.0

    zachyt = _ZachytLog()
    monkeypatch.setattr(bcs, "logger", zachyt)
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob)
    monkeypatch.setattr(bcs, "_get_avg_tdd", _tdd)
    db.add(UserProfile(user_id=test_user.id, target_low=4.0, target_high=8.0,
                       target_postmeal=6.0, isf_manual=2.0, icr=10.0))
    await db.flush()

    r = await bcs.suggest_dose(
        db=db, user_id=test_user.id, meal_id=0, portions=1.0,
        current_cgm=6.0, current_iob=16.0, current_trend="stable",
        current_trend_rate=0.0, carbs_grams=200, cgm_fresh=True, locale="cs",
    )

    assert r["dose_limited"]["limited"] is True
    zaznamy = zachyt.najdi("suggest.dose_limited")
    assert zaznamy, "událost pojistky se musí logovat dál (fakt)"
    kw = zaznamy[-1]
    for zakazany in ("original", "final", "portions", "portion_multiplier"):
        assert zakazany not in kw, f"log nese číslo dávky/porce: {zakazany}={kw.get(zakazany)}"
    assert kw.get("user_id") == test_user.id
    assert "events" in kw and "G2_kombiob_limit" in kw["events"]


async def test_log01_rescue_log_bez_mnozstvi_a_sacharidu(db, test_user, monkeypatch):
    """⭐ Dnes spadne: ``rescue.log`` loguje ``amount`` a ``carbs_grams``."""
    from routers import rescue

    zachyt = _ZachytLog()
    monkeypatch.setattr(rescue, "logger", zachyt)
    body = rescue.RescueLogRequest(amount=3.0, carbs_grams=15.0)

    await rescue.log_rescue(body=body, db=db, current_user=test_user)

    zaznamy = zachyt.najdi("rescue.log")
    assert zaznamy, "záznam léčby se musí logovat dál (fakt)"
    kw = zaznamy[-1]
    for zakazany in ("amount", "carbs_grams", "carb_type"):
        assert zakazany not in kw, f"log nese číslo léčby: {zakazany}={kw.get(zakazany)}"
    assert kw.get("user_id") == test_user.id
    assert kw.get("rescue_id")


def test_log01_traceback_zustava():
    """Q22 B: tracebacky zůstávají — logovací konfigurace je nezahazuje
    (⛔ allowlist balíku 19). Hlídá, že nikdo nepřidal procesor, který by
    ``exc_info`` mazal."""
    src = (BACKEND / "utils" / "logging.py").read_text(encoding="utf-8")
    assert "format_exc_info" in src or "ExceptionRenderer" in src or "dict_tracebacks" in src
    assert "allowlist" not in src.lower()


# ═════════════════════════════════════════════════════════════════════════════
# LOG02 — odvolání souhlasu během dotazu ⇒ user_id NULL
# ═════════════════════════════════════════════════════════════════════════════

async def test_log02_odvolani_behem_dotazu_neulozi_granted(monkeypatch):
    """⭐ Dnes spadne: SELECT souhlasu vrátí „granted", mezitím se odvolá ⇒
    výsledek se uloží do cache a řádky chyb dostanou jmenovku až 5 min."""
    import database
    from utils import logging_telemetry as lt

    uid = 424242
    lt.invalidate_consent_cache()

    class _Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def execute(self, _stmt):
            lt.on_consent_revoked(uid)  # odvolání PŘESNĚ během awaitu
            return SimpleNamespace(all=lambda: [(uid, "granted", 1)])

    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: _Session())
    try:
        vysledek = await lt._resolve_consented_users({uid})
        assert uid not in vysledek, "po odvolání dostal řádek jmenovku"
        granted, _unknown = lt._cached_consent({uid})
        assert uid not in granted, "v cache zůstal souhlas, který byl odvolán"
    finally:
        lt.invalidate_consent_cache()


async def test_log02_bez_odvolani_beze_zmeny(monkeypatch):
    import database
    from utils import logging_telemetry as lt

    uid = 424243
    lt.invalidate_consent_cache()

    class _Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def execute(self, _stmt):
            return SimpleNamespace(all=lambda: [(uid, "granted", 1)])

    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: _Session())
    try:
        assert uid in await lt._resolve_consented_users({uid})
        assert uid in lt._cached_consent({uid})[0]
    finally:
        lt.invalidate_consent_cache()


# ═════════════════════════════════════════════════════════════════════════════
# MIG01 — ``import models`` zaregistruje VŠECHNY tabulky (autogenerate)
# ═════════════════════════════════════════════════════════════════════════════

def _tabulky_v_models() -> set[str]:
    jmena: set[str] = set()
    for soubor in (BACKEND / "models").glob("*.py"):
        strom = ast.parse(soubor.read_text(encoding="utf-8"))
        for uzel in ast.walk(strom):
            if isinstance(uzel, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == "__tablename__" for t in uzel.targets):
                if isinstance(uzel.value, ast.Constant):
                    jmena.add(uzel.value.value)
    return jmena


def test_mig01_models_registruje_vsechny_tabulky():
    """⭐ Dnes spadne: ``models/__init__`` neimportuje 8 modelů ⇒ Alembic
    autogenerate by je navrhl SMAZAT a FK ``insulin_doses.bolus_suggestion_id``
    nejde vyřešit. Čistý interpret (conftest už má naimportované všechno)."""
    kod = (
        "import json, models\n"
        "from models.base import Base\n"
        "pořadí = [t.name for t in Base.metadata.sorted_tables]\n"
        "print(json.dumps(sorted(Base.metadata.tables)))\n"
    )
    vysledek = subprocess.run(
        [sys.executable, "-c", kod], cwd=str(BACKEND), capture_output=True,
        text=True, timeout=120,
    )
    assert vysledek.returncode == 0, vysledek.stderr[-2000:]
    registrovane = set(json.loads(vysledek.stdout.strip().splitlines()[-1]))
    chybi = _tabulky_v_models() - registrovane
    assert not chybi, f"models/__init__ neregistruje: {sorted(chybi)}"


# ═════════════════════════════════════════════════════════════════════════════
# SECOPS10 / SECOPS11 — nginx pojistky (⛔ nginx v sandboxu není ⇒ emulace mapy)
# ═════════════════════════════════════════════════════════════════════════════

#: G-2 (19. 11. 2026): každá nginx konfigurace v repu — soukromé: produkce ``nginx/nginx.conf``
#: i vzor ``deploy/nginx.example.conf``; veřejný export: vzor (``tests/_cesty_repa.py``).
_NGINXY = pytest.mark.parametrize("conf_cesta", cr.nginx_konfigurace(),
                                  ids=lambda p: p.relative_to(cr.KOREN).as_posix())


def test_g2_nginx_konfigurace_v_repu_2026_11_19():
    """Měřidlo pro testy SECOPS10/11: vzor všude, v soukromém repu i produkce (⛔ tiché vynechání)."""
    assert cr.NGINX_VZOR in cr.nginx_konfigurace()
    if cr.SOUKROME_REPO:
        assert cr.NGINX_PRODUKCE in cr.nginx_konfigurace()


def _nginx_mapa(conf: str, promenna: str) -> tuple[str, list[tuple[str, str]], str]:
    """Vrať (zdrojový výraz, [(regex, hodnota)], default) mapy ``$promenna``."""
    m = re.search(r'map\s+("?)([^\s"]+)\1\s+\$' + re.escape(promenna) + r"\s*\{(.*?)\n\s*\}",
                  conf, re.S)
    assert m, f"v nginx.conf chybí map ... ${promenna}"
    zdroj, telo = m.group(2), m.group(3)
    pravidla, default = [], None
    for radek in telo.splitlines():
        radek = radek.split("#", 1)[0].strip().rstrip(";").strip()
        if not radek:
            continue
        klic, hodnota = radek.rsplit(None, 1)
        klic = klic.strip().strip('"')
        if klic == "default":
            default = hodnota
        else:
            pravidla.append((klic, hodnota))
    return zdroj, pravidla, default


def _vyhodnot(pravidla, default, vstup: str) -> str:
    for klic, hodnota in pravidla:
        if klic.startswith("~*"):
            if re.search(klic[2:], vstup, re.I):
                return hodnota
        elif klic.startswith("~"):
            if re.search(klic[1:], vstup):
                return hodnota
        elif klic == vstup:
            return hodnota
    return default


def _blokovano(conf: str, *, content_type: str, metoda: str, uri: str) -> bool:
    _z, p_ct, d_ct = _nginx_mapa(conf, "gb_ct_urlencoded")
    ct = _vyhodnot(p_ct, d_ct, content_type)
    _z, p_blk, d_blk = _nginx_mapa(conf, "gb_api_form_blocked")
    return _vyhodnot(p_blk, d_blk, f"{ct}:{metoda}:{uri}") == "1"


@_NGINXY
def test_secops10_nginx_odmita_urlencoded_telo_na_api(conf_cesta):
    """⭐ Dnes spadne: ``location /api/`` nemá filtr Content-Type ⇒ tělo
    ``application/x-www-form-urlencoded`` dojde k Starlette s CVE-2026-54283
    (limity ``request.form()`` se u urlencoded ignorují)."""
    conf = conf_cesta.read_text(encoding="utf-8")
    assert _blokovano(conf, content_type="application/x-www-form-urlencoded",
                      metoda="POST", uri="/api/v1/labs/documents")
    assert _blokovano(conf, content_type="Application/X-WWW-Form-Urlencoded; charset=utf-8",
                      metoda="PUT", uri="/api/v1/meals/5/photo")
    api = re.search(r"location /api/ \{(.*?)\n        \}", conf, re.S).group(1)
    assert re.search(r"if \(\$gb_api_form_blocked\)\s*\{\s*return 415;", api)


@_NGINXY
def test_secops10_nginx_nezablokuje_mobil_widget_ani_dohled(conf_cesta):
    """Mobil posílá JSON a multipart; widget Garmin GET (Connect IQ může
    přidat výchozí urlencoded hlavičku i bez těla) a odpárování POST bez těla;
    dohled (login urlencoded) má vlastní server na 9443."""
    conf = conf_cesta.read_text(encoding="utf-8")
    assert not _blokovano(conf, content_type="application/json", metoda="POST",
                          uri="/api/v1/auth/login")
    assert not _blokovano(conf, content_type="multipart/form-data; boundary=x",
                          metoda="POST", uri="/api/v1/meals/5/photo")
    assert not _blokovano(conf, content_type="application/x-www-form-urlencoded",
                          metoda="GET", uri="/api/v1/garmin-ciq/current")
    assert not _blokovano(conf, content_type="application/x-www-form-urlencoded",
                          metoda="POST", uri="/api/v1/garmin-ciq/unpair")
    assert not _blokovano(conf, content_type="", metoda="POST", uri="/api/v1/rescue/log")
    # Produkce má server dohledu (9443) povinně; vzor deploy/ ho nemá (dohled jde jinou cestou).
    if conf_cesta == cr.NGINX_PRODUKCE:
        assert "listen 9443" in conf
    if "listen 9443" in conf:
        dohled = conf.split("listen 9443", 1)[1]
        assert "gb_api_form_blocked" not in dohled


@_NGINXY
def test_secops11_nginx_nepredava_range_na_api(conf_cesta):
    """⭐ Dnes spadne: hlavička ``Range`` jde k ``FileResponse`` exportu dat
    (Starlette 0.47.2, CVE-2025-62727 — vícenásobné rozsahy)."""
    api = re.search(r"location /api/ \{(.*?)\n        \}", conf_cesta.read_text(encoding="utf-8"),
                    re.S).group(1)
    assert re.search(r'proxy_set_header\s+Range\s+""\s*;', api)
    assert re.search(r'proxy_set_header\s+If-Range\s+""\s*;', api)
    assert re.search(r"max_ranges\s+0\s*;", api)


# ═════════════════════════════════════════════════════════════════════════════
# Report — render (vzor test_report_texty_2026_09_2x)
# ═════════════════════════════════════════════════════════════════════════════

def _render(*, advanced: dict | None = None, tir: float = 80.0, tbr1: float = 1.0,
            period_days: int = 14) -> str:
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0}, "tir_std_pct": tir}
    adv.update(advanced or {})
    data = er.ReportDataResponse(
        period_days=period_days, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=tir, tbr1_percent=tbr1, tar1_percent=100 - tir - tbr1,
            below_target_percent=tbr1, total_readings=4000,
            avg_glucose=6.5, sensor_active_percent=95.0,
        ),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale="cs")


def test_cache_reportu_v9():
    """⭐ Dnes spadne: V5-C mění data i texty reportu ⇒ stará cache (v8) by do
    půlnoci servírovala staré rady a čísla.

    ⭐ P4 (27. 9. 2026, BACKLOG „Report pro lékaře v10", zadání: „jednou zvednout
    v9 → v10"): další změna textů/dat reportu ⇒ v10 (V5-C v9 už nestačí).

    ⭐ N3 (28. 9. 2026): CL-NEW-03 / CL-NEW-04 / K2 mění texty i data ⇒ v11.

    ⭐ B31 (2. 10. 2026): trend mezi reporty, krevní tlak, zastaralé texty ⇒ v12.

    ⭐ B18 (2. 10. 2026): řádky TBR / TAR dvěma měřítky, nadpis hypo rizika
    podle konsenzu, pruhy Noc / Den, nová pole `tar_std_*` ⇒ v13.

    ⭐ B21 (2. 10. 2026): vážení časem, pokrytí časem, AGP, nejistota procent,
    bez MAGE ⇒ v14.

    ⭐ B19 (2. 10. 2026): GMI / CV / TITR bez hodnocení, indexy bez kategorií,
    65+ vysvětleně, oddíl „Zdroje" ⇒ v15."""
    assert rh._REPORT_CACHE_SCHEMA_VERSION == "gb024-v27"  # diakritika 20. 11. 2026: v25 → v26; V3-2 / V3-5 24. 11.: v27


# ── V3-4: zbylé terapeutické rady ⇒ popis dat + „probrat s lékařem" ─────────

def _bez_diakritiky(text: str) -> str:
    """⭐ FIND-3425 (24. 11. 2026): záporné kontroly V3-4 hlídají staré znění
    v OBOU tvarech (ASCII i s diakritikou). Po převodu 1.56.3 měly smíšené
    tvary („Zvazit snížení…") ⇒ nehlídaly starý ani nový text."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", text)
                   if not unicodedata.combining(c))


def _tar_ep(cause: str, i: int) -> dict:
    ts = datetime(2026, 9, 1, 12, 0, tzinfo=UTC) + timedelta(days=i)
    return {"start": ts.isoformat(), "start_local": "14:00",
            "start_date_local": f"0{i + 1}.09.", "duration_min": 60, "peak": 14.0,
            "level": "TAR1", "nocturnal": False, "root_cause": cause}


def test_v3_4_vecer_blok_bez_rady_o_bolusu():
    html = _render(advanced={"hypo_risk_blocks": [
        {"label": "Večer", "hours": "18-22", "tbr_pct": 8.0, "n": 600,
         "risk": "high", "hypo_count": 3}]})
    assert _bez_diakritiky("Zvážit snížení večerního bolusu") not in _bez_diakritiky(html)
    # 🟡 B20.7 (3. 10. 2026; změna existujícího testu k potvrzení): text bloku
    # s čísly a cílem z jedné tabulky prahů (dřív „Vecerni hypoglykemie (TBR 8.0%)").
    assert "<b>Večer: pod 3,9: 8,0 % (cíl &lt; 4 %)</b>" in html
    assert "probrat s lékařem" in html.lower()


def test_v3_4_nocni_hypo_po_vecernim_bolusu_bez_rady():
    html = _render(advanced={"night_stats": {
        "reading_count": 800, "min_cgm": 3.2, "post_late_bolus_hypo": 2}})
    assert _bez_diakritiky("Zvážit snížení večerního bolusu") not in _bez_diakritiky(html)
    assert _bez_diakritiky("jídlo před spaním") not in _bez_diakritiky(html)
    assert "Noční hypo po večerním bolusu" in html


def test_v3_4_rychly_pokles_bez_rady():
    html = _render(advanced={"hypo_fall_stats": {"rapid_fall_count": 4}})
    assert _bez_diakritiky("předčasný snack") not in _bez_diakritiky(html)
    assert _bez_diakritiky("nastavení CGM alarmu") not in _bez_diakritiky(html)
    assert "Rychlý pokles glykem." in html


def test_v3_4_stravovaci_okno_bez_rady():
    html = _render(advanced={"eating_window": {
        "days_with_data": 10, "avg_first_meal_hour": 8.0, "avg_last_meal_hour": 20.5,
        "avg_window_hours": 12.5, "late_eating_days": 4, "early_eating_days": 6,
        # 🟡 D8-6 (6. 10. 2026, S5-50): box pozdního jídla čte nové pole
        # `late_meal_night_hyper_pct_d86` (průměr noci > 10,0, L4-01) místo
        # starého (> 9,0); pojistka „bez rady" beze změny.
        "late_meal_night_hyper_pct": 75.0, "late_meal_night_hyper_pct_d86": 75.0}})
    assert _bez_diakritiky("posun večeře") not in _bez_diakritiky(html)
    assert _bez_diakritiky("snížení večerního bolusu") not in _bez_diakritiky(html)
    assert "4&times; pozdní jídlo" in html
    assert "CGM &gt;9,0" not in html  # 🟡 D8-6: starý práh 9,0 už v textu není


@pytest.mark.parametrize("pricina,zakazane", [
    ("Pozdní bolus", "Zkusit pre-bolus"),
    ("Dawn fenomén", "úpravy bazálního inzulinu"),
    ("Stres (kortizol)", "zvážit korekci"),
])
def test_v3_4_tar_pravidla_bez_rady(pricina, zakazane):
    html = _render(advanced={"tar_episodes": [_tar_ep(pricina, i) for i in range(4)]})
    assert _bez_diakritiky(zakazane) not in _bez_diakritiky(html)
    assert "Detekováno 4 hyperglykemických epizod" in html


def test_v3_4_bolus_timing_bez_rady_pre_bolusu():
    html = _render(advanced={"bolus_timing": {"avg_min": 12.0, "count": 30,
                                              "optimal_pct": 20.0, "buckets": {}}})
    assert _bez_diakritiky("zkuste podávat 10-15 min před jídlem") not in _bez_diakritiky(html)
    assert _bez_diakritiky("Cíl: bolus 15 min PŘED jídlem") not in _bez_diakritiky(html)


def test_v3_4_lecba_hypo_bez_gramovych_doporuceni_a_kauzality():
    html = _render(advanced={
        "hypo_count": 5,
        "rescue_stats": {"total_rescue_events": 5, "paired_with_hypo": 3,
                         "avg_recovery_with_rescue_min": 20.0,
                         "avg_recovery_without_rescue_min": 50.0}})
    assert _bez_diakritiky("Doporučení léčby hypo") not in _bez_diakritiky(html)
    assert _bez_diakritiky("10&#8211;15g rychlých sacharidů") not in _bez_diakritiky(html)
    assert _bez_diakritiky("Léčba zkracuje recovery") not in _bez_diakritiky(html)
    # popis dat zůstává (čísla doby zotavení)
    assert "20" in html and "50" in html


# ── V3-7: TAR epizody — konec dat + mezera senzoru ──────────────────────────

def _body(start: datetime, hodnoty: list[float], krok_min: int = 5):
    return [SimpleNamespace(timestamp=start + timedelta(minutes=i * krok_min), value=v)
            for i, v in enumerate(hodnoty)]


def test_v3_7_tar_epizoda_do_konce_dat_se_nezahodi():
    """⭐ Dnes spadne: 60 min nad 10 mmol/L až do konce dat ⇒ epizoda se po
    smyčce zahodí (hyperglykémie přes půlnoc v reportu chybí)."""
    t0 = datetime(2026, 9, 20, 20, 0, tzinfo=UTC)
    rows = _body(t0, [7.0] * 3 + [12.0] * 13)
    ep = er._detect_tar_episodes(rows, tir_high=10.0)
    assert len(ep) == 1
    assert ep[0]["ongoing_at_data_end"] is True
    # 🟡 B20.5 (3. 10. 2026; změna existujícího testu k potvrzení): 60 → 70 —
    # epizody jdou přes `cgm_epizody` (B20.1), trvání z ČASU (váhy B21.1:
    # 12 čtení × 5 min + poslední čtení řady 2,5 + 7,5 min), ne první → poslední.
    assert ep[0]["duration_min"] == 70


def test_v3_7_tar_mezera_senzoru_rozdeli_epizodu():
    """⭐ Dnes spadne: 40 min nad prahem, 2 h bez dat, 40 min nad prahem ⇒
    dnes JEDNA 3h20 epizoda „přes díru"."""
    t0 = datetime(2026, 9, 20, 10, 0, tzinfo=UTC)
    a = _body(t0, [12.0] * 9)                                   # 10:00–10:40
    b = _body(t0 + timedelta(hours=2, minutes=40), [12.0] * 9)  # 12:40–13:20
    konec = _body(t0 + timedelta(hours=3, minutes=25), [7.0] * 2)
    ep = er._detect_tar_episodes(a + b + konec, tir_high=10.0)
    # 🟡 B20.5 (3. 10. 2026; změna existujícího testu k potvrzení): [40, 40] →
    # [50, 45] — trvání z ČASU (váhy B21.1, `cgm_epizody`); podstata testu
    # (výpadek senzoru epizodu rozdělí, dvě epizody) beze změny.
    assert [e["duration_min"] for e in ep] == [50, 45]
    assert all(e["ongoing_at_data_end"] is False for e in ep)


def test_v3_7_uzavrena_epizoda_beze_zmeny():
    t0 = datetime(2026, 9, 20, 10, 0, tzinfo=UTC)
    ep = er._detect_tar_episodes(_body(t0, [7.0] + [12.0] * 8 + [7.0]), tir_high=10.0)
    # 🟡 B20.5 (3. 10. 2026; změna existujícího testu k potvrzení): 35 → 40 —
    # trvání z ČASU (8 čtení × 5 min, váhy B21.1), ne první → poslední čtení.
    assert len(ep) == 1 and ep[0]["duration_min"] == 40
    assert ep[0]["ongoing_at_data_end"] is False


def test_v3_7_render_tar_do_konce_dat_je_dolni_mez():
    ev = dict(_tar_ep("Nezjistena", 0), duration_min=45, ongoing_at_data_end=True)
    html = _render(advanced={"tar_episodes": [ev]})
    assert "&#8805;&#160;45&#160;min (konec mimo data)" in html


# ── V3-1: počet jídel vynechaných ze srovnání kvůli pokrytí ─────────────────

async def _jidlo(db, uid: int, ts: datetime, pokryti: float | None, *, auc=300.0,
                 clean=True, nazev="Rohlik") -> int:
    ev = MealEvent(user_id=uid, meal_name_snapshot=nazev, idempotency_key=str(uuid.uuid4()),
                   timestamp=ts, portion_value=1.0, portion_unit="porce")
    db.add(ev)
    await db.flush()
    db.add(MealResponse(user_id=uid, meal_event_id=ev.id, auc_value=auc, peak_value=9.0,
                        cgm_coverage_pct=pokryti, is_clean=clean))
    await db.flush()
    return ev.id


async def test_v3_1_pocet_vynechanych_pro_pokryti(db, test_user):
    """⭐ Dnes spadne: export počet vynechaných jídel nevrací (DK11: nic nesmí
    zmizet potichu)."""
    do = datetime.now(UTC).replace(microsecond=0)
    od = do - timedelta(days=14)
    await _jidlo(db, test_user.id, do - timedelta(days=1), 90.0)
    await _jidlo(db, test_user.id, do - timedelta(days=2), 50.0)
    await _jidlo(db, test_user.id, do - timedelta(days=3), None)
    await _jidlo(db, test_user.id, do - timedelta(days=4), 40.0, clean=False)  # nečisté: nepočítá se
    await _jidlo(db, test_user.id, do - timedelta(days=30), 30.0)             # mimo okno

    assert await er._pocet_jidel_pod_pokrytim(db, test_user.id, od, do) == 2


def test_v3_1_render_rika_kolik_jidel_vynechano():
    html = _render(advanced={
        "meal_auc_ranking": [{"meal_name": "Rohlik", "auc_value": 250.0, "peak_value": 9.0,
                              "peak_time_min": 60, "bolus_timing_min": -10,
                              "timestamp": "01.09.2026", "bolus_u": 4.0, "bolus_count": 1,
                              "effective_icr": 4.0, "icr_quality": "moderate",
                              "insulin_per_portion": 4.0, "shared_bolus": False,
                              "doses_text": "—", "linked_dose_count": 0}],
        "meal_auc_ranking_excluded_low_coverage": 3,
    })
    assert "3 jídla vynechaná" in html
    assert "senzor pokryl méně než 70" in html


def test_v3_1_render_vse_vynechano_neni_ticho():
    html = _render(advanced={"meal_auc_ranking": [],
                             "meal_auc_ranking_excluded_low_coverage": 5})
    assert "5 jídel vynecháno" in html


# ── V3-2: ISF pro Overcorrection / odhad léčby z isf_service ────────────────

def _odhad(den=None, den_n=0, bloky=None):
    from services import isf_service as isv

    def _u(isf, n, min_n):
        return isv.IsfUroven(isf=isf, pocet_korekci=n, min_korekci=min_n,
                             pouzitelny=isf is not None and n >= min_n)
    bl = {b: _u(None, 0, isv.MIN_KOREKCI_BLOK) for b in isv.BLOKY}
    for b, (isf, n) in (bloky or {}).items():
        bl[b] = _u(isf, n, isv.MIN_KOREKCI_BLOK)
    return isv.IsfOdhad(bloky=bl, den=_u(den, den_n, isv.MIN_KOREKCI_DEN),
                        k_okamziku=datetime.now(UTC), okno_dni=90)


def test_v3_2_isf_pro_udalost_den_jinak_blok():
    """⭐ Dnes spadne (funkce neexistuje; report bral průměr snímků ``isf_estimates``)."""
    from zoneinfo import ZoneInfo

    tz = ZoneInfo("Europe/Prague")
    rano = datetime(2026, 9, 10, 6, 0, tzinfo=UTC)   # 8:00 SELČ ⇒ blok „rano"
    assert er._isf_report_pro_udalost(_odhad(den=2.4, den_n=12), rano, tz) == 2.4
    assert er._isf_report_pro_udalost(
        _odhad(den=2.4, den_n=4, bloky={"rano": (1.8, 6)}), rano, tz) == 1.8
    assert er._isf_report_pro_udalost(
        _odhad(den=2.4, den_n=4, bloky={"vecer": (1.8, 6)}), rano, tz) is None
    assert er._isf_report_pro_udalost(None, rano, tz) is None


async def test_v3_2_overcorrection_z_odhadu_isf(db, test_user):
    """⭐ Dnes spadne: pravidlo bere jedno ``avg_isf`` (průměr snímků / 0,85).
    Situace: IOB 2 h před hypem 2,0 U, glykémie 6,0 ⇒ rezerva 2,1 mmol/L.
    ISF 0,85 ⇒ 1,7 < 2,1 (nezařadí); vypočtený ISF 2,5 ⇒ 5,0 > 2,1 ⇒ Overcorrection."""
    hypo = datetime(2026, 9, 10, 23, 0, tzinfo=UTC)
    await db.execute(insert(GlucoseReading), [dict(
        user_id=test_user.id, value=6.0, timestamp=hypo - timedelta(hours=2),
        source="dexcom_share", is_calibration=False, is_deleted=False,
        idempotency_key="v5c-oc-1")])
    await db.flush()
    ev = {"start": hypo.isoformat(), "nocturnal": False, "hour": 1,
          "iob_2h_before": 2.0, "nadir": 3.4}

    # 🟡 B24.4 (3. 10. 2026; změna existujícího testu k potvrzení): parametr
    # záložního ISF (0,85) zmizel ze signatury — bez odhadu se pravidlo
    # nepoužije vůbec (dřív platila záloha 0,85). Výsledky obou případů stejné.
    await er._add_hypo_root_cause([ev], db, test_user.id, 3.0,
                                  isf_pro_udalost=lambda e: 2.5)
    assert ev["root_cause"] == "Overcorrection"

    ev2 = {"start": hypo.isoformat(), "nocturnal": False, "hour": 1,
           "iob_2h_before": 2.0, "nadir": 3.4}
    await er._add_hypo_root_cause([ev2], db, test_user.id, 3.0,
                                  isf_pro_udalost=lambda e: None)
    assert ev2["root_cause"] != "Overcorrection", "bez odhadu se pravidlo nepoužije"


# ── V3-8: AUC jídel z JEDNOHO senzoru, bez zamrzlých bodů ───────────────────

async def _cgm_rada(db, uid, start, minut, hodnota_fn, source, klic, krok=5, flag=None):
    rows = []
    for i in range(0, minut, krok):
        ts = start + timedelta(minutes=i)
        rows.append(dict(user_id=uid, value=hodnota_fn(i), timestamp=ts, source=source,
                         is_calibration=False, is_deleted=False,
                         quality_flag=flag(i) if callable(flag) else flag,
                         idempotency_key=f"v5c-{klic}-{i}"))
    await db.execute(insert(GlucoseReading), rows)
    await db.flush()


async def _jidlo_vcera(db, uid) -> tuple[int, datetime]:
    den = (datetime.now(UTC) - timedelta(days=1)).replace(hour=0, minute=0, second=0,
                                                          microsecond=0)
    mt = den + timedelta(hours=12)
    ev = MealEvent(user_id=uid, meal_name_snapshot="Testovaci obed",
                   idempotency_key=str(uuid.uuid4()), timestamp=mt,
                   portion_value=1.0, portion_unit="porce")
    db.add(ev)
    await db.flush()
    return ev.id, mt


async def test_v3_8_dva_senzory_se_nemichaji(db, test_user):
    """⭐ Dnes spadne: Dexcom stále 6,0, Libre stále 8,6 (posun mezi senzory,
    žádný skutečný vzestup). Dnes baseline = min z obou (6,0), vrchol = max
    z obou (8,6) ⇒ „vzestup 2,6" ⇒ falešný „vynechaný bolus" a AUC z cik-caku."""
    from services import meal_auc_service as mas

    mid, mt = await _jidlo_vcera(db, test_user.id)
    await _cgm_rada(db, test_user.id, mt - timedelta(minutes=60), 300,
                    lambda i: 6.0, "dexcom_share", "d")
    await _cgm_rada(db, test_user.id, mt - timedelta(minutes=58), 300,
                    lambda i: 8.6, "libre3", "l")

    await mas.run_daily_meal_calculations(db, test_user.id, mt)

    mr = (await db.execute(select(MealResponse).where(
        MealResponse.meal_event_id == mid))).scalar_one()
    assert mr.auc_value == 0.0, f"AUC smíchaná ze dvou senzorů: {mr.auc_value}"
    mb = (await db.execute(select(MissedBolusEvent).where(
        MissedBolusEvent.meal_event_id == mid))).scalar_one_or_none()
    assert mb is None, "falešný vynechaný bolus z rozdílu dvou senzorů"


async def test_v3_8_simulace_skutecny_vzestup_na_prioritnim_se_neztisi(db, test_user):
    """DK5 simulace: prioritní Dexcom 6,0 → 9,5 (skutečný vzestup), Libre stále
    8,6. Upozornění na vynechaný bolus MUSÍ zůstat (dnes i po opravě)."""
    from services import meal_auc_service as mas

    db.add(UserProfile(user_id=test_user.id,
                       data_source_preferences={"cgm": {"mode": "prefer",
                                                        "preferred": "dexcom_share"}}))
    await db.flush()
    mid, mt = await _jidlo_vcera(db, test_user.id)
    await _cgm_rada(db, test_user.id, mt - timedelta(minutes=60), 300,
                    lambda i: 6.0 if i < 60 else min(9.5, 6.0 + (i - 60) * 0.1),
                    "dexcom_share", "d")
    await _cgm_rada(db, test_user.id, mt - timedelta(minutes=58), 300,
                    lambda i: 8.6, "libre3", "l")

    await mas.run_daily_meal_calculations(db, test_user.id, mt)

    mb = (await db.execute(select(MissedBolusEvent).where(
        MissedBolusEvent.meal_event_id == mid))).scalar_one_or_none()
    assert mb is not None, "skutečný vzestup na prioritním senzoru se ztratil"
    assert mb.cgm_rise_mmol == pytest.approx(3.5, abs=0.05)


async def test_v3_8_zamrzle_body_se_nepocitaji(db, test_user):
    """⭐ Dnes spadne: jediný senzor 6,0; po jídle zamrzlé body 9,0
    (``quality_flag='frozen'``) ⇒ dnes falešný vynechaný bolus."""
    from services import meal_auc_service as mas

    mid, mt = await _jidlo_vcera(db, test_user.id)
    await _cgm_rada(db, test_user.id, mt - timedelta(minutes=60), 300,
                    lambda i: 9.0 if 90 <= i < 150 else 6.0, "dexcom_share", "d",
                    flag=lambda i: "frozen" if 90 <= i < 150 else None)

    await mas.run_daily_meal_calculations(db, test_user.id, mt)

    mb = (await db.execute(select(MissedBolusEvent).where(
        MissedBolusEvent.meal_event_id == mid))).scalar_one_or_none()
    assert mb is None, "zamrzlé body vyrobily vynechaný bolus"


# ── V4-19: denní zátěž v reportu — neznámo ≠ 0, stejná pravidla jako ranní skóre ─

def test_v4_19_denni_zatez_chybejici_slozky_jako_ranni_skore():
    """⭐ Dnes spadne: report bral chybějící spánek jako 13 bodů a připravenost
    jako 3 (ranní skóre INT10: round(50 × 0,25) = 12 a round(50 × 0,05) = 2)
    a nevěděl, které složky chyběly."""
    from services import morning_strain_service as mss

    noc = SimpleNamespace(temperature_deviation=None, average_hrv=None,
                          average_heart_rate=None, score=None)
    detail = mss.strain_for_day_detail(noc, 40.0, 6.0, 55.0, readiness_score=None)
    assert detail["score"] == 12 + 2
    assert set(detail["unknown_components"]) == {"temperature", "hrv", "sleep", "rhr",
                                                 "readiness"}
    assert mss.calculate_strain_for_day(noc, 40.0, 6.0, 55.0) == 14


def test_v4_19_uplna_noc_beze_zmeny():
    from services import morning_strain_service as mss

    noc = SimpleNamespace(temperature_deviation=0.5, average_hrv=34.0,
                          average_heart_rate=60.5, score=70)
    # teplota 50×0,3=15; HRV z=−1 ⇒ 50×0,25=12; spánek 30×0,25=8; RHR +10 % ⇒ 50×0,15=8; rd 20×0,05=1
    detail = mss.strain_for_day_detail(noc, 40.0, 6.0, 55.0, readiness_score=80)
    assert detail["unknown_components"] == []
    assert detail["score"] == mss.calculate_strain_for_day(noc, 40.0, 6.0, 55.0, 80)
    assert detail["score"] == 15 + 12 + 8 + 8 + 1


def test_v4_19_render_rika_dny_s_neuplnymi_daty():
    html = _render(advanced={"morning_strain": {
        "available": True, "avg_score": 30, "high_risk_days": 0, "total_days": 5,
        "days_with_unknown_components": 2,
        "daily": [{"date": f"2026-09-0{i}", "score": 30, "unknown_components": []}
                  for i in range(1, 6)]},
        "oura": {"available": True, "days": 5, "daily": []}})
    assert "2 z 5 dní" in html


# ── V4-7: fotka katalogu — chyba úložiště 503, ne 415 ───────────────────────

def _png() -> bytes:
    from PIL import Image

    img = Image.new("RGB", (32, 32), color=(10, 200, 30))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def _fotky_zapnute(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "enable_photo_upload", True, raising=False)
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"), raising=False)


async def test_v4_7_chyba_sifrovani_katalogu_je_503(client, auth_headers, test_meal,
                                                    monkeypatch, _fotky_zapnute):
    """⭐ Dnes spadne: každá výjimka ⇒ 415 ⇒ telefon fotku zahodí jako vadnou."""
    from services import storage_service

    def _bez_klice(_b):
        raise RuntimeError("DATA_ENCRYPTION_KEY missing")

    monkeypatch.setattr(storage_service, "encrypt_bytes", _bez_klice)
    r = await client.post(f"/api/v1/meals/{test_meal.id}/photo", headers=auth_headers,
                          files={"file": ("jidlo.png", _png(), "image/png")})
    assert r.status_code == 503, r.text


async def test_v4_7_poskozeny_obrazek_dal_415(client, auth_headers, test_meal,
                                              _fotky_zapnute):
    r = await client.post(f"/api/v1/meals/{test_meal.id}/photo", headers=auth_headers,
                          files={"file": ("jidlo.png", b"\x89PNG\r\n\x1a\nrozbite",
                                          "image/png")})
    assert r.status_code == 415, r.text


async def test_v4_7_platna_fotka_projde(client, auth_headers, test_meal, _fotky_zapnute):
    r = await client.post(f"/api/v1/meals/{test_meal.id}/photo", headers=auth_headers,
                          files={"file": ("jidlo.png", _png(), "image/png")})
    assert r.status_code == 200, r.text


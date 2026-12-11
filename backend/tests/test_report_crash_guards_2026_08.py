"""Report se NESMI rozsypat na malo datech (2026-08-28).

PROC TENHLE SOUBOR EXISTUJE
---------------------------
Report je dokument, ktery si pacient nese k LEKARCE. Kdyz spadne, pacient
prijde na kontrolu bez podkladu — a to je horsi nez report s malo daty.
Presne to se dalo zaridit uplne trivialne: stacilo mit v obdobi <= 10
senzorovych cteni.

1) `hypo_ev` (UnboundLocalError) — `build_report_data` pocita cely „advanced"
   blok jen uvnitr `if values and len(values) > 10:`. Promenna `hypo_ev` se
   plnila TAM, ale cetla se az O 1300 RADKU NIZ, MIMO ten blok (M302 GlucoBite
   Wellness Score). Pri n <= 10 tedy cely builder skoncil na
   `UnboundLocalError: cannot access local variable 'hypo_ev'` → HTTP 500
   na `/export/report-data` i na verejne HTML strance reportu.
   ⚠️ Neni to teoreticka situace: staci nove nasazeny telefon s odhlasenym
   CGM zdrojem (viz `docs/` — „CGM zdroj odpojen"), prvni dny uzivatele nebo
   14 dni bez senzoru. Chyba byla dokonce ZNAMA a zapsana v docstringu
   `tests/test_report_builder_parity_l05.py` („znama latentni NameError"),
   ale nikdy se neopravila, protoze ji zadny test NEVYVOLAL — parity testy ji
   zamerne obchazely tim, ze vzdy davaly > 10 cteni.

2) `sensor_active_percent` — jedina definice pro report i pro obrazovku
   Statistiky (viz `test_sensor_active_percent_parity_report_vs_statistics`).

⛔ Tenhle modul ZAMERNE testuje MALE datove sady. Kdyz ho nekdo bude „opravovat"
tim, ze prida data, opravuje spatnou vec.
"""
from datetime import datetime, timedelta, timezone

import pytest

from models.glucose_reading import GlucoseReading
from routers.export_report import (
    REPORT_TZ,
    build_report_data,
    get_report_data_internal,
)

pytestmark = pytest.mark.db

_REPORT_URL = "/api/v1/export/report-data"
_STATS_URL = "/api/v1/statistics/cgm-stats"


def _prague_midnight_utc(days_back: int = 0) -> datetime:
    _today_local = datetime.now(REPORT_TZ).replace(
        hour=0, minute=0, second=0, microsecond=0)
    return (_today_local - timedelta(days=days_back)).astimezone(timezone.utc)


def _add_cgm(db, user_id: int, ts: datetime, value: float, key: str) -> None:
    db.add(GlucoseReading(
        user_id=user_id, value=value, timestamp=ts,
        source="dexcom_share", is_calibration=False, is_deleted=False,
        idempotency_key=key))


# ═════════════════════════════════════════════════════════════════════════════
# 1) hypo_ev — report na malo datech NESMI spadnout
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("n_readings", [0, 1, 10])
async def test_report_survives_few_or_no_cgm_readings(db, test_user, n_readings):
    """<= 10 senzorovych cteni v obdobi → builder MUSI dobehnout.

    Pred opravou: UnboundLocalError: hypo_ev (routers/export_report.py:7041).
    Hranice je presne `len(values) > 10`, proto se testuje i n == 10.
    """
    day = _prague_midnight_utc(1)
    for i in range(n_readings):
        _add_cgm(db, test_user.id, day + timedelta(minutes=5 * i), 6.2,
                 f"few-cgm-{n_readings}-{i}")
    await db.flush()

    data = await build_report_data(
        test_user, 14, db, request=None, save_snapshot=False,
        include_trend=False)

    assert data.cgm.total_readings == n_readings
    _w = data.advanced.get("gbite_wellness")
    assert _w is not None, "Wellness blok musi existovat, i kdyz je prazdny"
    if n_readings == 0:
        # ⛔ Bez jedineho cteni skore NENI (jinak by report tvrdil
        # „14 dni bez hypoglykemie" nad obdobim, kde se nemerilo).
        assert _w["unavailable"] is True and _w["score"] == 0
    else:
        assert _w["components"]["hypo_free"]["days"] is not None
    # ⛔ pozitivni detekce: report NESMI o prazdnem obdobi tvrdit nic zeleneho
    assert data.quality.completeness_pct <= 50


async def test_report_endpoint_200_with_no_cgm_data(client, auth_headers, test_user):
    """Cela HTTP cesta (/export/report-data) — driv 500, ted 200."""
    resp = await client.get(f"{_REPORT_URL}?days=14", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["cgm"]["total_readings"] == 0


async def test_html_report_builder_survives_no_cgm_data(db, test_user):
    """Verejna HTML cesta (get_report_data_internal) — tatáz chyba, jina cesta.

    HTML report je to, co pacient posila lekarce odkazem; 500 tady znamena
    „pacient prijde bez podkladu".
    """
    data = await get_report_data_internal(test_user.id, 14, db)
    assert data.cgm.total_readings == 0
    assert data.advanced.get("gbite_wellness") is not None


# ═════════════════════════════════════════════════════════════════════════════
# 2) sensor_active_percent — JEDNA definice pro report i pro appku
# ═════════════════════════════════════════════════════════════════════════════

async def test_sensor_active_percent_parity_report_vs_statistics(
        client, auth_headers, test_user, db):
    """GB-REP-SENSORPCT: `/statistics/cgm-stats` melo natvrdo `days * 1440`
    (= 1 cteni za MINUTU), takze 5minutovy senzor mel STROP ~20 % a v appce
    svitilo oranzove „19 %", zatimco report u TYCHZ dat pise ~100 %.

    Dve cisla o teze veci ve dvou obrazovkach jedne aplikace = presne ta trida
    chyby, kterou projekt uz jednou resil (AUD8-004, TIR). Endpoint proto
    pouziva TOTEZ `_calculate_cgm_coverage` jako report.
    ⛔ Zadna treti varianta vypoctu.
    """
    # Souvisly 5min Dexcom od prazske pulnoci pred 2 dny AZ DO TEDA. Diky tomu
    # je pokryte OBOJE okno: kalendarni [pulnoc-2, pulnoc-0) reportu i posuvne
    # [ted-2d, ted] endpointu → obe cesty musi vyjit ~100 %.
    _start = _prague_midnight_utc(2)
    _now = datetime.now(timezone.utc)
    _i = 0
    _ts = _start
    while _ts <= _now:
        _add_cgm(db, test_user.id, _ts, 6.4, f"pct-{_i}")
        _i += 1
        _ts = _start + timedelta(minutes=5 * _i)
    await db.flush()

    stats = await client.get(f"{_STATS_URL}?days=2", headers=auth_headers)
    assert stats.status_code == 200, stats.text
    stats_pct = stats.json()["sensor_active_percent"]

    report = await build_report_data(
        test_user, 7, db, request=None, save_snapshot=False, include_trend=False)
    report2 = await build_report_data(
        test_user, 2, db, request=None, save_snapshot=False, include_trend=False)

    # 5min senzor s kompletnim pokrytim → ⛔ ne ~20 % (strop jmenovatele 1440)
    assert stats_pct > 95, (
        f"5min senzor s plnym pokrytim hlasi {stats_pct} % — "
        "to je zase jmenovatel 1440/den")
    # Tataz data, totez okno → obe obrazovky musi rict TOTEZ (pozitivni detekce).
    assert report2.cgm.sensor_active_percent > 95
    assert abs(report2.cgm.sensor_active_percent - stats_pct) < 5.0, (
        f"report {report2.cgm.sensor_active_percent} % vs appka {stats_pct} % "
        "— dve cisla o teze veci")
    # Report za 7 dni ma jen 2 dny dat → nizsi cislo (jine obdobi, ne jiny
    # vzorec); kadence je porad odvozena z dat.
    assert report.cgm.expected_readings_per_day == 288
    assert report.cgm.sensor_active_percent < report2.cgm.sensor_active_percent


async def test_sensor_active_percent_no_green_over_thin_data(db, test_user):
    """⛔ „Zelena nad nulou dat": par cteni v jinak prazdnem 14dennim okne
    NESMI dat vysoke procento aktivity senzoru.

    Historicky tu byl fallback, ktery pri absenci KOMPLETNIHO dne zmensil
    jmenovatel na ROZSAH REALNYCH DAT (`actual_hours`) — 11 cteni za 50 minut
    tak dalo 91,7 % a proslo i branou kvality (`sensor_active_percent >= 70`).
    Report by lekarce rekl „senzor aktivni 91,7 %" nad 14 dny, kde data
    prakticky nejsou.
    """
    start = _prague_midnight_utc(0) - timedelta(minutes=55)
    for i in range(11):
        _add_cgm(db, test_user.id, start + timedelta(seconds=300 * i), 6.0,
                 f"thin-{i}")
    await db.flush()

    data = await build_report_data(
        test_user, 14, db, request=None, save_snapshot=False, include_trend=False)

    assert data.cgm.sensor_active_percent < 1.0, (
        "11 cteni ve 14dennim okne nesmi vypadat jako pokryte obdobi")
    assert data.cgm.sensor_active_percent < 70  # brana kvality musi zustat cervena

"""CGM GUARD v REPORTU (2026-08-26): report pro lékařku musí filtrovat `quality_flag`.

PROČ TENHLE MODUL EXISTUJE
--------------------------
`services/cgm_ingest_guard.py` označuje při ingestu hodnoty, o kterých appka
sama ví, že jsou nedůvěryhodné (senzor mimo tělo, po expiraci, warm-up,
„zamrzlá" řada). `routers/statistics.py` (obrazovka Statistiky v mobilu) je
z TIR/GMI/CV vylučovalo od začátku — **`routers/export_report.py` NE**.

Důsledek do 8/2026: PDF/HTML report, který jde LÉKAŘCE a podle kterého se mění
léčba, počítal TIR, GMI, průměr i počty hypoglykémií z hodnot, které appka
sama považovala za nesmysl. A protože obrazovka Statistiky je vylučovala,
existovaly nad JEDNÍMI daty DVĚ RŮZNÉ PRAVDY.

CO SE TU HLÍDÁ
--------------
  1. Označená hodnota REÁLNĚ MĚNÍ číslo TIR v reportu (kdyby filtr vypadl,
     test spadne).
  2. **Report a /statistics dávají nad stejnými daty STEJNÁ ČÍSLA.** Tohle je
     to podstatné — rozejít se smí až po vědomé změně obou stran.
  3. Slabší příznak `trend_unreliable` se NEVYLUČUJE (chybějící šipka není
     špatná hodnota) — shodně s `cgm_ingest_guard.STATS_EXCLUDED_FLAGS`.
  4. Hypoglykémie se tímhle filtrem nemůže ztratit.
  5. Křivka vs. výpočet: podezřelý úsek se v grafu kreslí jako MEZERA, ale
     do metrik nevstupuje.

Testy jedou proti REÁLNÉMU SQL nad in-memory SQLite s produkčním schématem
`glucose_readings` (stejný harness jako `test_agp_cgm_sources_2026_07.py`),
takže netestují „je tam nějaký filtr", ale SKUTEČNĚ VYBRANÉ ŘÁDKY.

Bez PostgreSQL:
    cd backend && python -m pytest tests/test_report_quality_flag_2026_08.py -q --noconftest
"""
import asyncio
from collections import namedtuple
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select

from models.glucose_reading import GlucoseReading
from routers import export_report as er
from routers import statistics as st
from services import cgm_ingest_guard as cgm_guard
from services import glucose_stats as gs


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji PostgreSQL."""
    yield


# ── SQLite harness (převzato z test_agp_cgm_sources_2026_07.py) ──────────────
class _Result:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)

    def all(self):
        return list(self._rows)

    def first(self):
        """⭐ 2026-09-18: `/statistics` si nově tahá cílové rozmezí pacienta
        (`statistics._resolve_user_targets` → `.first()`). Bez téhle metody by
        harness spadl na AttributeError místo na tom, co se testuje."""
        return self._rows[0] if self._rows else None

    def scalar_one_or_none(self):
        """Pro `utils.time_utils.resolve_user_timezone` (volá ho
        `/statistics/daily-tir`). Jednosloupcový SELECT → hodnota, nebo None."""
        return self._rows[0][0] if self._rows else None


def _aware(rows):
    """SQLite dialekt zahazuje tzinfo; všechno je UTC, jen ho vrátíme zpět."""
    if not rows:
        return []
    Row = namedtuple("Row", rows[0]._fields)
    out = []
    for r in rows:
        out.append(Row(*[
            v.replace(tzinfo=timezone.utc)
            if isinstance(v, datetime) and v.tzinfo is None else v
            for v in r
        ]))
    return out


class SqliteDb:
    def __init__(self, conn):
        self.conn = conn
        self.calls = []

    async def execute(self, stmt):
        rows = _aware(self.conn.execute(stmt).fetchall())
        self.calls.append((stmt, rows))
        return _Result(rows)


class _User:
    def __init__(self, uid=1):
        self.id = uid


#: ⭐ 2026-09-18 — CÍLOVÉ ROZMEZÍ PACIENTA V PARITNÍM TESTU.
#:
#: ⛔ ZÁMĚRNĚ NENÍ 3,9–10,0. Kdyby bylo, test by nic nedokazoval: TIR za cílem
#: pacienta a TIR za mezinárodním pásmem by vyšly stejně a „report a
#: /statistics souhlasí" by platilo i tehdy, kdyby jedna ze stran prahy
#: ignorovala. Přesně tak byl tenhle test do 18. 9. 2026 **falešně zelený** —
#: `/statistics` počítalo natvrdo 3,9–10,0 a nikdo si toho nevšiml.
#:
#: 4,0–9,0 je zvolené tak, aby nad daty `_dataset()` (5,0 v cíli, 15,0 nad ním)
#: dávalo JINÁ čísla než mezinárodní pásmo, kdyby některá strana prahy pustila.
TEST_TARGET_LOW = 4.0
TEST_TARGET_HIGH = 9.0


def _make_db(readings, *, target_low=TEST_TARGET_LOW, target_high=TEST_TARGET_HIGH):
    """readings: [(value, timestamp, source, is_calibration, is_deleted, quality_flag)]

    ⚠️ ``user_profiles`` se zakládá RUČNĚ přes DDL: model má sloupce typu
    PostgreSQL ``JSONB``, které SQLite z ORM metadat vyrobit neumí (stejný
    důvod a stejný postup jako v ``test_garmin_current_stats_2026_08.py``).
    Vybírají se z ní jen ``target_low``/``target_high``, takže minimální
    definice stačí.
    ``target_low=None`` ⇒ profil se NEVLOŽÍ vůbec (chování „pacient bez profilu").
    """
    engine = create_engine("sqlite://")
    GlucoseReading.__table__.create(engine)
    conn = engine.connect()
    conn.exec_driver_sql(
        "CREATE TABLE user_profiles ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " user_id INTEGER NOT NULL,"
        " target_low REAL, target_high REAL,"
        # `timezone` je tu kvůli `/statistics/daily-tir`, které přes
        # `resolve_user_timezone` sahá do TÉŽE tabulky. NULL ⇒ Europe/Prague.
        " timezone TEXT)"
    )
    if target_low is not None:
        conn.exec_driver_sql(
            "INSERT INTO user_profiles (user_id, target_low, target_high)"
            " VALUES (1, ?, ?)", (target_low, target_high))
    now = datetime.now(timezone.utc)
    conn.execute(
        GlucoseReading.__table__.insert(),
        [
            dict(
                id=i + 1, user_id=1, value=v, timestamp=ts, source=src,
                sensor_serial=None, raw_value=None, is_calibration=cal,
                idempotency_key=f"k{i}", is_deleted=dele, quality_flag=qf,
                created_at=now, updated_at=now,
            )
            for i, (v, ts, src, cal, dele, qf) in enumerate(readings)
        ],
    )
    return SqliteDb(conn)


def _series(source, value, start, end, *, step_min=5, quality_flag=None):
    out, ts = [], start
    while ts < end:
        out.append((value, ts, source, False, False, quality_flag))
        ts += timedelta(minutes=step_min)
    return out


@pytest.fixture(autouse=True)
def _clean_cgm_context(monkeypatch):
    """Report čte CGM arbitráž z contextvars — každý test startuje čistý.
    Bez segmentů/primary spadne `CGM_SENSOR_ONLY` na `source NOT IN
    ('manual','mock')`, což je přesně stav, ve kterém je srovnatelný
    s `/statistics/cgm-stats` (`source != 'manual'`)."""
    async def _tz(_db, _uid):
        return er.REPORT_TZ

    monkeypatch.setattr(er, "resolve_user_timezone", _tz)
    er._cgm_primary_var.set(None)
    er._cgm_segments_var.set(None)
    yield
    er._cgm_primary_var.set(None)
    er._cgm_segments_var.set(None)


def _run(coro):
    return asyncio.run(coro)


def _report_values(db, since, until):
    """Hodnoty, které report REÁLNĚ pustí do výpočtu — přes produkční
    `CGM_SENSOR_ONLY` (tedy včetně nově přidaného `cgm_quality_clause()`)."""
    stmt = (select(GlucoseReading.value)
            .where(GlucoseReading.user_id == 1,
                   GlucoseReading.timestamp >= since,
                   GlucoseReading.timestamp < until,
                   *er.CGM_SENSOR_ONLY))
    return [r[0] for r in _aware(db.conn.execute(stmt).fetchall())]


def _report_rows(db, since, until):
    """B21 (2. 10. 2026): jako `_report_values`, ale i s časem — report i
    `/statistics` od B21.1 váží čtení ČASEM (`gs.vahy_casem`)."""
    stmt = (select(GlucoseReading.value, GlucoseReading.timestamp)
            .where(GlucoseReading.user_id == 1,
                   GlucoseReading.timestamp >= since,
                   GlucoseReading.timestamp < until,
                   *er.CGM_SENSOR_ONLY)
            .order_by(GlucoseReading.timestamp.asc()))
    return _aware(db.conn.execute(stmt).fetchall())


def _dataset(flag):
    """14 dní 5,0 mmol/L (v cíli) + 3 hodiny 15,0 mmol/L (nad cílem).

    Vysoký blok je ten, který guard označí jako `flag` (typicky „zamrzlá řada"
    = senzor sundaný na stole). Před označením táhne TIR dolů, po označení do
    výpočtu nesmí.
    """
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=13)
    rows = _series("dexcom_g7", 5.0, start, now - timedelta(hours=3))
    rows += _series("dexcom_g7", 15.0, now - timedelta(hours=3), now,
                    quality_flag=flag)
    return rows, start, now


# ═══════════════════════════════════════════════════════════════════════════
# 1. Označená hodnota MUSÍ změnit TIR reportu
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("flag", sorted(cgm_guard.STATS_EXCLUDED_FLAGS))
def test_flagged_readings_change_report_tir(flag):
    """Stejná data, jediný rozdíl = `quality_flag` → report MUSÍ dát jiné TIR.

    Kdyby filtr v `export_report` vypadl, obě větve vrátí totéž a test spadne.
    """
    rows_clean, start, now = _dataset(None)
    rows_flagged, _, _ = _dataset(flag)

    tir_before = gs.glucose_band_percentages(
        _report_values(_make_db(rows_clean), start, now))["tir"]
    tir_after = gs.glucose_band_percentages(
        _report_values(_make_db(rows_flagged), start, now))["tir"]

    assert tir_before < 100.0, "test data nedávají smysl — vysoký blok neubral TIR"
    assert tir_after == 100.0, (
        f"report pořád počítá hodnoty označené jako '{flag}' "
        f"(TIR {tir_after} místo 100)")
    assert tir_after != tir_before


def test_trend_unreliable_is_deliberately_kept():
    """`trend_unreliable` NENÍ ve `STATS_EXCLUDED_FLAGS` — chybějící šipka
    neznamená špatnou hodnotu. Report ji tedy musí počítat dál (jinak bychom
    přišli o legitimní data po startu každé session)."""
    rows, start, now = _dataset(cgm_guard.FLAG_TREND_UNRELIABLE)
    rows_clean, _, _ = _dataset(None)

    assert (_report_values(_make_db(rows), start, now)
            == _report_values(_make_db(rows_clean), start, now))


def test_historical_null_quality_flag_passes():
    """Historie (`quality_flag IS NULL`) se nesmí zpětně ztratit."""
    rows, start, now = _dataset(None)
    vals = _report_values(_make_db(rows), start, now)
    assert len(vals) == len(rows)


# ═══════════════════════════════════════════════════════════════════════════
# 2. ⭐ Report a /statistics MUSÍ dát STEJNÁ čísla nad stejnými daty
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("flag", [None, *sorted(cgm_guard.ALL_FLAGS)])
def test_report_and_statistics_agree_on_tir(flag):
    """Dvě různé pravdy pro lékařku a pro pacienta = horší než původní chyba.

    `/statistics/cgm-stats` se volá NAPŘÍMO (jeho jediný dotaz jde do
    `glucose_readings`), reportová strana se sestaví z produkčního
    `CGM_SENSOR_ONLY`. Nad stejnými řádky musí vyjít stejné TIR/GMI/CV.

    🔴 OPRAVA 18. 9. 2026 — tenhle test byl FALEŠNĚ ZELENÝ.
    `gs.glucose_band_percentages(report_vals)` se volalo **bez prahů**, tedy
    s výchozími 3,9–10,0. Jenže report počítá TIR z cíle PACIENTA
    (`user_profiles.target_low/high`, M217) — porovnávalo se tedy
    „report za pacientovým cílem" proti „přepočtu za mezinárodním pásmem" a
    vycházelo to jen proto, že testovací profil neexistoval a obě strany
    spadly na 3,9–10,0. `/statistics` přitom prahy vůbec nečetlo.
    ⇒ Profil má teď NESTANDARDNÍ cíl (`TEST_TARGET_LOW/HIGH`) a očekávaná
    pásma se počítají za NÍM. Kdyby některá strana prahy zase zahodila,
    test spadne.
    """
    rows, _start, _now = _dataset(flag)
    db_stats = _make_db(rows)
    db_report = _make_db(rows)

    stats = _run(st.get_cgm_stats(days=14, current_user=_User(), db=db_stats))

    # Report: STEJNÉ okno jako /statistics (now - 14 d, bez horní meze).
    since = datetime.now(timezone.utc) - timedelta(days=14)
    _rr = _report_rows(
        db_report, since, datetime.now(timezone.utc) + timedelta(days=1))
    report_vals = [r.value for r in _rr]

    assert report_vals, "report nevybral žádná data — test by nic nedokazoval"
    # B21 (2. 10. 2026): obě strany váží ČASEM tatáž funkce `gs.vahy_casem`
    # (okno do „teď" — poslední čtení nezastupuje budoucnost).
    _vahy = gs.vahy_casem([r.timestamp for r in _rr],
                          okno=(since, datetime.now(timezone.utc)))
    avg, sd, cv = gs.mean_sd_cv(report_vals, vahy=_vahy)
    bands = gs.glucose_band_percentages(
        report_vals, tir_low=TEST_TARGET_LOW, tir_high=TEST_TARGET_HIGH, vahy=_vahy)

    # ⭐ Prahy jdou v odpovědi s sebou — bez nich je TIR nesdělitelné číslo.
    assert (stats.tir_low, stats.tir_high) == (TEST_TARGET_LOW, TEST_TARGET_HIGH)
    assert stats.total_readings == len(report_vals), (
        "report a /statistics vidí RŮZNÝ POČET čtení nad stejnými daty")
    assert stats.tir_percent == round(bands["tir"], 1)
    assert stats.tbr1_percent == round(bands["tbr1"], 1)
    assert stats.tar1_percent == round(bands["tar1"], 1)
    assert stats.avg_glucose == round(avg, 2)
    assert stats.sd_glucose == round(sd, 2)
    assert stats.cv_percent == round(cv, 1)
    assert stats.gmi_percent == round(gs.gmi_percent(avg), 1)


def test_patient_target_range_really_moves_statistics_tir():
    """⭐ 18. 9. 2026: prahy pacienta MUSÍ být v `/statistics` vidět na číslech.

    ⛔ Proč zvlášť a proč tahle data: nad `_dataset()` (5,0 a 15,0 mmol/L) vyjde
    TIR pro 3,9–10,0 i pro 4,0–9,0 STEJNĚ — obě hodnoty leží mimo obě hranice.
    Paritní test výše by tedy prošel i tehdy, kdyby `/statistics` prahy zase
    ignorovalo. Tady jsou proto hodnoty ZÁMĚRNĚ v pásmu, kde se obě rozmezí
    liší: 9,5 mmol/L je „v cíli" mezinárodně, ale NAD cílem pacienta 4,0–9,0.
    """
    now = datetime.now(timezone.utc)
    start = now - timedelta(hours=12)
    mid = now - timedelta(hours=6)
    rows = _series("dexcom_g7", 5.0, start, mid)      # v cíli obou rozmezí
    rows += _series("dexcom_g7", 9.5, mid, now)       # v cíli JEN mezinárodně

    # (a) pacient s vlastním cílem 4,0–9,0 → půlka času nad cílem
    stats = _run(st.get_cgm_stats(days=1, current_user=_User(),
                                  db=_make_db(rows)))
    # B21 (2. 10. 2026): váhy ČASEM — první čtení řady zastupuje 7,5 min
    # zpět (volná hrana, pravidlo ±7,5 min), poslední jen do „teď" ⇒ 50,2 %
    # místo přesných 50,0 %. Test hlídá prahy pacienta (100 % = 3,9–10,0).
    assert stats.tir_percent == pytest.approx(50.0, abs=0.3), (
        "/statistics počítá TIR z jiných mezí než z profilu pacienta "
        f"(dostali jsme {stats.tir_percent} %; 100 % = natvrdo 3,9–10,0)")
    assert stats.tar1_percent == pytest.approx(50.0, abs=0.3), (
        "TAR1 musí respektovat horní mez pacienta")
    # ⛔ TBR/TAR2/TITR zůstávají na FIXNÍCH klinických prazích
    assert stats.tbr1_percent == 0.0
    assert stats.tar2_percent == 0.0

    # (b) pacient BEZ profilu → mezinárodní 3,9–10,0 → chování jako dřív
    stats_def = _run(st.get_cgm_stats(days=1, current_user=_User(),
                                      db=_make_db(rows, target_low=None)))
    assert (stats_def.tir_low, stats_def.tir_high) == (3.9, 10.0)
    assert stats_def.tir_percent == 100.0, (
        "chybějící profil musí spadnout na mezinárodní rozmezí, ne na nic")


def test_daily_tir_uses_patient_target_range():
    """Denní TIR (graf „TIR trend po dnech") ⛔ nesmí mít jiné měřítko než
    souhrnná karta nad ním — jinak má uživatel na JEDNÉ obrazovce dvě
    nesrovnatelná čísla. Stejná data i stejná logika jako v testu výše."""
    now = datetime.now(timezone.utc)
    start = now - timedelta(hours=12)
    mid = now - timedelta(hours=6)
    rows = _series("dexcom_g7", 5.0, start, mid)
    rows += _series("dexcom_g7", 9.5, mid, now)

    daily = _run(st.get_daily_tir(days=7, current_user=_User(),
                                  db=_make_db(rows)))
    assert daily, "denní TIR nevrátil žádný den"
    # ⚠️ Okno může podle času běhu testu spadnout do jednoho NEBO dvou
    # lokálních dnů (bucketuje se po půlnocích), takže jednotlivý den může
    # vyjít i 100 % — ⛔ per-den se tedy tvrdit nedá nic. Vážený průměr přes
    # všechny dny ale MUSÍ dát 50 % (půlka čtení je 9,5 = nad cílem pacienta).
    # Kdyby endpoint počítal natvrdo z 3,9–10,0, vyjde 100 %.
    _n = sum(d.reading_count for d in daily)
    _in_target = sum(d.tir_percent / 100.0 * d.reading_count for d in daily)
    # B21 (2. 10. 2026): denní TIR je vážený ČASEM (hrany řady ±7,5 min) ⇒
    # přepočet přes počty čtení dá 50 ± 0,5 %; natvrdo 3,9–10,0 by dalo 100 %.
    assert round(_in_target / _n * 100, 1) == pytest.approx(50.0, abs=0.5), (
        "/statistics/daily-tir počítá z natvrdo psaných mezí, ne z profilu")


def test_report_and_statistics_use_the_same_shared_clause():
    """Filtr NENÍ zkopírovaný — obě strany volají tentýž helper.

    (Kdyby to někdo rozkopíroval, tenhle test to nechytí; chytí to test výše.
    Tohle hlídá to druhé: že `export_report.cgm_quality_clause()` skutečně
    deleguje na `cgm_ingest_guard`, a nezačal si žít vlastním životem.)
    """
    a = str(er.cgm_quality_clause().compile(
        compile_kwargs={"literal_binds": True}))
    b = str(cgm_guard.stats_exclusion_clause(GlucoseReading.quality_flag)
            .compile(compile_kwargs={"literal_binds": True}))
    assert a == b


# ═══════════════════════════════════════════════════════════════════════════
# 3. ⛔ Hypoglykémie se tímhle filtrem NESMÍ ztratit
# ═══════════════════════════════════════════════════════════════════════════
def test_hypo_is_never_flagged_at_ingest():
    """Řetěz pojistek: guard hodnoty <= HYPO_FAIL_OPEN_MMOL vůbec neoznačuje,
    takže žádný filtr postavený na `quality_flag` je nemůže vyhodit.

    Klinický práh hypoglykémie je 3,9 mmol/L; fail-open práh musí být nad ním.
    """
    assert cgm_guard.HYPO_FAIL_OPEN_MMOL >= 3.9

    now = datetime.now(timezone.utc)
    items = [type("_I", (), {"value": 3.2, "timestamp": now, "raw_value": 58})()] * 12
    guard = cgm_guard.get_guard_by_id("dexcom_share")
    res = cgm_guard.evaluate(guard, items)
    assert all(f is None for f in res.flags), (
        "guard označil hypo hodnotu — report/statistiky by ji zahodily")


def test_flagged_hypo_row_would_still_be_counted_if_it_ever_existed():
    """Obrácená pojistka: i kdyby se do DB historicky dostal označený řádek
    pod 3,9, report ho z TBR nevyhodí? **VYHODÍ.** Tenhle test ten fakt
    ZAZNAMENÁVÁ, ať je vidět, kde přesně bezpečnost stojí: NE na filtru, ale
    na tom, že guard hypo hodnoty vůbec neoznačuje (test výše)."""
    now = datetime.now(timezone.utc)
    start = now - timedelta(hours=2)
    rows = _series("dexcom_g7", 3.2, start, now,
                   quality_flag=cgm_guard.FLAG_FROZEN)
    assert _report_values(_make_db(rows), start, now) == [], (
        "chování se změnilo — přehodnoť komentář a bezpečnostní argument")


# ═══════════════════════════════════════════════════════════════════════════
# 4. Křivka vs. výpočet
# ═══════════════════════════════════════════════════════════════════════════
def test_curve_variant_keeps_suspect_rows_metrics_variant_does_not():
    """`CGM_SENSOR_WITH_SUSPECT` (křivka) podezřelé řádky NECHÁVÁ — denní
    profil je pak vykreslí jako `y: None`, tedy MEZERU, místo aby Chart.js
    natáhl přes několikahodinový výpadek vymyšlenou rovnou čáru.
    `CGM_SENSOR_ONLY` (výpočty) je vyhazuje."""
    rows, start, now = _dataset(cgm_guard.FLAG_SENSOR_INACTIVE)
    db = _make_db(rows)

    curve = _aware(db.conn.execute(
        select(GlucoseReading.value)
        .where(GlucoseReading.user_id == 1,
               GlucoseReading.timestamp >= start,
               GlucoseReading.timestamp < now,
               *er.CGM_SENSOR_WITH_SUSPECT)).fetchall())
    metrics = _report_values(db, start, now)

    assert len(curve) > len(metrics), "křivka přišla o podezřelý úsek"
    assert 15.0 in {r[0] for r in curve}
    assert 15.0 not in set(metrics), "podezřelá hodnota se dostala do výpočtu"


def test_python_predicate_matches_sql_predicate():
    """`cgm_reading_is_suspect` (rozhoduje o `y: None` v křivce) musí říkat
    přesně totéž co SQL filtr — jinak by graf a čísla nesouhlasily."""
    for flag in cgm_guard.ALL_FLAGS:
        assert er.cgm_reading_is_suspect(flag) is (
            flag in cgm_guard.STATS_EXCLUDED_FLAGS)
    assert er.cgm_reading_is_suspect(None) is False


# ═══════════════════════════════════════════════════════════════════════════
# 5. AGP end-to-end přes skutečný endpoint
# ═══════════════════════════════════════════════════════════════════════════
def test_agp_percentiles_ignore_flagged_readings():
    """AGP je graf, podle kterého lékařka čte denní profil. Označený úsek
    nesmí táhnout percentily."""
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=13)
    clean = _series("dexcom_g7", 6.0, start, now)
    junk = _series("dexcom_g7", 20.0, start, now, quality_flag=cgm_guard.FLAG_FROZEN)

    pts = _run(er.get_agp_data(days=14, current_user=_User(),
                               db=_make_db(clean + junk)))
    assert pts, "AGP nevrátilo žádné body"
    assert {p.p50 for p in pts} == {6.0}, (
        "AGP median tažený hodnotami označenými jako nedůvěryhodné")


# ═══════════════════════════════════════════════════════════════════════════
# 6. ZNÁMÉ ZBYLÉ ROZDÍLY report vs /statistics (charakterizační test)
# ═══════════════════════════════════════════════════════════════════════════
def test_known_remaining_divergences_report_vs_statistics():
    """✅ DLUH SPLACEN V3-C C15, 2026-09-26 — report a `/statistics` se shodují.

    Do 26. 9. 2026 to byl ZÁZNAM DLUHU: report a `/statistics` se lišily ve
    TŘECH věcech, které úloha filtru kvality vědomě NEŘEŠILA:

      1. `source = 'mock'`      — report vylučoval, /statistics NE
      2. `is_deleted = true`    — report vylučoval, /statistics NE
      3. arbitráž zdrojů        — report vybírá JEDEN vlastnící zdroj na úsek
                                  (NALEZ-4), /statistics sečetlo Libre i Dexcom

    Test tehdy předepisoval: *„až se to bude opravovat, tenhle test spadne —
    ať se to neopraví jen na jedné straně"*. Od C15 (V3-C, 26. 9. 2026,
    `routers/statistics.py::_cgm_radky_pro_statistiky` — základní filtr shodný
    s reportem + `_jeden_zdroj_v_kazdem_okamziku`) jsou mock / smazané /
    arbitráž sjednocené. ⇒ Test je teď POZITIVNÍ PARITA (V3-Z, koordinátor):
    obě strany musí pustit stejná čtení. Vrátí-li se na kterékoli straně
    jeden z filtrů (mock / smazané), spadne.

    Bod 3 (arbitráž) hlídá end-to-end na Postgresu
    `test_statistiky_filtry_2026_09_2x.py::test_soubeh_libre_a_dexcom_jeden_zdroj`.
    """
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=1)
    rows = _series("dexcom_g7", 5.0, start, now)
    rows += [(20.0, start + timedelta(minutes=1), "mock", False, False, None)]
    rows += [(20.0, start + timedelta(minutes=2), "dexcom_g7", False, True, None)]

    stats = _run(st.get_cgm_stats(days=14, current_user=_User(),
                                  db=_make_db(rows)))
    report_vals = _report_values(
        _make_db(rows), datetime.now(timezone.utc) - timedelta(days=14),
        now + timedelta(days=1))

    assert len(report_vals) == len(rows) - 2, "report pustil mock/smazané"
    # ⭐ Parita (C15): /statistics pustí PŘESNĚ totéž co report — ⛔ ani mock,
    # ⛔ ani smazanou hodnotu.
    assert stats.total_readings == len(report_vals) == len(rows) - 2, (
        f"/statistics ({stats.total_readings}) a report ({len(report_vals)}) "
        f"se rozešly — mock/smazané se počítají jen na jedné straně "
        f"(čekám {len(rows) - 2} ze {len(rows)})")
    # Mock i smazaná mají 20,0 — kdyby prošly, průměr by nebyl 5,0.
    assert stats.avg_glucose == pytest.approx(5.0, abs=0.05), stats.avg_glucose

    # ⭐ Mock SÁM (bez skutečného senzoru). 🪤 Ve smíšené řadě výš mock jako
    # menšinový „zdroj“ odfiltruje už arbitráž (`_jeden_zdroj_v_kazdem_okamziku`)
    # — vrácený filtr `mock` by tam test NEchytil (ověřeno mutací V3-Z).
    # Tady arbitráž nemá z čeho vybírat ⇒ hlídá se přímo filtr `mock`.
    jen_mock = _series("mock", 20.0, start, now)
    stats_mock = _run(st.get_cgm_stats(days=14, current_user=_User(),
                                       db=_make_db(jen_mock)))
    report_mock = _report_values(
        _make_db(jen_mock), datetime.now(timezone.utc) - timedelta(days=14),
        now + timedelta(days=1))
    assert report_mock == [], "report pustil mock"
    assert stats_mock.total_readings == len(report_mock) == 0, (
        f"/statistics započetlo {stats_mock.total_readings} mock čtení")

"""V3-OPRAVY (26. 9. 2026) — opravy z nezávislé revize V3 (`vlny/zaznamy/V3-REVIZE.md`).

🗣️ Majitel 26. 9. 2026: „ok ty opravy co navrhujes na konci zpravy udelej to je fajne".

* **L6 (text ISF v reportu):** věta „nocni blok smi davku jen snizit proti
  celodennimu" neodpovídala `vyber_isf` — noc se porovnává s DALŠÍ POUŽITELNOU
  úrovní (celodenní → ruční → 100/TDD) a pod cílem se směr obrací (V2c-OPRAVY).
  ⛔ Mění se jen popisný text reportu, výpočet ne.
* **L4 / C13 (jedna konstanta prahu):** export bere práh pokrytí pro srovnání
  jídel z `meal_auc_service.MIN_POKRYTI_SROVNANI_PCT` (dřív vlastní kopie 70.0).
* **L1 / R01 (výkon):** parita arbitráže CGM zdrojů před / po — viz
  `test_r01_*` níž.

    bash scripts/dev-sandbox-postgres.sh tests/test_v3_opravy_2026_09_26.py
"""
from __future__ import annotations

import pytest

from routers import export_report as er
from tests.test_report_texty_2026_09_2x import _isf_odhad_dict, _render


# ═══════════════════════════════════════════════════════════════════════════
# L6 — text o nočním ISF přesně podle `vyber_isf`
# ═══════════════════════════════════════════════════════════════════════════

def test_l6_nocni_isf_text_podle_vyber_isf():
    """⭐ Dnes spadne: report tvrdí „jen snizit proti celodennimu"."""
    html = _render(advanced={"isf_odhad": _isf_odhad_dict()})
    assert "noční blok smi dávku jen snizit proti celodennimu" not in html
    # porovnání s DALŠÍ použitelnou úrovní (celodenní → ruční → 100/TDD)
    assert "s další použitelnou úrovní (celodenní, jinak ruční, jinak 100/TDD)" in html
    # směr podle znaménka korekce (V2c-OPRAVY)
    assert "nad cílem větší ISF (menší korekce)" in html
    assert "pod cílem menší ISF (větší odečet)" in html
    assert "v noci tak výsledná dávka nikdy nevyjde vyšší" in html


# ═══════════════════════════════════════════════════════════════════════════
# L4 / C13 — jedna konstanta prahu pokrytí
# ═══════════════════════════════════════════════════════════════════════════

def test_c13_jedna_konstanta_prahu_pokryti():
    """⭐ Dnes spadne: export má vlastní `MEAL_RANKING_MIN_COVERAGE_PCT = 70.0`,
    takže změna prahu v `meal_auc_service` by se do reportu nepromítla."""
    from services import meal_auc_service

    assert er.MEAL_RANKING_MIN_COVERAGE_PCT is meal_auc_service.MIN_POKRYTI_SROVNANI_PCT


def test_c13_sql_podminka_beze_zmeny():
    """Parita: SQL podmínka žebříčku je pořád „pokrytí není NULL a ≥ 70"."""
    from sqlalchemy.dialects import postgresql

    sql = [str(c.compile(dialect=postgresql.dialect(),
                         compile_kwargs={"literal_binds": True}))
           for c in er._meal_coverage_ok()]
    assert sql == ["meal_responses.cgm_coverage_pct IS NOT NULL",
                   "meal_responses.cgm_coverage_pct >= 70.0"]


# ═══════════════════════════════════════════════════════════════════════════
# L1 / R01 — trend: jeden dotaz, arbitráž mimo event loop, VÝSLEDEK STEJNÝ
# ═══════════════════════════════════════════════════════════════════════════

import math  # noqa: E402
import random  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402

from sqlalchemy import insert  # noqa: E402

from models.glucose_reading import GlucoseReading  # noqa: E402
from services import cgm_ingest_guard as cgm_guard  # noqa: E402

UTC = timezone.utc


def _today_local_midnight() -> datetime:
    return datetime.now(er.REPORT_TZ).replace(hour=0, minute=0, second=0, microsecond=0)


async def _synteticka_historie(db, uid: int, seed: int) -> datetime:
    """Realistická „ošklivá" data za ~10 měsíců, vrací period_to (UTC).

    * Libre po 15 min 300 → 40 dní zpět, 2denní díra kolem 200. dne,
    * Dexcom po 5 min posledních 60 dní (20 dní SOUBĚH s Libre),
    * krátký návrat Libre 10 → 8 dní zpět (souběh uprostřed Dexcomu),
    * podezřelé `quality_flag` (frozen / warm-up / …) i slabší
      `trend_unreliable`, smazané, kalibrace, `manual`, `mock`,
    * body přesně na lokální půlnoci 1. dne měsíce (hranice měsíců),
    * hypo (hodnoty < 3,9) i vysoké hodnoty.
    """
    rnd = random.Random(seed)
    today = _today_local_midnight()
    pt = today.astimezone(UTC)
    flags = sorted(cgm_guard.STATS_EXCLUDED_FLAGS) + ["trend_unreliable"]
    rows, n = [], 0

    def add(ts, source, *, deleted=False, calib=False, flag=None, value=None):
        nonlocal n
        n += 1
        v = value if value is not None else round(
            7.0 + 4.0 * math.sin(n / 37.0) + rnd.uniform(-3.8, 3.5), 1)
        rows.append(dict(user_id=uid, value=max(2.2, v), timestamp=ts, source=source,
                         is_calibration=calib, is_deleted=deleted, quality_flag=flag,
                         idempotency_key=f"r01p-{seed}-{n}"))

    def rada(start, end, step_min, source):
        ts = start
        while ts < end:
            r = rnd.random()
            if r < 0.02:
                add(ts, source, flag=rnd.choice(flags))
            elif r < 0.03:
                add(ts, source, deleted=True, value=2.5)
            elif r < 0.035:
                add(ts, source, calib=True)
            else:
                add(ts, source)
            ts += timedelta(minutes=step_min, seconds=rnd.choice((0, 0, 7, -5)))

    utc = lambda d: (today - timedelta(days=d)).astimezone(UTC)  # noqa: E731
    rada(utc(300), utc(201), 15, "libre_api")
    rada(utc(199), utc(40), 15, "libre_api")
    rada(utc(60), pt - timedelta(minutes=3), 5, "dexcom_share")
    rada(utc(10), utc(8), 15, "libre_api")
    for i in range(0, 300, 3):
        add(utc(i) + timedelta(hours=12), "manual", value=3.0)
        add(utc(i) + timedelta(hours=13), "mock", value=20.0)
    # hranice měsíců: body přesně na lokální půlnoci 1. dne
    for back in range(1, 11):
        first = (today.replace(day=1) - timedelta(days=28 * back)).replace(day=1)
        add(first.astimezone(UTC), "libre_api" if back > 2 else "dexcom_share", value=3.4)
    await db.execute(insert(GlucoseReading), rows)
    await db.flush()
    return pt


async def _trend_referencni(db, uid: int, pt: datetime) -> dict:
    """PŮVODNÍ cesta (před V3-OPRAVY): arbitráž `_load_cgm_sources` + druhý
    dotaz s `CGM_SENSOR_ONLY` uvnitř `_cgm_sources_for_window`."""
    months = er._calendar_month_windows(pt, 12)
    rs, re_ = months[0][0], months[-1][1]
    async with er._cgm_sources_for_window(db, uid, rs, re_, where="ref"):
        return await er._historical_trend_rows(uid, db, months, rs, re_)


@pytest.mark.parametrize("seed", [1, 7, 42])
async def test_r01_parita_trendu_pred_po(db, test_user, seed):
    """⭐ PARITA: nová jednodotazová cesta dá BIT-IDENTICKÝ trend jako původní
    dvoudotazová (měsíční TIR/TBR/GMI/CV/průměr/TDD/pokrytí/hypo_count)."""
    pt = await _synteticka_historie(db, test_user.id, seed)
    months = er._calendar_month_windows(pt, 12)
    # smysluplnost: v okně trendu je opravdu víc segmentů (souběh + předání)
    _p, segs = await er._load_cgm_sources(db, test_user.id, months[0][0], months[-1][1])
    assert len(segs) >= 2, segs

    new = await er.get_historical_trend(test_user.id, db, pt)
    ref = await _trend_referencni(db, test_user.id, pt)
    assert new == ref
    assert sum(1 for m in new["monthly"] if m["has_data"]) >= 8
    assert any(m.get("hypo_count") for m in new["monthly"])


async def test_r01_parita_jediny_zdroj_a_prazdno(db, test_user):
    """Parita i v nejčastějším případu (jeden senzor) a bez dat."""
    today = _today_local_midnight()
    pt = today.astimezone(UTC)
    assert (await er.get_historical_trend(test_user.id, db, pt)
            == await _trend_referencni(db, test_user.id, pt))
    rows = [dict(user_id=test_user.id, value=5.0 + (i % 50) / 10.0,
                 timestamp=pt - timedelta(minutes=5 * i), source="dexcom_share",
                 is_calibration=False, is_deleted=False,
                 quality_flag=("frozen" if i % 97 == 0 else None),
                 idempotency_key=f"r01j-{i}") for i in range(1, 40000)]
    await db.execute(insert(GlucoseReading), rows)
    await db.flush()
    assert (await er.get_historical_trend(test_user.id, db, pt)
            == await _trend_referencni(db, test_user.id, pt))


async def test_r01_trend_jeden_dotaz_na_glykemie(db, test_user, monkeypatch):
    """⭐ Dnes spadne: trend čte `glucose_readings` DVAKRÁT nad stejnými
    12 měsíci (arbitráž + hodnoty)."""
    pt = await _synteticka_historie(db, test_user.id, 3)
    dotazy = []

    def _pocitadlo(_orig):
        async def _f(stmt, *a, **kw):
            if "glucose_readings" in str(stmt):
                dotazy.append(str(stmt))
            return await _orig(stmt, *a, **kw)
        return _f

    # `execute` i `stream` (trend čte po dávkách)
    monkeypatch.setattr(db, "execute", _pocitadlo(db.execute))
    monkeypatch.setattr(db, "stream", _pocitadlo(db.stream))
    await er.get_historical_trend(test_user.id, db, pt)
    assert len(dotazy) == 1, f"{len(dotazy)} dotazy na glykémie v trendu"


async def test_r01_arbitraz_bezi_mimo_event_loop(db, test_user, monkeypatch):
    """⭐ Dnes spadne: `_resolve_cgm_sources` (segmentace, ~0,5 s u 12 měsíců)
    i výběr řádků trendu běží přímo na event loopu, ne přes `run_cpu`."""
    pt = await _synteticka_historie(db, test_user.id, 5)
    volano = []
    _orig = er._cpu

    async def _zaznam(func, *a, **kw):
        volano.append(getattr(func, "__name__", str(func)))
        return await _orig(func, *a, **kw)

    monkeypatch.setattr(er, "_cpu", _zaznam)
    months = er._calendar_month_windows(pt, 12)
    await er._load_cgm_sources(db, test_user.id, months[0][0], months[-1][1])
    assert "_resolve_cgm_sources" in volano
    volano.clear()
    await er.get_historical_trend(test_user.id, db, pt)
    assert "_trend_cgm_from_one_query" in volano


async def test_r01_kontext_hlavniho_reportu_se_vrati(db, test_user):
    """Po trendu platí zase arbitráž HLAVNÍHO reportu (jako `_cgm_sources_for_window`)."""
    pt = await _synteticka_historie(db, test_user.id, 9)
    pf = pt - timedelta(days=14)
    await er._apply_cgm_sources(db, test_user.id, pf, pt, where="test")
    seg_before, prim_before = er._cgm_segments_var.get(), er._cgm_primary_var.get()
    await er.get_historical_trend(test_user.id, db, pt)
    assert er._cgm_segments_var.get() is seg_before
    assert er._cgm_primary_var.get() is prim_before


def test_r01_vyber_radku_odpovida_sql_predikatu():
    """Čistá funkce: tatáž rozhodnutí jako `_cgm_source_predicate` +
    `cgm_quality_clause` (half-open segmenty, fallback na primary / vše)."""
    from types import SimpleNamespace as NS
    t0 = datetime(2026, 5, 1, tzinfo=UTC)
    h = lambda k: t0 + timedelta(hours=k)  # noqa: E731
    rows = [NS(source=s, timestamp=h(k), value=5.0, quality_flag=f)
            for k, s, f in [(0, "a", None), (0, "b", None), (5, "a", None),
                            (5, "b", None), (6, "b", "frozen"), (7, "a", None),
                            (7, "b", "trend_unreliable")]]
    seg = er._CgmSegment
    segs = [seg(None, h(5), "a", 0, None), seg(h(5), None, "b", 0, None)]
    got = [(r.source, r.timestamp) for r in er._cgm_rows_for_sources(rows, "a", segs)]
    assert got == [("a", h(0)), ("b", h(5)), ("b", h(7))]
    one = [(r.source, r.timestamp) for r in er._cgm_rows_for_sources(rows, "x", [segs[0]])]
    assert one == [("a", h(0)), ("a", h(5)), ("a", h(7))]
    assert [r.source for r in er._cgm_rows_for_sources(rows, "b", [])] == ["b", "b", "b"]
    assert len(er._cgm_rows_for_sources(rows, None, [])) == 6

"""Vlna V3-A (realizace auditu 2026-09-23) — VÝPOČTY reportu pro lékaře.

⭐ Každý test tady „DNES SPADNE → PO OPRAVĚ PROJDE" (DK7, METODIKA):
ověřeno puštěním proti původnímu ``routers/export_report.py`` (viz záznam
``docs/audit-realizace-2026-09-25/vlny/zaznamy/V3-A.md``).

Nálezy: C07 (GRI z mezinárodních pásem), C11 (hypo do konce dat),
C12 (epizody v blocích dne nad celou řadou), R01 (arbitráž CGM pro trend
a předchozí období), R02 (kalendářní měsíce trendu), R03 (brána pokrytí
Wellness skóre ≥ 70 %), R04 (spánek ↔ ráno téhož dne, kroky po lokálních
dnech), R05 (rescue: od podání k zotavení, bez optima), R06 (kruhový
typický čas bazálu), R07 („burnout" pryč, dny s dávkou z pera), R08 (AGP
z období reportu), R09 (srovnání s minulým obdobím v týchž mezích),
R10 (Q18 B2: TIR cíl 70 % i nad 65), R17/R18 (úspěšnost vyhodnocených jídel,
None = nevyhodnoceno), C13 (srovnání jídel jen s pokrytím).

⛔ Report popisuje data — žádná změna výpočtu dávky ani alarmů.
Testy s ``db`` jedou proti skutečné PostgreSQL (``scripts/dev-sandbox-postgres.sh``).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import insert

from models.bolus_suggestion import BolusSuggestion
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.meal_event import MealEvent
from models.meal_protocol import MealProtocol
from models.meal_response import MealResponse
from models.user_profile import UserProfile
from routers import export_report as er

UTC = timezone.utc


# ─── pomocníci ───────────────────────────────────────────────────────────────

def _r(ts: datetime, value: float) -> SimpleNamespace:
    return SimpleNamespace(timestamp=ts, value=value)


def _local(y, m, d, hh=0, mm=0) -> datetime:
    """Lokální (Praha) čas → aware datetime."""
    return datetime(y, m, d, hh, mm, tzinfo=er.REPORT_TZ)


def _today_local_midnight() -> datetime:
    return datetime.now(er.REPORT_TZ).replace(hour=0, minute=0, second=0, microsecond=0)


def _period(days: int):
    """(period_from, period_to) přesně jako jádro reportu (UTC instanty)."""
    today = _today_local_midnight()
    return er.prague_period_start(today, days), today.astimezone(UTC)


async def _add_cgm(db, user_id: int, points, *, source="dexcom_share", key="c"):
    """Hromadné vložení CGM [(ts, value)]."""
    rows = [dict(user_id=user_id, value=float(v), timestamp=ts, source=source,
                 is_calibration=False, is_deleted=False,
                 idempotency_key=f"v3a-{key}-{i}")
            for i, (ts, v) in enumerate(points)]
    if rows:
        await db.execute(insert(GlucoseReading), rows)
    await db.flush()


def _series(start: datetime, end: datetime, value, step_min=5):
    """[(ts, value)] v [start, end) po step_min; value = číslo nebo funkce(i)."""
    out, ts, i = [], start, 0
    while ts < end:
        out.append((ts, value(i) if callable(value) else value))
        ts += timedelta(minutes=step_min)
        i += 1
    return out


@pytest.fixture(autouse=True)
def _cisty_kontext_cgm():
    """Contextvary arbitráže jsou modulové — každý test začíná čistý."""
    er._cgm_primary_var.set(None)
    er._cgm_segments_var.set(None)
    er._report_tz_var.set(er.REPORT_TZ)
    yield
    er._cgm_primary_var.set(None)
    er._cgm_segments_var.set(None)


# ═════════════════════════════════════════════════════════════════════════════
# C07 — GRI z mezinárodních pásem (osobní cíl jen pro TIR)
# ═════════════════════════════════════════════════════════════════════════════

async def test_c07_gri_nezavisi_na_osobnim_hornim_cili(db, test_user):
    """150× 12,0 mmol/L včera. GRI (Klonoff) má „high" = 10–13,9 NATVRDO ⇒
    100 % času v pásmu high ⇒ GRI = 0,8 × 100 = 80 — při cíli 3,9–10 i 3,9–13.
    Dřív s cílem do 13,0: tar1 = 0 % ⇒ GRI 0 („zelená") nad TÝMIŽ daty."""
    y = _today_local_midnight() - timedelta(days=1)
    await _add_cgm(db, test_user.id,
                   _series(y.astimezone(UTC), (y + timedelta(hours=12, minutes=30)).astimezone(UTC), 12.0),
                   key="c07")
    prof = UserProfile(user_id=test_user.id, target_low=3.9, target_high=13.0)
    db.add(prof)
    await db.flush()
    d13 = await er.build_report_data(test_user, 14, db)
    prof.target_high = 10.0
    await db.flush()
    d10 = await er.build_report_data(test_user, 14, db)

    assert d10.cgm.gri == 80.0
    assert d13.cgm.gri == d10.cgm.gri, "GRI se měnilo s osobním cílem"
    # osobní cíl dál platí pro TIR/TAR ukazatele
    assert d13.cgm.tir_percent == 100.0 and d10.cgm.tir_percent == 0.0


# ═════════════════════════════════════════════════════════════════════════════
# C11 — hypo trvající do konce dat se započte (s příznakem)
# ═════════════════════════════════════════════════════════════════════════════

def test_c11_hypo_do_konce_dat_je_epizoda_s_priznakem():
    t0 = datetime(2026, 9, 20, 21, 0, tzinfo=UTC)
    rows = [_r(t0 + timedelta(minutes=5 * i), 6.0) for i in range(6)]
    # 5 hodnot 3,2 za 20 min na KONCI řady (typicky přes půlnoc = konec období)
    rows += [_r(t0 + timedelta(minutes=30 + 5 * i), 3.2) for i in range(5)]
    events = er.detect_hypo_events(rows)
    assert len(events) == 1
    # B20.1 (2. 10. 2026): trvání z času (váhy B21.1) — poslední čtení řady
    # zastupuje ještě 7,5 min ⇒ 2,5 + 3 × 5 + 10 = 30 (dřív 20 = 1. → 5. čtení).
    assert events[0]["duration_min"] == 30
    assert events[0]["ongoing_at_data_end"] is True
    assert events[0]["konec_pozorovan"] is False


def test_c11_uzavrena_epizoda_ma_priznak_false_a_kratky_konec_neni_epizoda():
    t0 = datetime(2026, 9, 20, 21, 0, tzinfo=UTC)
    rows = [_r(t0 + timedelta(minutes=5 * i), 3.4) for i in range(5)]
    rows.append(_r(t0 + timedelta(minutes=25), 5.0))
    rows.append(_r(t0 + timedelta(minutes=30), 3.5))   # jediné nízké čtení na konci
    events = er.detect_hypo_events(rows)
    assert len(events) == 1
    # B20.1 (2. 10. 2026): ZMĚNA — 5 min nad 3,9 epizodu NEUKONČÍ (konec až po
    # 15 min souvisle ≥ 3,9) ⇒ čtení 3,5 na konci patří do TÉŽE epizody a data
    # skončila uvnitř ní (dřív: epizoda ukončena prvním 5,0 ⇒ příznak False).
    assert events[0]["ongoing_at_data_end"] is True
    assert events[0]["konec_pozorovan"] is False
    # Uzavřená epizoda (potvrzený konec) má příznak False:
    rows2 = [_r(t0 + timedelta(minutes=5 * i), 3.4) for i in range(5)]
    rows2 += [_r(t0 + timedelta(minutes=25 + 5 * i), 5.0) for i in range(4)]
    ev2 = er.detect_hypo_events(rows2)
    assert len(ev2) == 1
    assert ev2[0]["ongoing_at_data_end"] is False
    assert ev2[0]["konec_pozorovan"] is True


# ═════════════════════════════════════════════════════════════════════════════
# C12 — epizody v blocích denní doby nad CELOU řadou
# ═════════════════════════════════════════════════════════════════════════════

def _den_bez_rana(d: date, value=6.0):
    """Čtení 12:00–06:00 dalšího dne lokálně (blok „Ráno" 06–12 vynechán)."""
    start = _local(d.year, d.month, d.day, 12, 0)
    return [_r(ts, value) for ts, _v in _series(start, start + timedelta(hours=18), value)]


def test_c12_tri_osamocene_nizke_hodnoty_ze_tri_dnu_nejsou_epizoda():
    """Jedna nízká hodnota v 7:00 ve 3 dnech → 0 epizod (dřív 1: tři řádky
    bloku „Ráno" ze tří dnů šly v seznamu za sebou)."""
    rows = []
    for k in range(3):
        d = date(2026, 9, 10 + k)
        rows.append(_r(_local(d.year, d.month, d.day, 7, 0), 3.2))
        rows += _den_bez_rana(d)
    rows.sort(key=lambda r: r.timestamp)
    blocks = {b["label"]: b for b in er._calc_hypo_risk_blocks(rows, days=3)}
    # B20.1 (2. 10. 2026) dávala 3 (osamocené čtení mezi výpadky = 15 min).
    # 🟡 R5 (OPR-2, 3. 10. 2026; změna existujícího testu k potvrzení):
    # osamocené čtení zastupuje ½ typického odstupu na každou stranu (< 15 min)
    # ⇒ 0 epizod = původní záměr C12 (docstring) i runbooku R5.
    assert blocks["Ráno"]["hypo_count"] == 0
    assert blocks["Ráno"]["n"] == 3


def test_c12_skutecna_ranni_hypo_se_pocita_v_bloku_zacatku():
    d = date(2026, 9, 10)
    rows = [_r(_local(2026, 9, 10, 7, 0) + timedelta(minutes=5 * i), 3.3) for i in range(5)]
    rows.append(_r(_local(2026, 9, 10, 7, 25), 5.5))
    rows += _den_bez_rana(d)
    rows.sort(key=lambda r: r.timestamp)
    blocks = {b["label"]: b for b in er._calc_hypo_risk_blocks(rows, days=1)}
    assert blocks["Ráno"]["hypo_count"] == 1
    assert blocks["Noc"]["hypo_count"] == 0


def test_c12_tar_vysoke_hodnoty_z_ruznych_dnu_se_neslepi():
    """Jedna vysoká hodnota v 7:00 v 6 dnech ⇒ 0 TAR epizod (dřív 1)."""
    rows = []
    for k in range(6):
        d = date(2026, 9, 10 + k)
        rows.append(_r(_local(d.year, d.month, d.day, 7, 0), 14.0))
        rows += _den_bez_rana(d)
    rows.sort(key=lambda r: r.timestamp)
    blocks = {b["label"]: b for b in er._calc_tar_risk_blocks(rows, tir_high=10.0)}
    assert blocks["Ráno"]["tar_episode_count"] == 0


# ═════════════════════════════════════════════════════════════════════════════
# R06 — typický čas bazálu po kruhu
# ═════════════════════════════════════════════════════════════════════════════

def _bazal(times_hm: list) -> list:
    out = []
    for k, (hh, mm) in enumerate(times_hm):
        d = date(2026, 9, 1) + timedelta(days=k)
        out.append(SimpleNamespace(timestamp=_local(d.year, d.month, d.day, hh, mm)
                                   .astimezone(UTC), amount=10.0))
    return out


def test_r06_bazal_kolem_pulnoci_je_typicky_ve_00():
    """10 dávek střídavě 23:55 / 00:05 ⇒ typicky 00:00, rozptyl ≤ 0,2 h.
    Dřív lineární medián ⇒ „ve 12:00, nepravidelně ±12 h"."""
    doses = _bazal([(23, 55) if k % 2 == 0 else (0, 5) for k in range(10)])
    out = er._basal_nocturnal_insight(doses, [], er.to_local)
    assert out["has_basal"] is True
    assert out["med_hour"] == 0
    assert out["spread_h"] <= 0.2


def test_r06_dve_skupiny_08_a_20_nemaji_typicky_cas():
    doses = _bazal([(8, 0) if k % 2 == 0 else (20, 0) for k in range(10)])
    out = er._basal_nocturnal_insight(doses, [], er.to_local)
    assert out["med_hour"] is None
    assert out["typical_time"] is False
    assert out["time_clusters"] == [8, 20]
    # karta vzorců: vyjmenuje časy, ⛔ nevymýšlí „14:00"
    cards = er._detect_patterns({"basal_nocturnal": {**out, "noc_tbr": 6.0}})
    txt = " ".join(c.get("text", "") for c in cards)
    assert "08:00 / 20:00" in txt
    assert "14:00" not in txt and "02:00" not in txt


# ═════════════════════════════════════════════════════════════════════════════
# R04 — spánek ↔ ráno TÉHOŽ dne; kroky ↔ CGM po LOKÁLNÍCH dnech
# ═════════════════════════════════════════════════════════════════════════════

async def test_r04_spanek_se_paruje_s_ranem_dne_probuzeni(db, test_user, monkeypatch):
    """Resolver klíčuje noc DNEM PROBUZENÍ. Ranní glykémie dne D = délka
    spánku noci končící v D (dokonalá kladná závislost) ⇒ r = +1.
    Dřív `+1 den` ⇒ párovalo se s ránem D+1 ⇒ r ≈ −1."""
    base = date(2026, 9, 5)
    sleeps = [5, 9, 5, 9, 5, 9, 5]
    merged = {base + timedelta(days=k): {"duration": h * 3600} for k, h in enumerate(sleeps)}

    async def _fake(*_a, **_kw):
        return merged

    monkeypatch.setattr(er, "_resolved_sleep_by_date", _fake)
    pts = []
    for k in range(len(sleeps) + 1):
        d = base + timedelta(days=k)
        v = float(sleeps[k]) if k < len(sleeps) else 7.0
        pts += [(_local(d.year, d.month, d.day, 7, 0).astimezone(UTC) + timedelta(minutes=5 * i), v)
                for i in range(6)]
    await _add_cgm(db, test_user.id, pts, key="r04s")
    out = await er.calc_sleep_cgm_corr(test_user.id, db,
                                       _local(2026, 9, 5).astimezone(UTC), date(2026, 9, 12))
    assert out["available"] is True
    assert out["r"] > 0.9
    assert out["pairs"][0]["date"] == "2026-09-05"
    assert out["pairs"][0]["morning_cgm"] == 5.0


async def test_r04_kroky_se_paruji_s_cgm_lokalniho_dne(db, test_user, monkeypatch):
    """00:30 lokálně (= 22:30 UTC předchozího dne v létě) patří k LOKÁLNÍMU dni.
    Ruční měření se do průměru nesmí dostat (CGM_SENSOR_ONLY)."""
    days = [date(2026, 9, 10) + timedelta(days=k) for k in range(5)]
    steps = {d: SimpleNamespace(value=1000 * (k + 1), source="garmin")
             for k, d in enumerate(days)}

    async def _fake_resolve(*_a, **_kw):
        return steps

    monkeypatch.setattr(er._wear_prio, "resolve_daily", _fake_resolve)
    monkeypatch.setattr(er._wear_prio, "primary_source", lambda _r: "garmin")
    pts = []
    for k, d in enumerate(days):
        pts.append((_local(d.year, d.month, d.day, 0, 30).astimezone(UTC), 10.0 + k))
        pts.append((_local(d.year, d.month, d.day, 12, 0).astimezone(UTC), 6.0))
    await _add_cgm(db, test_user.id, pts, key="r04a")
    await _add_cgm(db, test_user.id,
                   [(_local(d.year, d.month, d.day, 13, 0).astimezone(UTC), 25.0) for d in days],
                   source="manual", key="r04m")
    out = await er.calculate_activity_cgm(test_user.id, db, _local(2026, 9, 10).astimezone(UTC))
    by_date = {p["date"]: p["avg_cgm"] for p in out["pairs"]}
    for k, d in enumerate(days):
        assert by_date[str(d)] == round((10.0 + k + 6.0) / 2, 2), (d, by_date)


# ═════════════════════════════════════════════════════════════════════════════
# R02 — kalendářní měsíce trendu (v zóně pacienta)
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("period_to_local,last", [
    (_local(2026, 3, 1), (2026, 2)),       # 1. 3. ⇒ poslední únor (dřív únor chyběl)
    (_local(2026, 1, 31), (2026, 1)),
    (_local(2028, 3, 1), (2028, 2)),       # přestupný rok
    (_local(2026, 3, 30), (2026, 3)),      # po přechodu na letní čas
    (_local(2026, 10, 26), (2026, 10)),    # po přechodu na zimní čas
])
def test_r02_dvanact_ruznych_kalendarnich_mesicu(period_to_local, last):
    wins = er._calendar_month_windows(period_to_local.astimezone(UTC), 12)
    ym = [(w[3], w[4]) for w in wins]
    assert len(set(ym)) == 12
    assert ym[-1] == last
    # po sobě jdoucí, half-open a navazující
    for a, b in zip(wins, wins[1:]):
        assert a[1] == b[0]
    for start, _end, _days, yy, mm in wins:
        loc = start.astimezone(er.REPORT_TZ)
        assert (loc.year, loc.month, loc.day, loc.hour, loc.minute) == (yy, mm, 1, 0, 0)
    assert wins[-1][1] <= period_to_local.astimezone(UTC)


async def test_r02_trend_nema_mesic_dvakrat_ani_nevynecha(db, test_user):
    """period_to = 1. 3. 2026 00:00 Praha (= 28. 2. 23:00 UTC): dřív
    [..., '2025-12', '2025-12', '2026-01', '2026-03'] — únor chyběl."""
    out = await er.get_historical_trend(test_user.id, db, _local(2026, 3, 1).astimezone(UTC))
    months = [m["month"] for m in out["monthly"]]
    assert months == [f"{y}-{m:02d}" for y, m in
                      [(2025, 3 + i) if 3 + i <= 12 else (2026, 3 + i - 12) for i in range(12)]]
    assert months[-1] == "2026-02"
    assert out["monthly"][-1]["month_label"] == "2/26"


# ═════════════════════════════════════════════════════════════════════════════
# R01 — arbitráž CGM zdrojů pro VLASTNÍ okno trendu a předchozího období
# ═════════════════════════════════════════════════════════════════════════════

async def test_r01_trend_po_prechodu_libre_dexcom_vidi_stare_libre_mesice(db, test_user):
    today = _today_local_midnight()
    pf, pt = _period(14)
    # Libre: 2 celé dny ve dvou starých měsících (4 a 3 měsíce zpět), Dexcom: posledních 10 dní
    libre = []
    for back in (120, 90):
        d0 = (today - timedelta(days=back)).astimezone(UTC)
        libre += _series(d0, d0 + timedelta(days=1), 6.0)
    await _add_cgm(db, test_user.id, libre, source="libre_api", key="r01l")
    await _add_cgm(db, test_user.id,
                   _series((today - timedelta(days=10)).astimezone(UTC), pt, 7.0),
                   source="dexcom_share", key="r01d")
    # kontext HLAVNÍHO reportu (v okně jen Dexcom) — jako v jádru
    await er._apply_cgm_sources(db, test_user.id, pf, pt, where="test")
    seg_before = er._cgm_segments_var.get()
    trend = await er.get_historical_trend(test_user.id, db, pt)
    libre_months = {(today - timedelta(days=b)).astimezone(er.REPORT_TZ).strftime("%Y-%m")
                    for b in (120, 90)}
    got = {m["month"]: m["has_data"] for m in trend["monthly"]}
    for m in libre_months:
        assert got[m] is True, f"Libre měsíc {m} vypadá jako „bez dat“: {got}"
    # kontext hlavního reportu je po trendu vrácený
    assert er._cgm_segments_var.get() is seg_before


async def test_r01_predchozi_obdobi_z_libre_je_dostupne(db, test_user):
    pf, pt = _period(7)
    prev_from = er.prague_period_start(er.to_local(pf), 7)
    await _add_cgm(db, test_user.id, _series(prev_from, pf, 6.0),
                   source="libre_api", key="r01pl")
    await _add_cgm(db, test_user.id, _series(pf, pt, 7.0),
                   source="dexcom_share", key="r01pd")
    await er._apply_cgm_sources(db, test_user.id, pf, pt, where="test")
    prev = await er._compute_prev_period_diff(test_user.id, db, pf, 7)
    assert prev["available"] is True, prev
    assert prev["avg_cgm"] == 6.0


# ═════════════════════════════════════════════════════════════════════════════
# R09 — předchozí období ve STEJNÝCH mezích jako headline
# ═════════════════════════════════════════════════════════════════════════════

async def test_r09_stejna_data_v_obou_obdobich_davaji_stejna_cisla(db, test_user):
    """Cíl 3,8–7,8, v obou obdobích TÁŽ řada (10 % hodnot < 3,0).
    Dřív: minulé období TIR 3,9–10 a tbr1 jen 3,0–3,9 ⇒ „TIR ⬇" a „TBR ⬇"."""
    pattern = [2.8, 5.0, 6.0, 7.0, 8.5, 9.0, 11.0, 6.5, 5.5, 4.0]
    pf, pt = _period(7)
    prev_from = er.prague_period_start(er.to_local(pf), 7)
    await _add_cgm(db, test_user.id,
                   _series(prev_from, pf, lambda i: pattern[i % 10]), key="r09p")
    await _add_cgm(db, test_user.id,
                   _series(pf, pt, lambda i: pattern[i % 10]), key="r09c")
    db.add(UserProfile(user_id=test_user.id, target_low=3.8, target_high=7.8))
    await db.flush()
    data = await er.build_report_data(test_user, 7, db, include_trend=True)
    prev = data.advanced["prev_period_diff"]
    assert prev["available"] is True, prev
    assert prev["tir_pct"] == data.cgm.tir_percent
    assert prev["tbr1_pct"] == data.cgm.tbr1_percent
    assert prev["tir_scale"]["kind"] == "personal"


# ═════════════════════════════════════════════════════════════════════════════
# R08 — AGP z období reportu
# ═════════════════════════════════════════════════════════════════════════════

async def test_r08_agp_s_obdobim_reportu_neobsahuje_dnesek(db, test_user):
    pf, pt = _period(7)
    await _add_cgm(db, test_user.id, _series(pf, pt, 6.0), key="r08in")
    # dnešek (rozběhnutý den) + den PŘED obdobím — obojí 15,0
    now = datetime.now(UTC)
    await _add_cgm(db, test_user.id, _series(pt, now, 15.0), key="r08today")
    await _add_cgm(db, test_user.id, _series(pf - timedelta(days=1), pf, 15.0), key="r08before")
    points = await er.get_agp_data_internal(test_user.id, 7, db,
                                            period_from=pf, period_to=pt)
    assert points
    assert max(p["p95"] for p in points) == 6.0
    with pytest.raises(ValueError):
        await er.get_agp_data_internal(test_user.id, 7, db, period_from=pf)


# ═════════════════════════════════════════════════════════════════════════════
# R10 — Q18 B2: cíl TIR 70 % i nad 65 let; hypo < 1 % zůstává
# ═════════════════════════════════════════════════════════════════════════════

async def test_r10_senior_67_let_cil_tir_70_hypo_pod_1(db, test_user):
    today = date.today()
    db.add(UserProfile(user_id=test_user.id,
                       birth_date=date(today.year - 67, 1, 1)))
    await db.flush()
    data = await er.build_report_data(test_user, 14, db)
    up = data.advanced["user_profile"]
    assert up["tir_goal"] == 70
    assert up["tbr_goal"] == "<1%"
    assert up["age_group"] == "senior"


# ═════════════════════════════════════════════════════════════════════════════
# R03 — Wellness skóre jen při pokrytí ≥ 70 % (práh dnů podle délky)
# ═════════════════════════════════════════════════════════════════════════════

def _wellness(**kw):
    base = dict(tir=90.0, period_days=7, hypo_events=[], oura_readiness=None,
                oura_sleep_score=None, oura_hrv_trend=None, cgm_readings=500,
                oura_state="not_used", measured_days=7)
    base.update(kw)
    return er._calc_gbite_wellness(**base)


def test_r03_sedmidenni_report_s_pokrytim_40_je_unavailable():
    w = _wellness(coverage_pct=40.0)
    assert w["unavailable"] is True and w["score"] == 0
    assert w["unavailable_reason"] == "low_coverage"
    assert w["coverage"]["min_coverage_pct"] == 70.0
    assert w["coverage"]["min_measured_days"] == 5


def test_r03_pokryti_95_beze_zmeny_a_bez_pokryti_jako_23_9():
    ref = _wellness()                      # bez pokrytí = chování 23. 9.
    ok = _wellness(coverage_pct=95.0)
    assert ok["score"] == ref["score"] > 0
    assert not ok.get("unavailable")
    assert er.wellness_min_measured_days(14) == 10
    assert er.wellness_min_measured_days(30) == 21
    # málo změřených dnů i při vysokém pokrytí dnů s daty ⇒ nevydat
    assert _wellness(coverage_pct=95.0, period_days=30, measured_days=20)["unavailable"] is True


async def test_r03_report_14_cteni_za_14_dni_nevyda_skore(db, test_user):
    """1 čtení denně 14 dní (pokrytí ~0,3 %) ⇒ skóre se NEVYDÁ.
    Dřív „100/100 — 14 z 14 dnů bez hypo"."""
    today = _today_local_midnight()
    pts = [((today - timedelta(days=k, hours=-12)).astimezone(UTC), 6.0) for k in range(1, 15)]
    await _add_cgm(db, test_user.id, pts, key="r03")
    data = await er.build_report_data(test_user, 14, db)
    w = data.advanced["gbite_wellness"]
    assert w["unavailable"] is True and w["score"] == 0
    assert w["unavailable_reason"] == "low_coverage"


# ═════════════════════════════════════════════════════════════════════════════
# R05 — rescue: od podání k zotavení, bez „optima"
# ═════════════════════════════════════════════════════════════════════════════

def _hypo_rescue(delta, rec_from_nadir, nadir_off, grams):
    # 🟡 D1-1 (3. 10. 2026; změna existujícího testu): R05 čte jen
    # `zotaveni_min` (B20.6, od ZAČÁTKU epizody do potvrzeného konce) ⇒
    # zotavení od začátku = nadir_off + rec_from_nadir; od podání =
    # zotaveni_min − delta. Hodnoty i očekávání testu beze změny (tentýž
    # okamžik zotavení, jen jedna definice); stará `recovery_time_min` v datech.
    return {"has_rescue": True, "rescue_delta_min": delta,
            "recovery_time_min": rec_from_nadir, "nadir_offset_min": nadir_off,
            "zotaveni_min": nadir_off + rec_from_nadir,
            "rescue_amount_raw": grams / 5, "rescue_unit_type": "kostky",
            "rescue_grams": grams, "rescue_carb_type": "sucrose", "nadir": 3.1}


def test_r05_od_podani_k_zotaveni_spolecna_kotva_a_bez_optima():
    """nadir +20, podání +25, zotavení +45 (= nadir + 25) ⇒ 20 min.
    Dřív `recovery − delta` = 25 − 25 = 0 min („nejlepší zotavení 0 min")."""
    out = er._compute_rescue_efficacy([
        _hypo_rescue(25, 25, 20, 15.0),   # ⇒ 20 min
        _hypo_rescue(10, 30, 5, 10.0),    # ⇒ 25 min
        _hypo_rescue(5, 20, 10, 20.0),    # ⇒ 25 min
        _hypo_rescue(30, 10, 10, 5.0),    # podání +30 PO zotavení +20 ⇒ vyřadit
    ])
    ys = [p["recovery_from_rescue_min"] for p in out["scatter"]]
    assert ys == [20, 25, 25]
    assert out["excluded_after_recovery"] == 1
    assert out["optimal_recovery"] is None and out["optimal_amount"] is None
    assert out["recovery_basis"] == "rescue_to_recovery"


def test_r05_recovery_times_nesou_offset_nadiru():
    t0 = datetime(2026, 9, 20, 10, 0, tzinfo=UTC)
    vals = [3.6, 3.4, 3.1, 3.3, 3.7, 4.2, 4.5]
    rows = [_r(t0 + timedelta(minutes=5 * i), v) for i, v in enumerate(vals)]
    ev = [{"start": t0.isoformat(), "duration_min": 20}]
    er._add_recovery_times(ev, rows)
    assert ev[0]["nadir_offset_min"] == 10.0
    assert ev[0]["recovery_time_min"] == 20


# ═════════════════════════════════════════════════════════════════════════════
# R07 — „riziko burnoutu" pryč; dny se zaznamenanou dávkou z pera
# ═════════════════════════════════════════════════════════════════════════════

async def test_r07_bez_burnoutu_nove_klice_alias_a_lokalni_dny(db, test_user):
    pf, pt = _period(7)
    # dávka z pera 00:30 LOKÁLNĚ prvního dne období
    db.add(InsulinDose(user_id=test_user.id, amount=4.0, insulin_type="rapid",
                       insulin_name="Fiasp", timestamp=pf + timedelta(minutes=30),
                       source="novopen6", idempotency_key="v3a-r07-1",
                       is_deleted=False, is_prime=False))
    await db.flush()
    data = await er.build_report_data(test_user, 7, db)
    eng = data.advanced["engagement_stats"]
    # ⭐ P4 / V3-6 (⚖️ O154 — alias přežil jednu nasazenou verzi, B2): klíč
    # `burnout_risk` (dřív None) i NFC aliasy jsou pryč.
    assert "burnout_risk" not in eng
    assert eng["days_with_recorded_pen_dose"] == 1
    assert eng["days_without_recorded_pen_dose"] == 6
    assert eng["days_with_recorded_pen_dose"] + eng["days_without_recorded_pen_dose"] == 7
    # aliasy starých klíčů (1 verze) — ⭐ P4 / V3-6: po B2 odstraněny
    assert "days_with_zero_nfc" not in eng
    assert "avg_nfc_scans_per_day" not in eng


# ═════════════════════════════════════════════════════════════════════════════
# R17 / R18 — úspěšnost VYHODNOCENÝCH jídel v období; None = nevyhodnoceno
# ═════════════════════════════════════════════════════════════════════════════

def _protokol(uid, ts, success):
    return MealProtocol(user_id=uid, outcome_evaluated=True, success=success,
                        created_at=ts, updated_at=ts)


async def test_r18_jen_nelze_posoudit_je_nevyhodnoceno_ne_0(db, test_user):
    pf, pt = _period(14)
    y = pt - timedelta(hours=12)
    await _add_cgm(db, test_user.id, _series(y - timedelta(hours=3), y, 6.0), key="r18a")
    db.add(BolusSuggestion(user_id=test_user.id, suggested_dose=3.0, created_at=y))
    for k in range(3):
        db.add(_protokol(test_user.id, y - timedelta(hours=k), None))  # nelze posoudit
    await db.flush()
    data = await er.build_report_data(test_user, 14, db)
    ba = data.advanced["bolus_assistant"]
    # ⭐ P4 / V3-6: alias `success_rate_pct` pryč ⇒ jen nový klíč.
    assert "success_rate_pct" not in ba, ba
    assert ba["meal_success_rate_pct"] is None
    assert ba["meals_not_assessable"] == 3 and ba["meals_evaluated"] == 0


async def test_r18_jmenovatel_jen_vyhodnocena_a_jen_obdobi(db, test_user):
    """2 úspěch + 1 neúspěch + 2 nelze posoudit v období + 1 úspěch DNES
    (mimo období) ⇒ 2/3 = 66,7 %. Dřív 3/6 = 50 % (dnešek i nelze posoudit)."""
    pf, pt = _period(14)
    y = pt - timedelta(hours=12)
    await _add_cgm(db, test_user.id, _series(y - timedelta(hours=3), y, 6.0), key="r18b")
    for k, s in enumerate([True, True, False, None, None]):
        db.add(_protokol(test_user.id, y - timedelta(hours=k), s))
    db.add(_protokol(test_user.id, pt + timedelta(minutes=10), True))
    await db.flush()
    data = await er.build_report_data(test_user, 14, db)
    ba = data.advanced["bolus_assistant"]
    assert ba["meal_success_rate_pct"] == 66.7, ba  # ⭐ P4 / V3-6: alias pryč
    assert ba["meal_success_scope"] == "evaluated_meals_in_period"
    assert (ba["meals_evaluated"], ba["meals_successful"], ba["meals_not_assessable"]) == (3, 2, 2)


# ═════════════════════════════════════════════════════════════════════════════
# C13 (export část) — do srovnání jídel jen okna s pokrytím ≥ 70 %
# ═════════════════════════════════════════════════════════════════════════════

async def test_c13_srovnani_jidel_jen_s_pokrytim(db, test_user):
    ref = _today_local_midnight().astimezone(UTC)
    n = 0
    for name, cov, auc in (("Kaše", 95.0, 300.0), ("Pizza", 30.0, 50.0)):
        for k in range(2):
            n += 1
            me = MealEvent(user_id=test_user.id, meal_name_snapshot=name,
                           idempotency_key=f"v3a-c13-{n}",
                           timestamp=ref - timedelta(days=2 + k, hours=5),
                           portion_value=1.0, portion_unit="porce")
            db.add(me)
            await db.flush()
            db.add(MealResponse(user_id=test_user.id, meal_event_id=me.id,
                                auc_value=auc, peak_value=9.0,
                                cgm_coverage_pct=cov, is_clean=True))
    await db.flush()
    agg = await er._calc_meal_aggregates(test_user.id, db, ref)
    assert [a["meal_name"] for a in agg] == ["Kaše"]

"""⭐ B20.3 (3. 10. 2026, runbook B20.3, M-108): vzorec „večerní bolus → hypo".

Co se mění (jen report / server; notifikace id 22 ⛔ beze změny):
* rozdíl dávka → hypo z ČASOVÝCH RAZÍTEK v minutách (dřív z celých hodin);
* hypo = epizody B20.1 v OBOU oknech B20.2 (pozdní večer 22:00–23:59 i noc
  00:00–05:59); výstup říká okno;
* limit párování = doba působení rychlého inzulinu z nastavení B7 (dřív
  pevně 180 min); bez nastavení výchozí v1 (6 h) a report to řekne (DK11).

Modely runbooku:
  | dávka | hypo        | dnes                         | nově                         |
  |-------|-------------|------------------------------|------------------------------|
  | 20:10 | od 22:40    | nespárováno                  | 150 min, „pozdní večer"      |
  | 21:05 | 00:55       | „180 min" (spárováno)        | 230 min, jen při limitu ≥ 230|

Každý test „dnes spadne → po opravě projde". Bez DB (čisté funkce +
`_build_html`). Časy jsou pražské letní (UTC+2).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from routers import export_report as er
import routers.report_html as rh
from services import iob_parametry
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

UTC = timezone.utc


def _lokalne(h: int, m: int, den: int = 15) -> datetime:
    """Pražský letní čas (CEST = UTC+2) jako UTC instant; den 15. 7. 2026."""
    return datetime(2026, 7, den, h, m, tzinfo=UTC) - timedelta(hours=2)


def _rada(od: datetime, do: datetime, nizko_od: datetime, nizko_do: datetime,
          nizko: float = 3.5, jinak: float = 6.0) -> list:
    """Dexcom po 5 min v [od, do]; hodnota ``nizko`` v [nizko_od, nizko_do]."""
    out = []
    t = od
    while t <= do:
        v = nizko if nizko_od <= t <= nizko_do else jinak
        out.append(SimpleNamespace(timestamp=t, value=v))
        t += timedelta(minutes=5)
    return out


def _davka(t: datetime, amount: float = 4.0, name: str = "NovoRapid", subtype=None):
    return SimpleNamespace(timestamp=t, amount=amount, insulin_name=name,
                           insulin_subtype=subtype, insulin_type="rapid")


def _hypa(nizko_od: datetime, nizko_do: datetime) -> list:
    """Epizody B20.1 (přes `detect_hypo_events`) z řady 18:00 (15. 7.) → 05:00 (16. 7.)."""
    rows = _rada(_lokalne(18, 0), _lokalne(5, 0, den=16), nizko_od, nizko_do)
    ev = er.detect_hypo_events(rows)
    assert len(ev) == 1
    return ev


_MIGRACE = iob_parametry.EfektivniIobParametry.z_tabulky(iob_parametry.PARAMETRY_PRED_B7)
_LOOP = iob_parametry.EfektivniIobParametry.z_tabulky(iob_parametry.SABLONA_V1)


# ═════════════════════════════════════════════════════════════════════════════
# Modely runbooku
# ═════════════════════════════════════════════════════════════════════════════

def test_model_davka_20_10_hypo_22_40_pozdni_vecer_150_min_2026_10_03():
    """Dnes spadne: hypo ve 22:40 je po B20.2 „pozdní večer", ne noc ⇒ vzorec
    ho neviděl (a před B20.2 dal 22 h − 20 h = 120 min místo 150)."""
    ev = _hypa(_lokalne(22, 40), _lokalne(23, 10))
    assert ev[0]["start_local"] == "22:40" and ev[0]["pozdni_vecer"] is True
    r = er._detect_evening_bolus_hypo_pattern(
        [], ev, [_davka(_lokalne(20, 10))], iob_params=_LOOP)
    assert r["pattern_count"] == 1
    occ = r["occurrences"][0]
    assert occ["minut_od_davky"] == 150
    assert occ["okno"] == "pozdni_vecer"
    assert occ["pres_pulnoc"] is False
    assert occ["bolus_time"] == "20:10" and occ["hypo_time"] == "22:40"
    assert r["per_day"]["2026-07-15"] == occ


def test_model_davka_21_05_hypo_00_55_230_min_podle_limitu_2026_10_03():
    """Dnes spadne: dřív „24 h − 21 h = 180 min" (spárováno pevným limitem
    180 min). Nově 230 min, okno „noc"; spáruje se jen při limitu ≥ 230 min."""
    ev = _hypa(_lokalne(0, 55, den=16), _lokalne(1, 30, den=16))
    davky = [_davka(_lokalne(21, 5))]
    # limit 6 h (šablona v1) ⇒ spárováno, 230 min, noc
    r = er._detect_evening_bolus_hypo_pattern([], ev, davky, iob_params=_LOOP)
    assert r["pattern_count"] == 1
    occ = r["occurrences"][0]
    assert occ["minut_od_davky"] == 230
    assert occ["okno"] == "noc"
    assert occ["limit_parovani_min"] == 360
    # limit přesně 230 min ⇒ ještě spárováno; 225 min ⇒ ne
    for dia, ocekavano in ((230, 1), (225, 0)):
        tab = {s: {"dia": dia, "peak": 55} for s in iob_parametry.SUBTYPY}
        par = iob_parametry.EfektivniIobParametry.z_tabulky(tab)
        assert er._detect_evening_bolus_hypo_pattern(
            [], ev, davky, iob_params=par)["pattern_count"] == ocekavano, dia


def test_vecerni_bolus_rozdil_v_minutach_2026_10_03():
    """Dnes spadne: rozdíl z celých hodin (`hour * 60`) ⇒ chyba až 59 min.
    Dávka 19:55, hypo 22:50 ⇒ 175 min (dřív 180); dávka 20:59, hypo 23:00
    ⇒ 121 min (dřív 180)."""
    ev = _hypa(_lokalne(22, 50), _lokalne(23, 20))
    r = er._detect_evening_bolus_hypo_pattern(
        [], ev, [_davka(_lokalne(19, 55))], iob_params=_LOOP)
    assert r["occurrences"][0]["minut_od_davky"] == 175
    ev2 = _hypa(_lokalne(23, 0), _lokalne(23, 30))
    r2 = er._detect_evening_bolus_hypo_pattern(
        [], ev2, [_davka(_lokalne(20, 59))], iob_params=_LOOP)
    assert r2["occurrences"][0]["minut_od_davky"] == 121


# ═════════════════════════════════════════════════════════════════════════════
# Limit párování = doba působení z nastavení B7
# ═════════════════════════════════════════════════════════════════════════════

def test_limit_parovani_z_nastaveni_b7_2026_10_03():
    """Dnes spadne: pevný limit 180 min. Dávka 20:00, hypo 01:30 (330 min):
    migrovaný uživatel (NovoRapid 5 h) ⇒ nespárováno; Loop šablona (6 h)
    ⇒ spárováno. Fiasp migrace = 4 h ⇒ dávka 20:00 → hypo 23:50 (230 min)
    spárováno, 00:30 (270 min) ne."""
    ev = _hypa(_lokalne(1, 30, den=16), _lokalne(2, 0, den=16))
    davky = [_davka(_lokalne(20, 0))]
    assert er._detect_evening_bolus_hypo_pattern(
        [], ev, davky, iob_params=_MIGRACE)["pattern_count"] == 0
    r = er._detect_evening_bolus_hypo_pattern([], ev, davky, iob_params=_LOOP)
    assert r["pattern_count"] == 1 and r["occurrences"][0]["minut_od_davky"] == 330
    assert r["limit_zdroj"] == er.LIMIT_B203_NASTAVENI
    # subtyp podle dávky (stejné pořadí jako IOB): Fiasp z názvu ⇒ 240 min
    fiasp = [_davka(_lokalne(20, 0), name="Fiasp")]
    assert er._limit_parovani_davky_min(fiasp[0], _MIGRACE) == 240
    ev_ok = _hypa(_lokalne(23, 50), _lokalne(0, 20, den=16))
    assert er._detect_evening_bolus_hypo_pattern(
        [], ev_ok, fiasp, iob_params=_MIGRACE)["pattern_count"] == 1
    ev_ne = _hypa(_lokalne(0, 30, den=16), _lokalne(1, 0, den=16))
    assert er._detect_evening_bolus_hypo_pattern(
        [], ev_ne, fiasp, iob_params=_MIGRACE)["pattern_count"] == 0
    # mapování pera má přednost před názvem
    assert er._limit_parovani_davky_min(
        _davka(_lokalne(20, 0), name="Pero A"), _MIGRACE, {"Pero A": "fiasp"}) == 240


def test_bez_parametru_vychozi_6_h_a_rekne_to_2026_10_03():
    """DK11: parametry nejsou k dispozici ⇒ výchozí v1 z B7.3 (6 h) a výstup
    to řekne (`limit_zdroj`), nic potichu. Načtení s chybou DB report neshodí."""
    ev = _hypa(_lokalne(22, 40), _lokalne(23, 10))
    r = er._detect_evening_bolus_hypo_pattern([], ev, [_davka(_lokalne(20, 10))])
    assert r["limit_zdroj"] == er.LIMIT_B203_VYCHOZI
    assert r["limit_parovani_min_od"] == r["limit_parovani_min_do"] == 360

    class _RozbitaDb:
        async def execute(self, *_a, **_k):
            raise RuntimeError("db pryc")

    par, pens, zdroj = asyncio.run(er._nacti_parametry_parovani_b203(_RozbitaDb(), 1))
    assert par is None and pens == {} and zdroj == er.LIMIT_B203_VYCHOZI


def test_hypo_ve_dne_se_nepocita_2026_10_03():
    """Hypo mimo obě noční okna (např. 21:30) do vzorce nepatří."""
    ev = _hypa(_lokalne(21, 30), _lokalne(22, 0))
    assert ev[0]["pozdni_vecer"] is False and ev[0]["nocturnal"] is False
    r = er._detect_evening_bolus_hypo_pattern(
        [], ev, [_davka(_lokalne(20, 0))], iob_params=_LOOP)
    assert r["pattern_count"] == 0


# ═════════════════════════════════════════════════════════════════════════════
# Report (cs + en)
# ═════════════════════════════════════════════════════════════════════════════

def _data(nbhp: dict):
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0}, "tir_std_pct": 70.0,
           "night_bolus_hypo_pattern": nbhp}
    return er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=70.0, tbr1_percent=4.0, tbr2_percent=0.5, tar1_percent=26.0,
            tar2_percent=3.0, below_target_percent=4.0, total_readings=4032,
            avg_glucose=7.5, sensor_active_percent=95.0, gmi_percent=6.6),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(period_days=14, valid_days=14, days_with_data=14),
        advanced=adv,
    )


def _dve_noci(iob_params=None) -> dict:
    """Dvě noci: 15. 7. dávka 20:10 → hypo 22:40 (pozdní večer),
    16. 7. dávka 21:05 → hypo 00:55 (noc)."""
    rows = (_rada(_lokalne(18, 0), _lokalne(5, 0, den=16),
                  _lokalne(22, 40), _lokalne(23, 10))
            + _rada(_lokalne(18, 0, den=16), _lokalne(5, 0, den=17),
                    _lokalne(0, 55, den=17), _lokalne(1, 30, den=17)))
    ev = er.detect_hypo_events(rows)
    davky = [_davka(_lokalne(20, 10)), _davka(_lokalne(21, 5, den=16))]
    return er._detect_evening_bolus_hypo_pattern([], ev, davky, iob_params=iob_params)


def _render(data, locale="cs") -> str:
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def test_report_rika_minuty_okno_a_limit_2026_10_03():
    """Dnes spadne: věta „predchazel nocni hypo do 3h" bez minut a bez okna."""
    nb = _dve_noci(_LOOP)
    assert nb["pattern_count"] == 2 and nb["warning"] is True
    h = _render(_data(nb))
    assert "předcházel noční hypo do 3h" not in h
    assert ("večerní bolus (18-22h) předcházel hypo v pozdním večeru nebo v noci, "
            "nejvýše o dobu působení rychlého inzulinu (6 h)") in h
    assert "hypo 22:40 (150 min, okno: pozdní večer)" in h
    assert "hypo 00:55 (230 min, okno: noc)" in h
    assert "nastavení nebylo k dispozici" not in h


def test_report_vychozi_limit_je_videt_cs_en_2026_10_03():
    nb = _dve_noci(None)
    h = _render(_data(nb))
    assert "(6 h; výchozí hodnota &#8212; nastavení nebylo k dispozici)" in h
    he = _render(_data(nb), locale="en")
    assert "at most by the rapid insulin duration of action (6 h; default value" in he
    assert "(150 min, window: late evening)" in he
    assert "(230 min, window: night)" in he
    assert _czech_hits(he) == []


def test_fmt_limit_parovani_2026_10_03():
    assert rh._fmt_limit_parovani_b203(360, 360) == "6 h"
    assert rh._fmt_limit_parovani_b203(240, 360) == "4-6 h"
    assert rh._fmt_limit_parovani_b203(285, 285) == "4 h 45 min"
    assert rh._fmt_limit_parovani_b203(None, None) == "?"

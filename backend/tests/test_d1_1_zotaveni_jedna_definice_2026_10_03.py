"""⭐ D1-1 (3. 10. 2026, N3-B20.6-2) — doba zotavení: jedna definice, bez hodnocení.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-D1-DENNI-BALIK.md`` oddíl
„### D1-1", rozhodnutí majitele 3. 10. 2026: ano na (a) i (b).

Každý test „dnes spadne → po opravě projde":

* (a) průměr, tabulky hyp, „Vliv léčby s / bez" a scatter R05 stojí jen na
  ``zotaveni_min`` (B20.6: začátek epizody B20.1 → potvrzený konec), ⛔ ne na
  staré ``recovery_time_min`` (od nadiru ke 2 čtením ≥ 4,0);
* R05: ``od podání = zotaveni_min − rescue_delta_min`` (obě kotvy = začátek);
* epizody „bez konce v datech" do průměru ⛔ nepatří, počet zvlášť;
* (b) bez hodnocení: ⛔ červeně „> 45 min", ⛔ věta „pomalá léčba",
  ⛔ pravidlo M189, ⛔ ``slow_recoveries`` v textu.

Model: epizoda 50 min od začátku do potvrzeného konce ⇒ dnes červeně
„> 45 min" + „pomalá léčba", nově „50 min" bez barvy a bez věty.
R05: začátek 22:00, léčba +10 min, potvrzený konec 22:35 ⇒ od podání 25 min.

Bez DB (``--noconftest``).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc
T0 = datetime(2026, 9, 20, 10, 0, tzinfo=UTC)


def _cteni(body: list[tuple[float, float]]) -> list:
    """(minuta od T0, mmol/l) → objekty s ``timestamp`` / ``value``."""
    return [SimpleNamespace(timestamp=T0 + timedelta(minutes=m), value=v)
            for m, v in body]


def _render(advanced: dict, locale: str = "cs") -> str:
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0},
           "tir_std_pct": 80.0}
    adv.update(advanced)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
            below_target_percent=1.0, total_readings=4000,
            avg_glucose=6.5, sensor_active_percent=95.0,
        ),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _ev(i: int, *, zotaveni, stara=None, konec_pozorovan=True, dur: int = 20) -> dict:
    """Příhoda; ``stara`` = stará ``recovery_time_min`` (od nadiru)."""
    ts = T0 + timedelta(days=i)
    return {"start": ts.isoformat(), "start_local": "12:00",
            "start_date_local": f"{i + 1:02d}.09.", "duration_min": dur,
            "nadir": 3.2, "level": 1, "nocturnal": False, "hour": 12,
            "recovery_time_min": stara, "root_cause": "Nezjistena",
            "ongoing_at_data_end": False, "konec_pozorovan": konec_pozorovan,
            "zotaveni_min": zotaveni}


def _epizoda_50_min() -> dict:
    """Model D1-1: pod 3,9 od 0. do 45. min, od 50. min ≥ 3,9 a vydrží
    ⇒ potvrzený konec za 50 min od začátku."""
    body = [(-10, 4.6), (-5, 4.3)] + [(m, 3.5) for m in range(0, 50, 5)]
    body += [(m, 4.5) for m in range(50, 95, 5)]
    rows = _cteni(body)
    ev = er.detect_hypo_events(rows)
    assert len(ev) == 1
    er._add_recovery_times(ev, rows)  # stará metrika zůstává v datech
    return ev[0]


def _adv(events: list, stats: dict | None = None) -> dict:
    return {"hypo_count": len(events), "hypo_events": events,
            "hypo_recovery_stats": (stats if stats is not None
                                    else er.statistika_zotaveni_d1(events))}


# ─── (a) výpočet z jedné definice ────────────────────────────────────────────

def test_model_50_min_zotaveni_od_zacatku_2026_10_03():
    ev = _epizoda_50_min()
    assert ev["zotaveni_min"] == 50
    st = er.statistika_zotaveni_d1([ev])
    assert st["avg_recovery_min"] == 50.0
    assert st["zotaveni_definice"] == "b206"
    assert st["s_koncem"] == 1 and st["bez_konce"] == 0


def test_prumer_bez_epizod_bez_konce_a_bez_stare_metriky_2026_10_03():
    """Průměr jen ze `zotaveni_min`; „konec nepozorován" zvlášť (DK11),
    stará `recovery_time_min` se ⛔ nečte (dřív průměr (10+90)/2 = 50)."""
    ev = [_ev(0, zotaveni=20, stara=10), _ev(1, zotaveni=40, stara=90),
          _ev(2, zotaveni=None, stara=5, konec_pozorovan=False)]
    st = er.statistika_zotaveni_d1(ev)
    assert st["avg_recovery_min"] == 30.0
    assert st["max_recovery_min"] == 40
    assert st["bez_konce"] == 1 and st["s_koncem"] == 2
    # slow_recoveries smí zůstat v datech (kompatibilita), ze stejné definice
    assert st["slow_recoveries"] == 0
    assert st["rozlozeni_b206"]["16_30"] == 1 and st["rozlozeni_b206"]["31_60"] == 1


def test_r05_model_od_podani_25_min_2026_10_03():
    """Začátek 22:00, léčba 22:10, potvrzený konec 22:35 ⇒ od podání 25 min.
    Dřív `nadir_offset + recovery_time_min − delta` (stará kotva nadir)."""
    def _h(zot, delta, grams, stara=15, nadir_off=10):
        return {"has_rescue": True, "rescue_delta_min": delta,
                "zotaveni_min": zot, "recovery_time_min": stara,
                "nadir_offset_min": nadir_off,
                "rescue_amount_raw": grams / 5, "rescue_unit_type": "kostky",
                "rescue_grams": grams, "rescue_carb_type": "sucrose", "nadir": 3.1}
    out = er._compute_rescue_efficacy([
        _h(35, 10, 15.0),             # model ⇒ 25 min (dřív 10 + 15 − 10 = 15)
        _h(40, 5, 10.0),              # ⇒ 35 min
        _h(30, 20, 20.0),             # ⇒ 10 min
        _h(10, 10, 5.0),              # léčba v okamžiku zotavení ⇒ vyřazen
        _h(None, 5, 5.0, stara=30),   # bez konce v datech ⇒ bod není, ⛔ ne vyřazen
    ])
    ys = [p["recovery_from_rescue_min"] for p in out["scatter"]]
    assert ys == [25, 35, 10]
    assert out["excluded_after_recovery"] == 1
    assert [p["recovery_total_min"] for p in out["scatter"]] == [35, 40, 30]


class _Vysledek:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return list(self._rows)


class _FakeDb:
    def __init__(self, rows):
        self._rows = rows

    async def execute(self, *args, **kwargs):
        return _Vysledek(self._rows)


def test_vliv_lecby_s_bez_ze_zotaveni_min_2026_10_03():
    """„Vliv léčby s / bez záznamu" = průměry `zotaveni_min`; epizoda bez
    konce v datech do průměru ⛔ nepatří (dřív stará `recovery_time_min`)."""
    ev = [_ev(0, zotaveni=30, stara=99), _ev(1, zotaveni=50, stara=7),
          _ev(2, zotaveni=None, stara=3, konec_pozorovan=False)]
    rescue = SimpleNamespace(id=1, timestamp=T0 + timedelta(minutes=10),
                             amount=3.0, unit_type="kostky", carbs_grams=15.0,
                             carb_type="sucrose", note=None)
    out = asyncio.run(er._enrich_hypo_with_rescue(
        ev, _FakeDb([rescue]), 1, T0 - timedelta(days=1), T0 + timedelta(days=5)))
    assert ev[0]["has_rescue"] is True and ev[0]["rescue_delta_min"] == 10
    assert out["avg_recovery_with_rescue_min"] == 30.0
    assert out["avg_recovery_without_rescue_min"] == 50.0


# ─── (b) report bez hodnocení ────────────────────────────────────────────────

def test_model_50_min_v_reportu_bez_barvy_a_bez_vety_2026_10_03():
    ev = _epizoda_50_min()
    html = _render(_adv([ev]))
    # číslo zůstává, bez červené
    assert "<td>50 min</td>" in html
    assert '<td style="color:#C62828;font-weight:700">50 min</td>' not in html
    assert "Průměrná doba zotavení z hypo: <b>50 min</b>" in html
    # ⛔ hodnocení pryč
    assert "zotavení trvalo &gt;45 min" not in html
    assert "pomalá léčba" not in html
    assert "Dlouhá recovery" not in html
    assert "Průměrná doba zotavení z hypoglykemie je" not in html  # M189


def test_m189_pryc_ani_pri_dlouhem_zotaveni_2026_10_03():
    """Dřív M189 při průměru > 60 a ≥ 5× > 45 min."""
    ev = [_ev(i, zotaveni=90) for i in range(6)]
    html = _render(_adv(ev))
    assert "Průměrná doba zotavení z hypoglykemie je" not in html
    assert "trvalo &gt;45 min" not in html and "trvalo >45 min" not in html
    assert "Průměrná doba zotavení z hypo: <b>90 min</b>" in html


def test_report_necte_starou_metriku_ani_ze_stareho_payloadu_2026_10_03():
    """Payload bez značky `zotaveni_definice` (cache: průměr ze staré metriky
    70 min, slow 6) ⇒ report spočítá průměr z `zotaveni_min` příhod."""
    ev = [_ev(0, zotaveni=20, stara=70), _ev(1, zotaveni=40, stara=70)]
    html = _render(_adv(ev, stats={"avg_recovery_min": 70.0, "slow_recoveries": 6}))
    assert "Průměrná doba zotavení z hypo: <b>30 min</b>" in html
    assert "<b>70 min</b>" not in html
    assert "<td>70 min</td>" not in html and '<td style="">70 min</td>' not in html


def test_tabulky_bez_konce_v_datech_misto_stare_hodnoty_2026_10_03():
    """Konec nepozorován ⇒ „bez konce v datech" (⛔ číslo ze staré metriky)
    v tabulce hyp i v tabulce pro lékaře; do průměru ⛔ nepatří."""
    ev = [_ev(0, zotaveni=25), _ev(1, zotaveni=None, stara=37, konec_pozorovan=False)]
    html = _render(_adv(ev))
    assert "37 min</td>" not in html
    assert html.count('<td style="color:#888">bez konce v datech</td>') >= 2
    assert "Průměrná doba zotavení z hypo: <b>25 min</b>" in html
    assert "Bez konce v datech: <b>1</b> (do průměru se nepočítá)." in html


def test_tabulka_pro_lekare_bez_cervene_2026_10_03():
    ev = [_ev(0, zotaveni=50, stara=50)]
    html = _render(_adv(ev))
    assert '<td style="">50 min</td>' in html
    assert '<td style="color:#C62828;font-weight:700">50 min</td>' not in html


def test_scatter_legenda_bez_hodnoceni_a_s_definici_2026_10_03():
    scatter = [{"amount": a, "unit_type": "kostky", "grams": None,
                "recovery_from_rescue_min": r, "nadir": 3.2}
               for a, r in ((1.0, 20), (2.0, 45), (3.0, 75))]
    html = _render({"hypo_count": 1, "hypo_events": [_ev(0, zotaveni=20)],
                    "rescue_efficacy": {
                        "scatter": scatter, "count": 3, "has_sufficient_data": True,
                        "x_unit": "ks", "excluded_after_recovery": 0,
                        "recovery_basis": "rescue_to_recovery", "bucket_avgs": {}}})
    assert "c\xedl 30 min" not in html
    assert '<span style="color:#C62828">&gt;60 min</span>' not in html
    assert '<span style="color:#2E7D32">&lt;30 min</span>' not in html
    assert "Doba od podání léčby = doba zotavení" in html


def test_anglicky_report_d1_1_bez_cestiny_2026_10_03():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    ev = [_epizoda_50_min(), _ev(1, zotaveni=None, stara=37, konec_pozorovan=False)]
    adv = _adv(ev)
    adv["rescue_efficacy"] = {
        "scatter": [{"amount": a, "unit_type": "kostky", "grams": None,
                     "recovery_from_rescue_min": r, "nadir": 3.2}
                    for a, r in ((1.0, 20), (2.0, 45), (3.0, 75))],
        "count": 3, "has_sufficient_data": True, "x_unit": "ks",
        "excluded_after_recovery": 0, "recovery_basis": "rescue_to_recovery",
        "bucket_avgs": {}}
    html = _render(adv, locale="en")
    assert "Mean hypo recovery time: <b>50 min</b>" in html
    assert "(episodes with a confirmed end: <b>1</b>)" in html
    assert "No end in the data: <b>1</b> (not included in the mean)." in html
    assert "no end in the data</td>" in html
    assert "Time from treatment = recovery time" in html
    for cz in ("bez konce v datech", "do průměru se nepočítá",
               "epizod s potvrzeným koncem", "Doba od podání léčby"):
        assert cz not in html
    assert _czech_hits(html) == []

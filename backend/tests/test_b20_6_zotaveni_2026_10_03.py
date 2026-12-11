"""⭐ B20.6 (M-128) + NOC-REP-03 — doba zotavení z hypa: rozložení bez hodnocení.

Runbook ``docs/audit-medicinsky-2026-10/RUNBOOK-PRO-AGENTA-2026-09-29.md``
oddíl „### B20.6", nález NOC-REP-03 (``docs/audit-overeni-2026-10-02/VYSLEDKY.md``).

Každý test „dnes spadne → po opravě projde":

* zotavení = od ZAČÁTKU epizody B20.1 do POTVRZENÉHO konce (15 min ≥ 3,9),
  ne od nadiru ke 2 čtením ≥ 4,0 (dnes klíč ``zotaveni_min`` vůbec není);
* epizoda „konec nepozorován" (výpadek dat) ⛔ není krátké zotavení — v
  rozložení není, počítá se zvlášť „Bez konce v datech";
* graf bez „ideální (ADA 15-15)", bez „opožděné léčby", bez „Zóny cíl";
* délka epizody po výpadku dat = „≥ N min (konec nepozorovan)" (NOC-REP-03).

Bez DB (``--noconftest``).
"""
from __future__ import annotations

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


def _ev(i: int, *, zotaveni, konec_pozorovan=True, dur: int = 20) -> dict:
    ts = T0 + timedelta(days=i)
    return {"start": ts.isoformat(), "start_local": "12:00",
            "start_date_local": f"{i + 1:02d}.09.", "duration_min": dur,
            "nadir": 3.2, "level": 1, "nocturnal": False, "hour": 12,
            "recovery_time_min": None, "root_cause": "Nezjistena",
            "ongoing_at_data_end": False, "konec_pozorovan": konec_pozorovan,
            "zotaveni_min": zotaveni}


# ─── výpočet ─────────────────────────────────────────────────────────────────

def test_zotaveni_od_zacatku_epizody_do_potvrzeneho_konce_2026_10_03():
    """Model z runbooku: nejnižší 3,2, snědeno 15 g, za 20 min nad 3,9 a vydrží
    ⇒ zotavení 20 min ⇒ pásmo 16–30 (bez „ideální")."""
    body = [(-10, 4.6), (-5, 4.3), (0, 3.8), (5, 3.5), (10, 3.2), (15, 3.4)]
    body += [(m, 4.2) for m in range(20, 65, 5)]
    ev = er.detect_hypo_events(_cteni(body))
    assert len(ev) == 1
    assert ev[0]["konec_pozorovan"] is True
    assert ev[0]["zotaveni_min"] == 20
    rz = er.rozlozeni_zotaveni_b206(ev)
    assert rz["16_30"] == 1 and rz["0_15"] == 0
    assert rz["s_koncem"] == 1 and rz["bez_konce"] == 0


def test_zotaveni_nezavisi_na_nadiru_2026_10_03():
    """Hypo 40 min, nejnižší hned na začátku ⇒ zotavení = 45 min od ZAČÁTKU
    (dřív od nadiru)."""
    body = [(-5, 4.5), (0, 3.0)] + [(m, 3.6) for m in range(5, 45, 5)]
    body += [(m, 4.5) for m in range(45, 90, 5)]
    ev = er.detect_hypo_events(_cteni(body))
    assert [e["zotaveni_min"] for e in ev] == [45]
    assert er.rozlozeni_zotaveni_b206(ev)["31_60"] == 1


def test_konec_nepozorovan_neni_kratke_zotaveni_2026_10_03():
    """25 min pod 3,9, pak 40 min bez dat, pak 5,0 ⇒ zotavení neznámé,
    v rozložení není, „bez konce" = 1 (⛔ ne pásmo 0–15)."""
    body = [(-5, 4.5)] + [(m, 3.5) for m in range(0, 30, 5)]
    body += [(m, 5.0) for m in range(65, 110, 5)]
    ev = er.detect_hypo_events(_cteni(body))
    assert len(ev) == 1
    assert ev[0]["konec_pozorovan"] is False
    assert ev[0]["zotaveni_min"] is None
    rz = er.rozlozeni_zotaveni_b206(ev)
    assert rz["s_koncem"] == 0 and rz["bez_konce"] == 1
    assert rz["0_15"] == rz["16_30"] == rz["31_60"] == rz["nad_60"] == 0


def test_rozlozeni_pasma_hranice_2026_10_03():
    ev = [_ev(i, zotaveni=z) for i, z in enumerate((15, 16, 30, 31, 60, 61))]
    ev.append(_ev(9, zotaveni=None, konec_pozorovan=False))
    ev.append({"start": T0.isoformat()})  # starší payload bez obou klíčů
    rz = er.rozlozeni_zotaveni_b206(ev)
    assert (rz["0_15"], rz["16_30"], rz["31_60"], rz["nad_60"]) == (1, 2, 2, 1)
    assert (rz["s_koncem"], rz["bez_konce"], rz["nezname"]) == (6, 1, 1)


# ─── NOC-REP-03: štítek „konec nepozorován" ──────────────────────────────────

def test_noc_rep_03_delka_po_vypadku_je_dolni_mez_2026_10_03():
    body = [(-5, 4.5)] + [(m, 3.5) for m in range(0, 30, 5)]
    body += [(m, 5.0) for m in range(65, 110, 5)]
    ev = er.detect_hypo_events(_cteni(body))[0]
    d = ev["duration_min"]
    assert rh.hypo_duration_label(ev) == f"&#8805;&#160;{d}&#160;min (konec nepozorován)"


def test_noc_rep_03_stitek_v_tabulce_hyp_2026_10_03():
    html = _render({"hypo_count": 1,
                    "hypo_events": [_ev(0, zotaveni=None, konec_pozorovan=False, dur=30)]})
    assert "&#8805;&#160;30&#160;min (konec nepozorován)" in html


def test_noc_rep_03_pozorovany_konec_beze_zmeny_2026_10_03():
    assert rh.hypo_duration_label(_ev(0, zotaveni=20, dur=25)) == "25m"
    # konec dat má přednost (C11)
    ev = dict(_ev(0, zotaveni=None, konec_pozorovan=False, dur=25),
              ongoing_at_data_end=True)
    assert rh.hypo_duration_label(ev) == "&#8805;&#160;25&#160;min (konec mimo data)"


# ─── report: rozložení bez hodnocení ─────────────────────────────────────────

def _adv_s_rozlozenim() -> dict:
    ev = [_ev(i, zotaveni=z) for i, z in enumerate((10, 20, 45, 90))]
    ev.append(_ev(5, zotaveni=None, konec_pozorovan=False))
    return {"hypo_count": len(ev), "hypo_events": ev,
            "hypo_recovery_stats": {"avg_recovery_min": None,
                                    "rozlozeni_b206": er.rozlozeni_zotaveni_b206(ev)}}


def test_rozlozeni_bez_hodnoceni_v_reportu_2026_10_03():
    html = _render(_adv_s_rozlozenim())
    assert "Rozložení doby zotavení z hypa (4 epizod s potvrzeným koncem)" in html
    assert "Bez konce v datech: <b>1</b>" in html
    # 🟡 R2-d (7. 10. 2026, T-35): report pro lékaře vyká — „snezte / zkontrolujte"
    assert "Pravidlo 15-15: snězte 15 g rychlých sacharidů a za 15 min zkontrolujte glykemii" in html
    assert "snez 15 g" not in html and "zkontroluj glykemii" not in html
    assert "Není to cíl pro dobu zotavení." in html
    # ⛔ hodnocení pryč
    assert "ide&#225;ln&#237; (ADA pravidlo 15-15)" not in html
    assert "opozdil&#225; l&#233;&#269;ba" not in html
    assert "možná příčina: nedostatečná nebo opožděná léčba" not in html
    assert "Distribuce doby zotavení" not in html
    for label in ("0&#8211;15 min", "16&#8211;30 min", "31&#8211;60 min", "&gt;60 min"):
        assert label in html


def test_rozlozeni_ze_stareho_payloadu_spocita_z_prihod_2026_10_03():
    """Cache reportu (payload bez ``rozlozeni_b206``) ⇒ spočítá se z příhod."""
    adv = _adv_s_rozlozenim()
    del adv["hypo_recovery_stats"]["rozlozeni_b206"]
    html = _render(adv)
    assert "Rozložení doby zotavení z hypa (4 epizod s potvrzeným koncem)" in html


def test_malo_dat_bez_konce_zvlast_2026_10_03():
    ev = [_ev(0, zotaveni=25), _ev(1, zotaveni=None, konec_pozorovan=False)]
    html = _render({"hypo_count": 2, "hypo_events": ev})
    assert "rozložení doby zotavení se ukazuje od 3 hypo epizod s potvrzeným koncem. Aktuálně: 1." in html
    assert "Bez konce v datech: <b>1</b>" in html


def test_scatter_lecby_bez_zony_cil_2026_10_03():
    scatter = [{"amount": a, "unit_type": "kostky", "grams": None,
                "recovery_from_rescue_min": r, "nadir": 3.2}
               for a, r in ((1.0, 20), (2.0, 45), (3.0, 75))]
    html = _render({"hypo_count": 1, "hypo_events": [_ev(0, zotaveni=20)],
                    "rescue_efficacy": {
                        "scatter": scatter, "count": 3, "has_sufficient_data": True,
                        "x_unit": "ks", "excluded_after_recovery": 0,
                        "recovery_basis": "rescue_to_recovery", "bucket_avgs": {}}})
    # 🟡 D6-3 (5. 10. 2026, S5-98): nadpis sekce „Rescue Carbs — efektivita léčby"
    # → „Záchranné sacharidy — zapsaná léčba a doba zotavení" (kotva = sekce je).
    assert "Záchranné sacharidy — zapsaná léčba a doba zotavení" in html
    assert "Z\xf3na c\xedl" not in html
    assert 'stroke="#2E7D32" stroke-width="1.2" stroke-dasharray="3,3"' not in html
    # body jednou neutrální barvou (dřív zelená / oranžová / červená)
    assert 'r="5" fill="#C62828"' not in html and 'r="5" fill="#2E7D32"' not in html
    assert html.count('r="5" fill="#5C6BC0"') == 3


def test_anglicky_report_b206_2026_10_03():
    adv = _adv_s_rozlozenim()
    adv["hypo_events"][4]["duration_min"] = 30
    html = _render(adv, locale="en")
    assert "Distribution of hypo recovery time (4 episodes with a confirmed end)" in html
    assert "No end in the data: <b>1</b>" in html
    assert "15-15 rule: eat 15 g" in html
    assert "(end not observed)" in html
    assert "konec nepozorován" not in html and "Rozložení doby" not in html

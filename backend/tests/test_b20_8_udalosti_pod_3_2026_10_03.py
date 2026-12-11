"""⭐ B20.8 (NOC-SKIP-02) — události pod 3,0 v reportu (B18.3, M-103).

Runbook ``docs/audit-medicinsky-2026-10/RUNBOOK-PRO-AGENTA-2026-09-29.md``
„### B18.3" (🛡️ každá epizoda pod 3,0 ≥ 15 min = událost s datem, časem,
délkou a nejnižší hodnotou, bez ohledu na procenta) a B20.1 (úroveň 2 =
≥ 15 min souvisle pod 3,0, konec po ≥ 15 min ≥ 3,0; hlásí se i zvlášť).
NOC-SKIP-02: report počítal „L2" jako epizody pod 3,9 s úrovní 2 uvnitř,
funkce `cgm_epizody.epizody_hypo_uroven2` vrací každý úsek ⇒ sjednoceno:
„L2" = počet UDÁLOSTÍ pod 3,0 všude (seznam, souhrn, noční karta).

Každý test „dnes spadne → po opravě projde". Bez DB.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from routers import export_report as er
import routers.report_html as rh
from services import denni_okna

UTC = timezone.utc
PRAHA = ZoneInfo("Europe/Prague")


def _rada(start_h: int, hodnoty: list, d: int = 2) -> list:
    """Dexcom po 5 min od pražského času 2026-09-(d) start_h:00."""
    t0 = datetime(2026, 9, d, start_h, 0, tzinfo=PRAHA).astimezone(UTC)
    return [SimpleNamespace(timestamp=t0 + timedelta(minutes=5 * k), value=v)
            for k, v in enumerate(hodnoty)]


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


def _adv(rows) -> dict:
    ev = er.detect_hypo_events(rows)
    l2 = er.detect_hypo_events_uroven2(rows)
    return {"hypo_events": ev, "hypo_count": len(ev), "hypo_events_l2": l2,
            "hypo_level2": len(l2),
            "hypo_nocturnal": sum(1 for e in ev if e["nocturnal"])}


# Model runbooku B20.1: 20 min souvisle pod 3,0 ⇒ úroveň 2 + událost.
_MODEL_20_MIN = [4.6, 4.4, 3.6, 3.3, 2.9, 2.8, 2.7, 2.8, 2.9, 3.4, 4.2] + [4.8] * 6


def test_udalost_pod_3_0_20_min_2026_10_03():
    rows = _rada(14, _MODEL_20_MIN)
    u = er.detect_hypo_events_uroven2(rows)
    assert len(u) == 1
    assert u[0]["nadir"] == 2.7 and u[0]["level"] == 2
    assert u[0]["duration_min"] >= 20
    assert u[0]["start_local"] == "14:20"
    ev = er.detect_hypo_events(rows)
    assert len(ev) == 1 and ev[0]["level"] == 2


def test_jedno_cteni_2_9_neni_udalost_2026_10_03():
    """Model runbooku: epizoda 3,4–3,8, v ní jedno čtení 2,9 ⇒ úroveň 1,
    žádná událost. Dvě čtení pod 3,0 (10 min) — taky ne (B18.3 model)."""
    rows = _rada(14, [4.6, 3.8, 3.6, 2.9, 3.4, 3.6, 3.8] + [4.6] * 5)
    assert er.detect_hypo_events_uroven2(rows) == []
    assert [e["level"] for e in er.detect_hypo_events(rows)] == [1]
    rows = _rada(14, [4.6, 3.8, 3.6, 2.9, 2.8, 3.6, 3.8] + [4.6] * 5)
    assert er.detect_hypo_events_uroven2(rows) == []


def test_sjednoceni_l2_dve_udalosti_v_jedne_epizode_2026_10_03():
    """NOC-SKIP-02: jedna noční epizoda pod 3,9, v ní dva úseky pod 3,0
    oddělené 20 min na 3,5 ⇒ 1 epizoda (L2), ale 2 UDÁLOSTI. Dnes noční
    karta a „Zavazne (L2)" řeknou 1×, seznam událostí 2 ⇒ teď všude 2."""
    hod = ([4.6, 3.6] + [2.8] * 4 + [3.5] * 5 + [2.7] * 4 + [3.6, 4.4] + [4.8] * 6)
    rows = _rada(1, hod)
    ev = er.detect_hypo_events(rows)
    l2 = er.detect_hypo_events_uroven2(rows)
    assert len(ev) == 1 and ev[0]["level"] == 2
    assert len(l2) == 2
    noc = er._calc_night_safety(rows, [], denni_okna.NOC, ev, l2)
    assert noc["hypo_l2"] == 2
    # bez předaného seznamu se spočítá stejně
    assert er._calc_night_safety(rows, [], denni_okna.NOC, ev)["hypo_l2"] == 2
    html = _render(_adv(rows))
    assert "Závažné (L2): <b>2</b>" in html
    assert "Události pod 3,0 (alespoň 15 min souvisle): 2&#215;" in html
    assert "Noční L2: <b" in html and ">2</b></p>" in html


def test_seznam_udalosti_v_reportu_2026_10_03():
    rows = _rada(14, _MODEL_20_MIN)
    html = _render(_adv(rows))
    assert "Události pod 3,0 (alespoň 15 min souvisle): 1&#215;" in html
    assert "<th>Nejnižší (mmol/L)</th>" in html
    assert "<td>14:20</td>" in html.replace('<td style="white-space:nowrap">', "<td>")
    assert '<td style="font-weight:700">2,7</td>' in html
    assert "Počet &#8222;Závažné (L2)&#8220; = počet těchto událostí" in html


def test_udalost_bez_konce_je_dolni_mez_2026_10_03():
    """Výpadek dat uprostřed události ⇒ délka „≥ N min (konec nepozorovan)"."""
    rows = _rada(14, [4.6, 3.6, 2.8, 2.7, 2.8, 2.7])
    rows += _rada(15, [4.8] * 6)  # 30+ min bez dat
    u = er.detect_hypo_events_uroven2(rows)
    assert len(u) == 1 and u[0]["konec_pozorovan"] is False
    html = _render(_adv(rows))
    assert "min (konec nepozorován)" in html


def test_zadna_udalost_a_stary_payload_2026_10_03():
    """Hypo pod 3,9 bez události pod 3,0 ⇒ „zadna" (sekce hyp se ukazuje jen
    při aspoň jedné hypo příhodě; událost pod 3,0 bez ní nevznikne)."""
    rows = _rada(14, [4.6, 3.8, 3.6, 3.5, 3.6, 3.8] + [4.6] * 5)
    adv = _adv(rows)
    assert adv["hypo_count"] == 1 and adv["hypo_events_l2"] == []
    html = _render(adv)
    assert "Události pod 3,0 (alespoň 15 min souvisle): žádná." in html
    # starý payload z cache bez klíče ⇒ ⛔ netvrdit „žádná"
    del adv["hypo_events_l2"]
    html = _render(adv)
    assert "Události pod 3,0" not in html


def test_anglicky_report_b208_2026_10_03():
    html = _render(_adv(_rada(14, _MODEL_20_MIN)), locale="en")
    assert "Events below 3.0 (at least 15 min continuously): 1&#215;" in html
    assert "Lowest (mmol/L)" in html
    for cz in ("Události pod 3,0", "Nejnižší", "Událost = CGM", "těchto událostí"):
        assert cz not in html, cz

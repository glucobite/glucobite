"""⭐ B18 (2. 10. 2026, runbook B18, M-101–M-104): report — řádky TIR / TAR / TBR
dvěma měřítky, hranice hodnocení podle konsenzu, pruhy Noc / Den = 100 %.

Každý test „dnes spadne → po opravě projde" (modelové situace z runbooku):
  * B18.1 pásmo 3,8–7,8: 70 % v cíli, 20 % 7,9–10,0, 8 % 10,1–13,9, 2 % > 13,9
    ⇒ dřív „TAR1 (10-13.9) 30 %" červeně; nově „Nad tvým cílem 30 % (vlastní)"
    + „Nad 10,0: 10 % (< 25 %)", z toho 10,1–13,9 8 %, nad 13,9 2 % (< 5 %).
  * B18.2 3,0–3,8 2,0 %, pod 3,0 1,5 % ⇒ „Pod 3,9 celkem 3,5 %" + rozpad.
  * B18.3 2 měření pod 3,0 ze 4 032 (0,05 %), TIR 90 %, nad 13,9 0,3 %
    ⇒ žádné „Zvýšené hypoglykemické riziko", nad 13,9 bez zvýraznění.
  * B18.4 noc 3,8–7,8: 1 % < 3,8, 3 % = 3,8, 80 % 3,9–7,8, 16 % > 7,8
    ⇒ dřív pruh 4 + 83 + 16 = 103 %; nově 1 + 83 + 16 = 100 %.
Bez DB (čisté funkce + `_build_html`).
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from routers import export_report as er
from routers import statistics as st
import routers.report_html as rh
from services import glucose_stats as gs
from tests.test_report_en_p3b_2026_09_28 import _czech_hits
from utils.time_utils import PRAGUE_TZ

UTC = timezone.utc


def _hodnoty_b18_1() -> list[float]:
    """Model B18.1: 100 hodnot, pásmo 3,8–7,8."""
    return [6.0] * 70 + [9.0] * 20 + [12.0] * 8 + [15.0] * 2


def _data(lo: float, hi: float, *, tir: float = 70.0, tbr1: float = 0.0,
          tbr2: float = 0.0, tar1: float = 30.0, tar2: float = 2.0,
          tar_std: float | None = 10.0, tar_std_l1: float | None = 8.0,
          below: float | None = None, adv_extra: dict | None = None,
          age_group: str | None = None):
    now = datetime.now(UTC)
    up = {"target_low": lo, "target_high": hi}
    if age_group:
        up["age_group"] = age_group
    adv = {"user_profile": up, "tir_std_pct": 80.0}
    adv.update(adv_extra or {})
    return er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=tir, tbr1_percent=tbr1, tbr2_percent=tbr2,
            tar1_percent=tar1, tar2_percent=tar2,
            tar_std_percent=tar_std, tar_std_l1_percent=tar_std_l1,
            below_target_percent=tbr1 if below is None else below,
            total_readings=4032, avg_glucose=7.5, sensor_active_percent=95.0,
            gmi_percent=6.6),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )


def _render(data, locale: str = "cs") -> str:
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _cgm_tabulka(h: str) -> str:
    i = h.index("CGM Statistiky")
    return h[i:h.index("</tbody></table>", i)]


# ═════════════════════════════════════════════════════════════════════════════
# B18.1 — nad cílem: dvě měřítka
# ═════════════════════════════════════════════════════════════════════════════

def test_b18_1_glucose_stats_vraci_tar_std_a_rozpad_2026_10_02():
    """Dnes spadne: `glucose_band_percentages` `tar_std` / `tar_std_l1` nevrací."""
    b = gs.glucose_band_percentages(_hodnoty_b18_1(), tir_low=3.8, tir_high=7.8)
    assert b["tar1"] == pytest.approx(30.0)        # nad tvým cílem (> 7,8)
    assert b["tar_std"] == pytest.approx(10.0)     # > 10,0 mezinárodně
    assert b["tar_std_l1"] == pytest.approx(8.0)   # 10,1–13,9
    assert b["tar2"] == pytest.approx(2.0)         # > 13,9
    assert b["tar_std"] == pytest.approx(b["tar_std_l1"] + b["tar2"])
    # standardní pásmo ⇒ obě měřítka stejná
    s = gs.glucose_band_percentages(_hodnoty_b18_1(), tir_low=3.9, tir_high=10.0)
    assert s["tar_std"] == pytest.approx(s["tar1"])
    # prázdný vstup má klíče taky
    assert gs.glucose_band_percentages([])["tar_std"] == 0.0


def test_b18_1_hranice_10_0_a_13_9_2026_10_02():
    b = gs.glucose_band_percentages([10.0, 10.05, 13.9, 13.95], tir_low=3.9, tir_high=10.0)
    assert b["tar_std"] == pytest.approx(75.0)      # 10,0 není „nad 10,0"
    assert b["tar_std_l1"] == pytest.approx(50.0)   # 10,05 a 13,9
    assert b["tar2"] == pytest.approx(25.0)


def test_b18_1_vlastni_pasmo_dve_meritka_v_tabulce_2026_10_02():
    """Dnes spadne: řádek „TAR1 (10-13.9) 30 %" s cílem < 25 % červeně."""
    t = _cgm_tabulka(_render(_data(3.8, 7.8)))
    assert "TAR1 (10-13.9)" not in t and "TAR2 (&gt;13.9)" not in t
    # 🟡 R2-d (7. 10. 2026, T-35): report vyká („Nad vasim cilem")
    assert "Nad tvym cílem" not in t
    assert ("<tr><td>Nad vaším cílem (&gt;7,8)</td><td>30,0%</td>"
            "<td>vlastní cíl &#8212; bez normy</td></tr>") in t
    assert "<tr ><td>Nad 10,0 (mezinárodně)</td><td>10,0%</td><td>&lt; 25%</td></tr>" in t
    assert "z toho 10,1&#8211;13,9</td><td>8,0%</td><td>&#8212;</td></tr>" in t
    assert re.search(r'<tr ><td>[^<]*z toho nad 13,9</td><td>2,0%</td><td>&lt; 5%</td></tr>', t)
    # „vlastní cíl" je bez normy ⇒ nikdy zvýrazněný
    assert not re.search(r'class="hl"><td>Nad (tvym|vaším) cílem', t)


def test_b18_1_standardni_pasmo_jedna_sada_radku_2026_10_02():
    t = _cgm_tabulka(_render(_data(3.9, 10.0, tar1=10.0)))
    assert "Nad tvym cílem" not in t and "Nad vaším cílem" not in t  # 🟡 R2-d: obě znění
    assert t.count("Nad 10,0 (mezinárodně)") == 1
    assert "z toho 10,1&#8211;13,9" in t and "z toho nad 13,9" in t


def test_b18_1_chybejici_tar_std_u_vlastniho_pasma_je_pomlcka_ne_nula_2026_10_02():
    """DK11: starší data bez `tar_std_percent` ⇒ „—", ne 0 % ani tar1."""
    t = _cgm_tabulka(_render(_data(3.8, 7.8, tar_std=None, tar_std_l1=None)))
    assert "<td>Nad 10,0 (mezinárodně)</td><td>&#8212;</td>" in t
    # u standardního pásma je tar1 totéž číslo ⇒ smí se vzít
    t2 = _cgm_tabulka(_render(_data(3.9, 10.0, tar1=12.0, tar_std=None, tar_std_l1=None)))
    assert "<td>Nad 10,0 (mezinárodně)</td><td>12,0%</td>" in t2
    assert "z toho 10,1&#8211;13,9</td><td>10,0%</td>" in t2   # 12,0 − 2,0


def test_b18_1_zvyrazneni_od_25_a_od_5_procent_2026_10_02():
    t = _cgm_tabulka(_render(_data(3.9, 10.0, tar1=30.0, tar_std=30.0,
                                   tar_std_l1=24.0, tar2=6.0, tir=70.0)))
    assert '<tr class="hl"><td>Nad 10,0 (mezinárodně)</td>' in t
    assert re.search(r'<tr class="hl"><td>[^<]*z toho nad 13,9</td>', t)


def _blok_rows(hodnota: float, hodina: int = 8, n: int = 20) -> list:
    """`n` čtení po 5 min v bloku „Ráno" (pražský čas) s danou hodnotou."""
    start = datetime(2026, 9, 15, hodina, 0, tzinfo=PRAGUE_TZ).astimezone(UTC)
    return [SimpleNamespace(timestamp=start + timedelta(minutes=5 * k), value=hodnota)
            for k in range(n)]


def test_b18_1_semafor_bloku_proti_10_0_ne_proti_horni_mezi_2026_10_02():
    """Dnes spadne: 9,0 mmol/L celé ráno u cíle 3,8–7,8 ⇒ „high" (100 % nad 7,8);
    nově se hodnotí > 10,0 ⇒ 0 % ⇒ „low". `tar1_pct` zůstává jako údaj."""
    rano = {b["label"]: b for b in er._calc_tar_risk_blocks(_blok_rows(9.0), tir_high=7.8)}["Ráno"]
    assert rano["tar1_pct"] == 100.0
    assert rano["tar_std_pct"] == 0.0
    assert rano["risk"] == "low"
    rano2 = {b["label"]: b for b in er._calc_tar_risk_blocks(_blok_rows(11.0), tir_high=7.8)}["Ráno"]
    assert rano2["tar_std_pct"] == 100.0 and rano2["risk"] == "high"


def test_b18_1_karta_bloku_ukazuje_nad_10_0_2026_10_02():
    trb = er._calc_tar_risk_blocks(_blok_rows(9.0), tir_high=7.8)
    h = _render(_data(3.8, 7.8, adv_extra={"tar_risk_blocks": trb}))
    assert "TAR1 (&gt;7.8 mmol/L)" not in h
    assert "TAR1 = čas nad 7.8 mmol/L" not in h


# ═════════════════════════════════════════════════════════════════════════════
# B18.2 — pod 3,9 celkem + rozpad
# ═════════════════════════════════════════════════════════════════════════════

def test_b18_2_pod_3_9_celkem_a_rozpad_2026_10_02():
    """Dnes spadne: „TBR1 (3.0-3.9) 3,5 %" + „TBR2 1,5 %" (lékař sečte 5 %),
    u pod 3,0 dva cíle („< 1 %" i „Cil: 0%")."""
    t = _cgm_tabulka(_render(_data(3.9, 10.0, tbr1=3.5, tbr2=1.5, tar1=10.0)))
    assert "TBR1 (3.0-3.9)" not in t and "TBR2 (&lt;3.0)" not in t
    assert "Cíl: 0%" not in t
    assert "<td>Pod 3,9 celkem (vč. &lt;3,0)</td><td>3,5%" in t
    assert "z toho 3,0&#8211;3,8</td><td>2,0%</td><td>&#8212;</td>" in t
    assert re.search(r'<tr class="hl"><td>[^<]*z toho pod 3,0</td><td>1,5%', t)
    # pod 3,9 celkem 3,5 % < 4 % ⇒ bez zvýraznění
    assert "<tr ><td>Pod 3,9 celkem" in t


def test_b18_2_senior_cil_pod_1_procento_2026_10_02():
    t = _cgm_tabulka(_render(_data(3.9, 10.0, tbr1=1.5, tbr2=0.2, tar1=10.0,
                                   age_group="senior")))
    assert '<tr class="hl"><td>Pod 3,9 celkem' in t


# ═════════════════════════════════════════════════════════════════════════════
# B18.3 — hranice hodnocení podle konsenzu
# ═════════════════════════════════════════════════════════════════════════════

def test_b18_3_dve_mereni_pod_3_0_nejsou_zvysene_riziko_2026_10_02():
    """Dnes spadne: TBR2 > 0 ⇒ „Zvýšené hypoglykemické riziko" + TAR2 červeně."""
    h = _render(_data(3.9, 10.0, tir=90.0, tbr1=0.05, tbr2=0.05, tar1=9.95,
                      tar_std=9.95, tar_std_l1=9.65, tar2=0.3,
                      adv_extra={"tir_std_pct": 90.0}))
    assert "Zvýšené hypoglykemické riziko" not in h
    t = _cgm_tabulka(h)
    assert re.search(r'<tr ><td>[^<]*z toho nad 13,9</td><td>0,3%</td><td>&lt; 5%</td>', t)
    assert re.search(r'<tr ><td>[^<]*z toho pod 3,0</td><td>0,1%', t)


@pytest.mark.parametrize("tbr1,tbr2,age,ceka", [
    (1.0, 1.0, None, True),     # pod 3,0 ≥ 1 %
    (4.0, 0.0, None, True),     # pod 3,9 ≥ 4 %
    (3.9, 0.9, None, False),
    (1.2, 0.0, "senior", True),  # Q18: od 65 let pod 3,9 ≥ 1 %
    (0.9, 0.0, "senior", False),
])
def test_b18_3_nadpis_hypo_rizika_podle_konsenzu_2026_10_02(tbr1, tbr2, age, ceka):
    h = _render(_data(3.9, 10.0, tir=85.0, tbr1=tbr1, tbr2=tbr2, tar1=15.0 - tbr1,
                      tar_std=15.0 - tbr1, age_group=age,
                      adv_extra={"tir_std_pct": 85.0}))
    assert ("Zvýšené hypoglykemické riziko" in h) is ceka
    assert "hypo zátěž nad cílem" not in h.lower()


def _noc(tbr2: float, n: int = 500) -> dict:
    return {"night_stats": {"tir_percent": 90.0, "tbr1_percent": 3.0, "tbr2_percent": tbr2,
                            "tar1_percent": 7.0, "below_target_percent": 3.0,
                            "reading_count": n, "avg_cgm": 6.5},
            "day_stats": {"tir_percent": 80.0, "tbr1_percent": 1.0, "tbr2_percent": 0.0,
                          "tar1_percent": 19.0, "below_target_percent": 1.0,
                          "reading_count": 900, "avg_cgm": 7.5}}


def test_b18_3_nocni_veta_jen_od_1_procenta_pod_3_0_2026_10_02():
    """Dnes spadne: věta „TBR2 > 0 % v noci vyžaduje okamžitou konzultaci"
    stála v reportu vždy."""
    h = _render(_data(3.9, 10.0, tar1=10.0, adv_extra=_noc(0.5)))
    assert "TBR2 &gt; 0% v noci" not in h
    assert "Noční hodnoty pod 3,0" not in h
    h2 = _render(_data(3.9, 10.0, tar1=10.0, adv_extra=_noc(1.2)))
    assert "Noční hodnoty pod 3,0: 1,2 % &#8212; probrat s lékařem." in h2


# ═════════════════════════════════════════════════════════════════════════════
# B18.4 — pruhy Noc / Den = 100 %
# ═════════════════════════════════════════════════════════════════════════════

def _nocni_karta(h: str) -> str:
    # 🟡 B20.2 (3. 10. 2026; změna existujícího testu k potvrzení): nadpisy
    # karet dřív „Noc (22:00–06:00)" / „Den (06:00–22:00)"; nově noc 00:00–05:59
    # (mezinárodní definice), pozdní večer zvlášť, den 06:00–21:59.
    i = h.index("Noc 00:00&#8211;05:59 (mezinárodní definice)</div>")
    return h[i:h.index("Den (06:00&#8211;21:59)</div>", i)]


def test_b18_4_nocni_pruh_je_rozklad_na_100_procent_2026_10_02():
    """Dnes spadne: pruh = tbr1 (< 3,9) 4 + tir 83 + tar1 16 = 103 %."""
    adv = {"night_stats": {"tir_percent": 83.0, "tbr1_percent": 4.0, "tbr2_percent": 0.0,
                           "tar1_percent": 16.0, "below_target_percent": 1.0,
                           "reading_count": 500, "avg_cgm": 6.5}}
    k = _nocni_karta(_render(_data(3.8, 7.8, adv_extra=adv)))
    flexy = [int(x) for x in re.findall(r'flex:(\d+);background:#(?:EF5350|388E3C|FB8C00)', k)]
    assert flexy == [83, 16] or flexy == [1, 83, 16]
    assert sum(flexy) <= 100
    assert "flex:4;background:#EF5350" not in k
    # 🟡 R-1.1 (6. 10. 2026, DO-1): dřív „z toho pod 3,9:" → teď při dolní mezi
    # 3,8 (< 3,9) samostatný údaj; „z toho" by tu bylo 4,0 % z celku 1,0 %.
    assert "pod 3,9 (mezinárodně):" in k and ">4,0%</span>" in k
    assert "z toho pod 3,9:" not in k
    assert "TBR1:" not in k


def test_b18_4_bez_pole_below_target_doplnek_do_100_2026_10_02():
    adv = {"night_stats": {"tir_percent": 83.0, "tbr1_percent": 4.0, "tbr2_percent": 0.0,
                           "tar1_percent": 15.0, "reading_count": 500, "avg_cgm": 6.5}}
    k = _nocni_karta(_render(_data(3.8, 7.8, adv_extra=adv)))
    assert "flex:2;background:#EF5350" in k      # 100 − 83 − 15 = 2
    # 🟡 R-1.1: dřív „Pod cilem 2.0%" → teď s mezí pacienta (dolní mez 3,8 < 3,9).
    assert "Pod cílem (&lt;3,8) 2,0%" in k


def test_b18_4_cgm_stats_vraci_below_target_2026_10_02(monkeypatch):
    """Dnes spadne: `/statistics/cgm-stats` `below_target_percent` nevrací."""
    now = datetime.now(UTC)
    # B21 (2. 10. 2026): /cgm-stats váží čtení ČASEM (`gs.vahy_casem`); krajní
    # čtení řady mají jinou váhu (volná hrana 7,5 min, konec okna „teď") ⇒
    # nízké hodnoty jsou uprostřed řady a procenta se porovnávají na ±0,15.
    vals = [6.0] * 40 + [3.7] * 1 + [3.8] * 3 + [6.0] * 40 + [9.0] * 16
    rows = [SimpleNamespace(timestamp=now - timedelta(minutes=5 * (len(vals) - i)), value=v)
            for i, v in enumerate(vals)]

    async def _targets(db, uid):
        return 3.8, 7.8

    async def _radky(db, uid, since, until, days):
        return rows, []

    monkeypatch.setattr(st, "_resolve_user_targets", _targets)
    monkeypatch.setattr(st, "_cgm_radky_pro_statistiky", _radky)
    r = asyncio.run(st.get_cgm_stats(days=1, current_user=SimpleNamespace(id=1), db=None))
    assert r.below_target_percent == pytest.approx(1.0, abs=0.15)
    assert r.tbr1_percent == pytest.approx(4.0, abs=0.15)
    # B21: každé číslo je zaokrouhlené na 0,1 ⇒ součet 100 ± 0,15.
    assert r.below_target_percent + r.tir_percent + r.tar1_percent == pytest.approx(100.0, abs=0.15)


# ═════════════════════════════════════════════════════════════════════════════
# Angličtina (B36): nové texty mají překlad
# ═════════════════════════════════════════════════════════════════════════════

def test_b18_en_render_vlastni_pasmo_bez_cestiny_2026_10_02():
    h = _render(_data(3.8, 7.8, tbr1=3.5, tbr2=1.5, adv_extra=_noc(1.2)), locale="en")
    assert _czech_hits(h) == []
    assert "Above your target (&gt;7.8)" in h
    assert "Above 10.0 (international)" in h
    assert "Below 3.9 total (incl. &lt;3.0)" in h
    assert "Night readings below 3.0: 1.2 % &#8212; discuss with the clinician." in h
    # 🟡 R-1.1: dřív „of which below 3.9:" → teď (dolní mez 3,8 < 3,9) samostatně.
    assert "below 3.9 (international):" in h
    assert "of which below 3.9:" not in h

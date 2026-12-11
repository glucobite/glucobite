"""Balík N3 (28. 9. 2026) — report pro lékaře + ochrana dat.

Audit ``docs/audit-overeni-2026-09-27/``, ověření proti HEAD
``docs/audit-realizace-2026-09-25/overeni-nezavisle/D-reporty-provoz.md``
(+ ``A-historie-isf.md`` K2), rozhodnutí majitele 28. 9. 2026 (PLAN.md 2b):

* **CL-NEW-03 (Q-D1 B)** — hlavní TIR zůstává z osobního rozmezí, ale bez
  „splňuje/nesplňuje"; KAŽDÉ hodnocení proti ≥ 70 % jen z mezinárodního TIR
  (``tir_std_pct``); tabulka dva řádky, citace normy jen u mezinárodního.
* **CL-NEW-04 (Q-D2 A)** — denní wellness skóre jen při pokrytí CGM ≥ 70 %
  dne; jinak ``score None``, šedě, mimo průměr i IR modifikátor; hodnota
  < 3,0 mmol/L v datech se ⛔ neschová (red flag s důvodem).
* **K2 (Q-A7 A)** — doba zotavení z hypa přes mezeru v CGM > 20 min =
  „neznámé — chybí data", mimo průměr, počet se uvádí.
* **SO-NEW-01 (Q-D3 A)** — odvolání diagnostického souhlasu: paměť souhlasů
  se po awaitu ověří znovu, smaže se znovu po commitu, před zápisem filtr.
* **SO-NEW-02** — nečitelná složka při mazání ⇒ „zbývá ≥ 1" (ne „0").
* **SO-NEW-03** — soubory mimo koš ⇒ značka ``.trash/<uid>-<čas>.odlozeno``,
  týdenní úklid ji zpracuje se stejnými pojistkami.

⭐ Testy označené „DNES SPADNE" byly puštěny proti kódu PŘED opravou
(originál z OneDrive) a spadly — viz záznam ``vlny/zaznamy/N3.md``.
Report se ověřuje ÚPLNÝM vykreslením (``_build_html`` / ``_build_report_artifact``),
ne jen pomocnými funkcemi, v češtině i angličtině.
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import stat
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc


# ═════════════════════════════════════════════════════════════════════════════
# Pomocníci — plný render bez DB (vzor test_report_en_p3b_2026_09_28)
# ═════════════════════════════════════════════════════════════════════════════


def _cz1(x: float) -> str:
    """⭐ BE-4 (29. 10. 2026): český report — desetinná čárka (jen formát)."""
    return f"{x:.1f}".replace(".", ",")

def _data(lo: float, hi: float, tir: float, std, *, tbr1: float = 1.0,
          gmi: float = 6.4, advanced_extra: dict | None = None):
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": lo, "target_high": hi}}
    if std is not None:
        adv["tir_std_pct"] = std
    adv.update(advanced_extra or {})
    return er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=tir, tbr1_percent=tbr1,
            tar1_percent=max(0.0, 100 - tir - tbr1), below_target_percent=tbr1,
            total_readings=4000, avg_glucose=8.5, sensor_active_percent=95.0,
            gmi_percent=gmi),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )


def _render(data, locale: str = "cs") -> str:
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _exec_tir_kpi(h: str) -> str:
    """Blok hlavní KPI karty TIR v Executive Summary."""
    m = re.search(r'letter-spacing:\.5px">TIR</div>(.*?)</div></div>', h, re.S)
    assert m, "KPI karta TIR v Executive Summary chybí"
    return m.group(1)


def _doc_tir_kpi(h: str) -> str:
    """Blok KPI TIR v lékařském souhrnu."""
    m = re.search(r'text-transform:uppercase">TIR</div>(.*?)</div></div>', h, re.S)
    assert m, "KPI TIR v lékařském souhrnu chybí"
    return m.group(1)


def _tir_card(h: str) -> str:
    m = re.search(r'<div class="mc (\w+)"><div class="ml">Čas v rozmezí \(TIR\)</div>(.*?)</div></div>', h, re.S)
    assert m, "karta „Čas v rozmezí (TIR)“ chybí"
    return m.group(1) + "|" + m.group(2)


# ═════════════════════════════════════════════════════════════════════════════
# CL-NEW-03 — hodnocení TIR jen z mezinárodního čísla
# ═════════════════════════════════════════════════════════════════════════════

def test_cl03_sirsi_vlastni_cil_nehodnoti_vlastni_cislo_proti_70():
    """⭐ DNES SPADNE: cíl 3,9–13,0, TIR 90 %, mezinárodní 50 % ⇒ report 4×
    „Splnuje cil" a „Vyborna kompenzace: TIR 90.0% vyrazne nad cilem 70%"."""
    h = _render(_data(3.9, 13.0, 90.0, 50.0))
    # poznámka lékaře, klíčová zjištění, celkové hodnocení
    assert "TIR 90,0% — splňuje cíl" not in h  # 1432: čárka
    for hodnoceni in ("&#127942; Výborná kompenzace", "&#9989; Dobrá kompenzace",
                      "<strong>Výborná kompenzace:</strong>", "<strong>Dobrá kompenzace:</strong>"):
        assert hodnoceni not in h, hodnoceni
    assert "Mezinárodní TIR (3,9-10,0) 50,0% — pod cílem (>=70%)" in h  # 1432: čárka
    # hlavní KPI: neutrální barva, verdikt jen nad mezinárodním číslem
    kpi = _exec_tir_kpi(h)
    assert "90,0%" in kpi
    assert "#2E7D32" not in kpi and "#C62828" not in kpi and "#F57F17" not in kpi
    # 🟡 D7-2 (6. 10. 2026, S5-25): jeden práh 70 % ⇒ „Nesplnuje cil ≥ 70 %"
    # (dřív třetí stupeň „⚠ Pod cilem" 50–70 %); pojistka CL-NEW-03 beze změny.
    assert "Mezinár. TIR 50,0%: &#10007; Nesplňuje cíl &#8805;&#160;70 %" in kpi
    assert "Pod cílem" not in kpi
    # karta „Klicove metriky": bez citace normy u vlastního rozmezí
    card = _tir_card(h)
    assert card.startswith("blue|")
    assert "Cíl >=70% dle ADA 2024" not in h
    assert "Mezinár. TIR 50,0%: Nesplňuje cíl &#8805;&#160;70 %" in card  # 🟡 D7-2
    assert "Pod cílem" not in card
    # lékařský souhrn: verdikt jmenuje mezinárodní číslo
    doc = _doc_tir_kpi(h)
    # 🟡 D7-2: štítek jako v celém reportu (dřív „POD CILEM" / „OK")
    assert "MEZINÁR. 50,0%: Nesplňuje cíl &#8805;&#160;70 %" in doc and ">OK<" not in doc
    assert "POD CÍLEM" not in doc
    # tabulka: DVA řádky, norma + citace jen u mezinárodního
    assert ('<tr><td>TIR vlastní cíl (3,9–13,0)</td><td>90,0%</td>'
            '<td>&#8212; (bez normy)</td></tr>') in h
    # 🟡 O-1.1 (6. 10. 2026, K-D78-1): řádek pod cílem žlutě `tgtmiss`
    # (dřív oranžové `class="hl"`); pojistka „zvýrazněn jen mezinárodní" beze změny.
    assert ('<tr class="tgtmiss"><td>TIR mezinárodní (3,9–10,0)</td><td>50,0%</td>'
            '<td>>= 70%</td></tr>') in h
    assert '<tr class="hl"><td>TIR mezinárodní' not in h
    assert h.count("Standard: Int. Consensus 2019") == 1
    assert h.index("TIR mezinárodní (3,9–10,0)") < h.index("Standard: Int. Consensus 2019")
    assert "<td>TIR (3,9–13,0)</td>" not in h


def test_cl03_uzsi_vlastni_cil_neni_falesne_pod_cilem():
    """⭐ DNES SPADNE: cíl 3,9–7,8, TIR 40 %, mezinárodní 85 % ⇒ dřív
    „Pod cilem" / „Kompenzace pod cilem" z vlastního (užšího) čísla."""
    h = _render(_data(3.9, 7.8, 40.0, 85.0, gmi=6.3))
    assert "TIR 40,0% — pod cílem" not in h  # 1432: čárka
    assert "Mezinár. TIR 85,0%: &#10003; Splňuje cíl" in _exec_tir_kpi(h)
    # 🟡 D6-5 (5. 10. 2026, S5-01): hlavička bez „Vyborna kompenzace" — jen
    # „cil ≥ 70 % splnen" z mezinárodních 85 % (ne z vlastních 40 %).
    assert "&#9989; Čas v rozmezí 85,0 % (3,9&#8211;10,0) &#8212; cíl &#8805;&#160;70 % splněn" in h
    assert "Kompenzace pod cílem" not in h
    assert '<tr><td>TIR vlastní cíl (3,9–7,8)</td>' in h
    assert '<tr ><td>TIR mezinárodní (3,9–10,0)</td><td>85,0%</td>' in h


def test_cl03_chybi_mezinarodni_tir_nelze_hodnotit():
    """⭐ DNES SPADNE: starý uložený report bez ``tir_std_pct`` + vlastní cíl ⇒
    dřív „Splnuje cil" z vlastního čísla. Teď „nelze hodnotit" (DK11)."""
    h = _render(_data(3.9, 13.0, 90.0, None))
    assert "Splňuje cíl" not in _exec_tir_kpi(h)
    assert "Bez hodnocení (chybí mezinárodní TIR)" in _exec_tir_kpi(h)
    assert "BEZ HODNOCENÍ" in _doc_tir_kpi(h)
    assert "Kompenzaci podle TIR nelze hodnotit" in h
    assert "Mezinárodní TIR není v tomto reportu k dispozici" in h
    assert "&#127942; Výborná kompenzace" not in h
    assert "<strong>Výborná kompenzace:</strong>" not in h


def test_cl03_dobry_tir_jen_kdyz_mezinarodni_splnuje():
    """⭐ DNES SPADNE: při TBR > 4 % psalo hodnocení „Dobry TIR, ale hypo…"
    u JAKÉHOKOLI TIR (i 40 %).

    ⭐ B18 (2. 10. 2026, runbook B18.3): pod 3,9 ≥ 4 % je nově
    „Zvýšené hypoglykemické riziko" (konsenzus) — větev „(Dobry TIR, ale)
    hypo zatez nad cilem" zanikla. Ochrana CL-NEW-03 („Dobry TIR" se nesmí
    objevit) platí dál, pro oba TIR."""
    h = _render(_data(3.9, 10.0, 40.0, 40.0, tbr1=6.0))
    assert "Dobrý TIR" not in h
    assert "&#9888;&#65039; Zvýšené hypoglykemické riziko" in h
    h2 = _render(_data(3.9, 10.0, 80.0, 80.0, tbr1=6.0))
    assert "Dobrý TIR" not in h2
    assert "&#9888;&#65039; Zvýšené hypoglykemické riziko" in h2


def test_cl03_noc_den_a_vikend_u_vlastniho_cile_bez_barvy_hodnoceni():
    adv = {"night_stats": {"tir_percent": 95.0, "reading_count": 500, "tbr1_percent": 0.0},
           "day_stats": {"tir_percent": 30.0, "reading_count": 900, "tbr1_percent": 0.0}}
    h = _render(_data(3.9, 13.0, 90.0, 50.0, advanced_extra=adv))
    for m in re.finditer(r'font-size:28px;font-weight:800;color:(#[0-9A-F]{6})">[\d.,]+% <span', h):
        assert m.group(1) == "#546E7A"


@pytest.mark.parametrize("tir", [90.0, 65.0, 40.0])
def test_cl03_standardni_cil_beze_zmeny(tir):
    """Regrese: 3,9–10,0 ⇒ hlavní TIR JE mezinárodní ⇒ texty jako dřív
    (ověřeno i byte-porovnáním se starým modulem, viz záznam N3)."""
    h = _render(_data(3.9, 10.0, tir, tir))
    # 🟡 O-1.1 (6. 10. 2026, K-D78-1): pod cílem žlutě `tgtmiss` (dřív `class="hl"`).
    hl = 'class="tgtmiss"' if tir < 70 else ''
    assert f'<tr {hl}><td>TIR (3,9–10,0)</td><td>{_cz1(tir)}%</td><td>>= 70%</td></tr>' in h
    assert '<tr class="hl"><td>TIR (' not in h
    # 🟡 D6-9: dřív "Cil >=70% dle ADA 2024" — ruční ADA 2024 → cit(L4-01).
    assert "Cíl >=70%<sup" in h and "dle ADA 2024" not in h
    assert "TIR vlastní cíl" not in h and "Mezinár." not in h
    _tir_cs = f"{tir:.1f}".replace(".", ",")  # 1432: poznámka s desetinnou čárkou
    if tir >= 70:
        assert f"TIR {_tir_cs}% — splňuje cíl (>=70%)" in h
        assert "&#10003; Splňuje cíl" in _exec_tir_kpi(h)
    else:
        assert f"TIR {_tir_cs}% — pod cílem" in h


@pytest.mark.parametrize("args", [(3.9, 13.0, 90.0, 50.0), (3.9, 13.0, 90.0, None),
                                  (3.9, 7.8, 40.0, 85.0)])
def test_cl03_en_render_bez_cestiny(args):
    """⭐ DNES SPADNE (nové texty bez fragmentu by v EN zůstaly česky)."""
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits as hits

    h = _render(_data(*args), "en")
    assert hits(h) == []
    if args[3] is not None:
        assert "Intl. TIR" in h and "TIR international (3.9–10.0)" in h


# ═════════════════════════════════════════════════════════════════════════════
# CL-NEW-04 — denní wellness jen při pokrytí CGM ≥ 70 %
# ═════════════════════════════════════════════════════════════════════════════

class _CgmRow:
    __slots__ = ("value", "timestamp")

    def __init__(self, value, timestamp):
        self.value = value
        self.timestamp = timestamp


class _Res:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)


class _FakeDb:
    def __init__(self, cgm):
        self._cgm = list(cgm)

    async def execute(self, stmt):
        s = str(stmt)
        if "glucose_readings" in s:
            return _Res(self._cgm)
        return _Res([])


def _period(y, m, d, days):
    to_local = datetime(y, m, d, tzinfo=er.REPORT_TZ)
    return er.prague_period_start(to_local, days), to_local.astimezone(UTC)


def _den(y, m, d, n, value=6.0, krok_min=5):
    """``n`` měření od místní půlnoci dne s kadencí ``krok_min``."""
    start = datetime(y, m, d, tzinfo=er.REPORT_TZ)
    return [_CgmRow(value, start + timedelta(minutes=krok_min * i)) for i in range(n)]


def _ws(rows, period):
    return asyncio.run(er.calc_wellness_scores(1, _FakeDb(rows), *period))


def test_cl04_den_s_jedinym_merenim_neni_100():
    """⭐ DNES SPADNE (audit harness: 1 CGM 6,0 ⇒ ``score 100``)."""
    s = _ws(_den(2026, 7, 15, 1), _period(2026, 7, 16, 1))
    assert len(s) == 1, "den se nesmí ztratit — graf ukáže „bez hodnocení“"
    d = s[0]
    assert d["score"] is None
    assert d["unavailable"] is True and d["unavailable_reason"] == "low_coverage"
    assert d["coverage_pct"] < 70
    assert d["is_red_flag"] is False


def test_cl04_plny_den_skore_jako_driv():
    """Regrese: plný den (288 měření) ⇒ vzorec beze změny (bez Garminu:
    (40 + 30) / 70 × 100 = 100)."""
    s = _ws(_den(2026, 7, 15, 288), _period(2026, 7, 16, 1))
    assert s[0]["score"] == 100 and s[0]["unavailable"] is False
    assert s[0]["coverage_pct"] == 100.0


def test_cl04_nevyhodnoceny_den_s_hodnotou_pod_3_zustane_red_flag():
    """Rozhodnutí majitele: red flag z procent na nevyhodnoceném dni ne,
    ALE hodnota < 3,0 mmol/L v datech se ⛔ neschová."""
    rows = _den(2026, 7, 15, 3)
    rows[1].value = 2.8
    d = _ws(rows, _period(2026, 7, 16, 1))[0]
    assert d["score"] is None
    assert d["is_red_flag"] is True
    assert d["red_flag_reason"] == "severe_hypo_unevaluated_day"
    assert d["severe_hypo_in_data"] is True


def test_cl04_hranice_70_procent():
    """70 % dne (stejná funkce jako denní profily).

    B21 (2. 10. 2026, B21.2): pokrytí se měří ČASEM (`gs.pokryti_casem`,
    čtení zastupuje ±7,5 min k sousedům), ne počtem. ``n`` čtení po 5 min od
    půlnoci pokryje 5 n + 2,5 min (první čtení v 00:00 nemá čas před
    půlnocí, poslední zastupuje 7,5 min dopředu). 202 ⇒ 1 012,5 min = 70,3 %
    ⇒ vyhodnotit; 201 ⇒ 1 007,5 min = 69,97 % ⇒ zobrazí se „70,0 %" a den se
    vyhodnotí (rozhoduje zaokrouhlené pokrytí, jako dřív); 200 ⇒ 1 002,5 min
    = 69,6 % ⇒ ne."""
    assert _ws(_den(2026, 7, 15, 202), _period(2026, 7, 16, 1))[0]["score"] is not None
    assert _ws(_den(2026, 7, 15, 201), _period(2026, 7, 16, 1))[0]["score"] is not None
    assert _ws(_den(2026, 7, 15, 200), _period(2026, 7, 16, 1))[0]["score"] is None


def test_cl04_den_zmeny_casu_s_plnym_pokrytim_se_vyhodnoti():
    """29. 3. 2026 má 23 h ⇒ 276 měření = plné pokrytí ⇒ vyhodnotit."""
    s = _ws(_den(2026, 3, 29, 276), _period(2026, 3, 30, 1))
    assert s[0]["date"] == "2026-03-29" and s[0]["score"] is not None


def test_cl04_render_prumer_jen_z_vyhodnocenych_a_sedy_den():
    """⭐ DNES SPADNE (starý render: průměr přes ``score`` ⇒ TypeError nad None
    / nevyhodnocený den v průměru)."""
    ws = [
        {"date": "2026-09-01", "score": 80, "tir_pct": 90.0, "is_red_flag": False,
         "max_points": 70, "has_wearable": False, "coverage_pct": 98.0,
         "unavailable": False, "severe_hypo_in_data": False},
        {"date": "2026-09-02", "score": None, "tir_pct": 100.0, "is_red_flag": True,
         "red_flag_reason": "severe_hypo_unevaluated_day", "max_points": 70,
         "has_wearable": False, "coverage_pct": 1.0, "unavailable": True,
         "unavailable_reason": "low_coverage", "severe_hypo_in_data": True},
    ]
    adv = {"wellness_scores": ws, "red_flag_count": 1, "red_flag_days": ["2026-09-02"]}
    h = _render(_data(3.9, 10.0, 80.0, 80.0, advanced_extra=adv))
    assert "Průměrné score: <b>80</b>" in h
    assert "&#9898; Dny bez hodnocení: <b>1</b> (09-02)" in h
    assert "je v datech hodnota pod 3,0 mmol/L" in h
    assert "x.score==null?[0,100]:x.score" in h        # šedý sloupec, ne 100
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits as hits
    assert hits(_render(_data(3.9, 10.0, 80.0, 80.0, advanced_extra=adv), "en")) == []


def test_cl04_zadny_vyhodnoceny_den_prumer_pomlcka():
    ws = [{"date": "2026-09-02", "score": None, "tir_pct": 100.0, "is_red_flag": False,
           "max_points": 70, "has_wearable": False, "coverage_pct": 1.0,
           "unavailable": True, "severe_hypo_in_data": False}]
    h = _render(_data(3.9, 10.0, 80.0, 80.0, advanced_extra={"wellness_scores": ws}))
    assert "Průměrné score: <b>&#8212;</b>" in h


# ═════════════════════════════════════════════════════════════════════════════
# K2 — zotavení z hypa přes mezeru v datech
# ═════════════════════════════════════════════════════════════════════════════

def _r(ts, v):
    return SimpleNamespace(timestamp=ts, value=v)


def _hypo_event(start, dur=15):
    return {"start": start.isoformat(), "duration_min": dur}


def test_k2_zotaveni_pres_den_bez_dat_je_nezname():
    """⭐ DNES SPADNE (audit proof: 15min hypo + den bez dat ⇒ 1440)."""
    t0 = datetime(2026, 7, 15, 2, 0, tzinfo=UTC)
    rd = [_r(t0 + timedelta(minutes=5 * i), 3.3) for i in range(4)]
    rd += [_r(t0 + timedelta(days=1, minutes=15), 6.0),
           _r(t0 + timedelta(days=1, minutes=20), 6.2)]
    ev = [_hypo_event(t0)]
    er._add_recovery_times(ev, rd)
    assert ev[0]["recovery_time_min"] is None
    assert ev[0]["recovery_unknown_gap"] is True


def test_k2_mezera_mezi_dvema_potvrzujicimi_body():
    t0 = datetime(2026, 7, 15, 2, 0, tzinfo=UTC)
    rd = [_r(t0 + timedelta(minutes=5 * i), 3.3) for i in range(4)]
    rd += [_r(t0 + timedelta(minutes=20), 4.5), _r(t0 + timedelta(minutes=80), 5.0)]
    ev = [_hypo_event(t0)]
    er._add_recovery_times(ev, rd)
    assert ev[0]["recovery_time_min"] is None and ev[0]["recovery_unknown_gap"] is True


def test_k2_souvisla_data_beze_zmeny():
    """Regrese: souvislá data ⇒ číslo jako dřív (nadir → druhý bod ≥ 4,0)."""
    t0 = datetime(2026, 7, 15, 2, 0, tzinfo=UTC)
    vals = [3.5, 3.2, 3.0, 3.4, 3.8, 4.2, 4.6, 5.0]
    rd = [_r(t0 + timedelta(minutes=5 * i), v) for i, v in enumerate(vals)]
    ev = [_hypo_event(t0)]
    er._add_recovery_times(ev, rd)
    assert ev[0]["recovery_time_min"] == 20          # nadir 10. min → 30. min
    assert ev[0]["recovery_unknown_gap"] is False


def test_k2_mezera_presne_20_min_se_jeste_pocita():
    t0 = datetime(2026, 7, 15, 2, 0, tzinfo=UTC)
    rd = [_r(t0, 3.0), _r(t0 + timedelta(minutes=20), 4.5), _r(t0 + timedelta(minutes=25), 4.8)]
    ev = [_hypo_event(t0)]
    er._add_recovery_times(ev, rd)
    assert ev[0]["recovery_time_min"] == 25 and ev[0]["recovery_unknown_gap"] is False


def test_k2_hranice_shodna_s_metrikami_jidel():
    from services import meal_protocol_service as mps

    assert er.RECOVERY_MAX_GAP_MIN == mps.METRIKY_MAX_MEZERA_MIN


# ═════════════════════════════════════════════════════════════════════════════
# SO-NEW-01 — odvolání diagnostického souhlasu a jmenovka v dávce
# ═════════════════════════════════════════════════════════════════════════════

class _Sess:
    def __init__(self, on_execute=None, rows=()):
        self._on = on_execute
        self._rows = list(rows)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def execute(self, _stmt):
        if self._on:
            self._on()
        return SimpleNamespace(all=lambda: list(self._rows))


async def test_so01_granted_z_cache_se_po_awaitu_overi_znovu(monkeypatch):
    """⭐ DNES SPADNE (audit ``proof_privacy.py`` LOG02_cached_race ⇒ ``[101]``):
    A v cache „granted", B neznámý ⇒ dotaz do DB; během něj A odvolá ⇒
    A nesmí dostat jmenovku."""
    import database
    from utils import logging_telemetry as lt

    a, b = 910101, 910102
    lt.invalidate_consent_cache()
    lt._store_consent({a: True})
    monkeypatch.setattr(database, "AsyncSessionLocal",
                        lambda: _Sess(lambda: lt.on_consent_revoked(a), [(b, "revoked", 1)]))
    try:
        assert await lt._resolve_consented_users({a, b}) == set()
    finally:
        lt.invalidate_consent_cache()


async def test_so01_bez_odvolani_granted_z_cache_zustava(monkeypatch):
    import database
    from utils import logging_telemetry as lt

    a, b = 910111, 910112
    lt.invalidate_consent_cache()
    lt._store_consent({a: True})
    monkeypatch.setattr(database, "AsyncSessionLocal",
                        lambda: _Sess(None, [(b, "granted", 1)]))
    try:
        assert await lt._resolve_consented_users({a, b}) == {a, b}
    finally:
        lt.invalidate_consent_cache()


def test_so01_flush_prefiltruje_tesne_pred_zapisem(monkeypatch):
    """⭐ DNES SPADNE: odvolání PO rozhodnutí o souhlasu, ale PŘED zápisem
    (typicky invalidace po commitu odvolání) ⇒ řádek dřív nesl jmenovku."""
    import database
    import repositories.app_error_log_repo as repo_mod
    from utils import logging_telemetry as lt

    uid = 910121
    lt.invalidate_consent_cache()
    lt._store_consent({uid: True})
    zapsano = {}

    class _WSess:
        async def __aenter__(self):
            lt.on_consent_revoked(uid)    # odvolání dosedne při otevírání session
            return self

        async def __aexit__(self, *a):
            return False

        async def commit(self):
            pass

        async def rollback(self):
            pass

    class _Repo:
        def __init__(self, db):
            pass

        async def upsert_system_rows(self, rows):
            zapsano["rows"] = rows
            return len(rows)

    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: _WSess())
    monkeypatch.setattr(repo_mod, "AppErrorLogRepository", _Repo)
    lt.collector.drain()
    lt.telemetry_processor(None, "error", {"logger": "routers.n3", "event": "n3.test_failed",
                                           "error_type": "ValueError", "user_id": uid})
    try:
        asyncio.run(lt.flush_once())
        assert zapsano.get("rows"), "řádek chyby se musí zapsat vždy"
        assert all(r["user_id"] is None for r in zapsano["rows"])
    finally:
        lt.invalidate_consent_cache()
        lt.collector.drain()


@pytest.mark.db
async def test_so01_revoke_smaze_pamet_souhlasu_znovu_po_commitu(db, test_user, monkeypatch):
    """⭐ DNES SPADNE (nová varianta z ověření D): ``revoke`` zahodí paměť
    PŘED commitem; flush, který se v tom okně zeptá DB, vidí ještě „granted"
    a uloží ho do cache na 300 s. Po opravě se paměť smaže znovu PO commitu."""
    import services.consent_service as cs
    from utils import logging_telemetry as lt

    uid = test_user.id
    purpose = "analytics_diagnostics"

    async def _no_active(self, *_a, **_k):
        return None

    monkeypatch.setattr(cs.ConsentService, "_active_version", _no_active)
    await cs.ConsentService(db).grant(user_id=uid, purpose=purpose)
    lt.invalidate_consent_cache()
    puvodni = cs.purge_diagnostics_for_user

    async def _purge_a_souběžny_flush(sess, user_id):
        n = await puvodni(sess, user_id)
        # flush telemetrie v okně mezi invalidací a commitem: DB (READ
        # COMMITTED) ještě vrací „granted", generace sedí ⇒ uloží se do cache
        assert lt._store_consent({user_id: True}, expected_gen=lt._consent_generation())
        return n

    monkeypatch.setattr(cs, "purge_diagnostics_for_user", _purge_a_souběžny_flush)
    try:
        await cs.ConsentService(db).revoke(user_id=uid, purpose=purpose)
        granted, _ = lt._cached_consent({uid})
        assert uid not in granted, "po commitu odvolání zůstal v paměti „granted“"
    finally:
        lt.invalidate_consent_cache()


# ═════════════════════════════════════════════════════════════════════════════
# SO-NEW-02 — nečitelná složka při mazání
# ═════════════════════════════════════════════════════════════════════════════

def _strom(tmp_path):
    koren = tmp_path / "123"
    (koren / "medical_docs").mkdir(parents=True)
    for p in (koren / "a.webp", koren / "medical_docs" / "b.bin",
              koren / "medical_docs" / "c.bin"):
        p.write_bytes(b"x")
    return koren


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0,
                    reason="root čte i adresář s právy 000")
def test_so02_necitelny_adresar_neni_nula(tmp_path):
    """⭐ DNES SPADNE (auditní reprodukce na skutečném FS: ``(0, 0)``)."""
    from services.data_subject_service import _smaz_strom

    koren = _strom(tmp_path)
    os.chmod(koren / "medical_docs", 0)
    try:
        smazano, zbylo = _smaz_strom(str(koren))
        assert smazano == 1
        assert zbylo >= 1, "soubory pacienta zůstaly, ale funkce hlásí 0"
        assert koren.exists()
    finally:
        os.chmod(koren / "medical_docs", stat.S_IRWXU)


def test_so02_chyba_vyctu_adresare_se_pocita(tmp_path, monkeypatch):
    """⭐ DNES SPADNE (auditní varianta: ``os.scandir`` → PermissionError)."""
    from services.data_subject_service import _smaz_strom

    koren = _strom(tmp_path)
    puvodni = os.scandir
    zakazane = str(koren / "medical_docs")

    def _scandir(path="."):
        if os.fspath(path) == zakazane:
            raise PermissionError(13, "Permission denied", zakazane)
        return puvodni(path)

    monkeypatch.setattr(os, "scandir", _scandir)
    smazano, zbylo = _smaz_strom(str(koren))
    assert zbylo >= 1


def test_so02_citelny_strom_beze_zmeny(tmp_path):
    from services.data_subject_service import _smaz_strom

    koren = _strom(tmp_path)
    assert _smaz_strom(str(koren)) == (3, 0)
    assert not koren.exists()
    assert _smaz_strom(str(tmp_path / "neexistuje")) == (0, 0)


# ═════════════════════════════════════════════════════════════════════════════
# SO-NEW-03 — soubory mimo koš ⇒ značka odloženého mazání
# ═════════════════════════════════════════════════════════════════════════════

class _SpionLogu:
    def __init__(self):
        self.errory: list[tuple[str, dict]] = []

    def error(self, udalost, **kw):
        self.errory.append((udalost, kw))

    def warning(self, *a, **k):
        return None

    def info(self, *a, **k):
        return None

    def exception(self, udalost, **kw):
        self.errory.append((udalost, kw))


def _kos():
    from config import settings

    return os.path.join(settings.upload_dir, ".trash")


def _znacky(uid):
    k = _kos()
    return [n for n in os.listdir(k) if n.startswith(f"{uid}-") and n.endswith(".odlozeno")] \
        if os.path.isdir(k) else []


@pytest.fixture
def denik(monkeypatch, tmp_path):
    from services import erasure_ledger

    cesta = tmp_path / "erasure_ledger.jsonl"
    monkeypatch.setattr(erasure_ledger, "cesta_deniku", lambda: cesta)
    return cesta


def _zapis(cesta: str, obsah: bytes = b"data") -> None:
    with open(cesta, "wb") as fh:
        fh.write(obsah)


async def _user(db, jmeno):
    from models.user import User
    from utils.security import hash_password

    u = User(email=f"{jmeno}@glucobite.local", username=jmeno,
             hashed_password=hash_password("N3Test123!"), is_active=True)
    db.add(u)
    await db.flush()
    return u


@pytest.mark.db
async def test_so03_presun_i_mazani_selze_znacka_a_uklid(db, monkeypatch, denik):
    """⭐ DNES SPADNE: přesun do koše selže (jiný disk / práva) a pak ani
    mazání z místa ⇒ soubory smazaného účtu zůstaly NAVŽDY (úklid prochází
    jen koš). Po opravě: značka v koši ⇒ týdenní úklid (stáří ≥ 24 h, účet
    neexistuje) soubory dočistí a značku odstraní."""
    from config import settings
    from services import data_subject_service as dss

    u = await _user(db, f"n3_so03_{uuid.uuid4().hex[:8]}")
    uid = u.id
    zaklad = os.path.join(settings.upload_dir, str(uid))
    os.makedirs(os.path.join(zaklad, "medical_docs"), exist_ok=True)
    for c in (os.path.join(zaklad, "foto.webp"), os.path.join(zaklad, "medical_docs", "z.bin")):
        _zapis(c)

    def _presun_nejde(_uid):
        raise OSError(18, "Invalid cross-device link")

    puvodni_remove = os.remove

    def _remove_nejde(p, *a, **k):
        if os.fspath(p).startswith(zaklad + os.sep):
            raise PermissionError(13, "Permission denied", p)
        return puvodni_remove(p, *a, **k)

    spion = _SpionLogu()
    monkeypatch.setattr(dss, "logger", spion)
    monkeypatch.setattr(dss, "_presun_do_kose", _presun_nejde)
    monkeypatch.setattr(os, "remove", _remove_nejde)
    try:
        vysledek = await dss.DataSubjectService(db).hard_delete(u)
        assert vysledek["files_cleanup_pending"] >= 1
        monkeypatch.setattr(os, "remove", puvodni_remove)   # porucha pominula
        assert len(_znacky(uid)) == 1, "po selhání nezůstala stvrzenka v koši"
        assert vysledek["files_cleanup_scheduled"] == "deferred_marker"
        # čerstvá značka (< 24 h) se nezpracuje
        out = await dss.uklid_kose(db)
        assert os.path.exists(zaklad) and out["ponechano_cerstve"] >= 1
        # za 25 h: účet neexistuje ⇒ soubory pryč, značka pryč
        out = await dss.uklid_kose(db, ted=datetime.now(UTC) + timedelta(hours=25))
        assert not os.path.exists(zaklad), "úklid soubory smazaného účtu nenašel"
        assert _znacky(uid) == []
        assert out["znacky_vyrizeno"] == 1 and out["smazano"] >= 2
    finally:
        monkeypatch.setattr(os, "remove", puvodni_remove)
        shutil.rmtree(zaklad, ignore_errors=True)
        for n in _znacky(uid):
            os.remove(os.path.join(_kos(), n))


@pytest.mark.db
async def test_so03_znacka_ziveho_uctu_nic_nesmaze(db, monkeypatch):
    """Pojistka: značka, jejíž uid v ``users`` JE (typicky po obnově starší
    zálohy DB), ⛔ nesmaže nic a hlásí ERROR."""
    from config import settings
    from services import data_subject_service as dss

    u = await _user(db, f"n3_so03_zivy_{uuid.uuid4().hex[:8]}")
    zaklad = os.path.join(settings.upload_dir, str(u.id))
    os.makedirs(zaklad, exist_ok=True)
    _zapis(os.path.join(zaklad, "foto.webp"))
    os.makedirs(_kos(), exist_ok=True)
    stara = (datetime.now(UTC) - timedelta(days=3)).strftime("%Y%m%dT%H%M%S%f")
    znacka = os.path.join(_kos(), f"{u.id}-{stara}.odlozeno")
    _zapis(znacka, b"")
    spion = _SpionLogu()
    monkeypatch.setattr(dss, "logger", spion)
    try:
        out = await dss.uklid_kose(db)
        assert os.path.exists(os.path.join(zaklad, "foto.webp"))
        assert os.path.exists(znacka)
        assert out["ponechano_zivy_ucet"] >= 1
        assert any(ev == "account.trash_of_live_account_kept" for ev, _ in spion.errory)
    finally:
        shutil.rmtree(zaklad, ignore_errors=True)
        if os.path.exists(znacka):
            os.remove(znacka)


def test_so03_znacka_je_rozpoznana_ne_neznama_polozka():
    from services.data_subject_service import _rozeber_polozku_kose

    uid, cas = _rozeber_polozku_kose("42-20260928T010203000004.odlozeno")
    assert uid == 42 and cas.year == 2026
    assert _rozeber_polozku_kose("42-20260928T010203000004.jinak") is None


# ═════════════════════════════════════════════════════════════════════════════
# Úplný render z DB (CZ + EN): vlastní cíl, řídký den, hypo s mezerou
# ═════════════════════════════════════════════════════════════════════════════

async def _seed_n3(db, uid: int, *, days: int = 26):
    from models.glucose_reading import GlucoseReading
    from models.user_profile import UserProfile

    db.add(UserProfile(user_id=uid, target_low=3.9, target_high=13.0))
    today = datetime.now(er.REPORT_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    ridky = (today - timedelta(days=5)).date()
    mezera = (today - timedelta(days=8)).date()
    t = today - timedelta(days=days)
    rows = []
    i = 0
    while t < today:
        loc = t.astimezone(er.REPORT_TZ)
        v = round(9.0 + 3.5 * ((loc.hour % 12) / 12.0), 1)      # ~9–12,5 ⇒ vlastní TIR ≫ mezinárodní
        vloz = True
        if loc.date() == ridky:
            vloz = (loc.hour, loc.minute) in {(12, 0), (12, 5), (12, 10)}
            if (loc.hour, loc.minute) == (12, 5):
                v = 2.8
        elif loc.date() == mezera and 2 <= loc.hour < 6:
            vloz = loc.hour == 2 and loc.minute < 30
            v = 3.2
        if vloz:
            rows.append(GlucoseReading(
                user_id=uid, value=v, timestamp=t.astimezone(UTC), source="dexcom",
                idempotency_key=f"n3-{uid}-{i}", is_calibration=False, is_deleted=False))
        i += 1
        t += timedelta(minutes=5)
    db.add_all(rows)
    await db.flush()
    return ridky, mezera


@pytest.mark.db
async def test_uplny_render_z_db_cz_en(db, test_user):
    """⭐ DNES SPADNE. Celá cesta build → render, česky i anglicky:
    vlastní cíl 3,9–13,0 (hlavní TIR vysoko, mezinárodní nízko), den se třemi
    měřeními (jedno 2,8) a noční hypo, po kterém senzor 3,5 h neměřil."""
    from models.report_token import ReportToken

    ridky, mezera = await _seed_n3(db, test_user.id)
    data = await er.build_report_data(test_user, 21, db)
    adv = data.advanced
    ws = {w["date"]: w for w in adv["wellness_scores"]}
    d = ws[ridky.isoformat()]
    assert d["score"] is None and d["is_red_flag"] is True
    assert ridky.isoformat() in adv["wellness_unavailable_days"]
    ir = adv["ir_modifier_data"]
    assert ir["good_days_count"] + ir["bad_days_count"] == sum(
        1 for w in adv["wellness_scores"] if w["score"] is not None)
    hyp = [e for e in adv["hypo_events"] if e.get("start_date_local", "").endswith(
        mezera.strftime("%d.%m.")) or mezera.isoformat() in e.get("start", "")]
    assert any(e.get("recovery_unknown_gap") for e in adv["hypo_events"]), hyp
    assert adv["hypo_recovery_stats"]["unknown_gap_count"] >= 1
    assert all((e.get("recovery_time_min") or 0) < 200 for e in adv["hypo_events"])

    rt = ReportToken(user_id=test_user.id, period_days=21, token="n" * 32,
                     expires_at=datetime.now(UTC) + timedelta(days=1))
    cz = await rh._build_report_artifact(rt, "cs", db)
    assert "TIR vlastní cíl (3,9–13,0)" in cz and "TIR mezinárodní (3,9–10,0)" in cz
    assert "Cíl >=70% dle ADA 2024" not in cz
    assert "&#9898; Dny bez hodnocení:" in cz
    assert "Bez konce v datech:" in cz  # OPR-3 K-N1: text B20.6 (3. 10. 2026)
    en = await rh._build_report_artifact(rt, "en", db)
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits as hits
    assert hits(en) == []
    assert "TIR own target (3.9–13.0)" in en and "Days not scored:" in en
    assert "No end in the data:" in en  # OPR-3 K-N1: text B20.6 (3. 10. 2026)

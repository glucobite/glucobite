"""⭐ R-1.2 (6. 10. 2026) — N-1 (P2) šipka TIR „vs předchozí měsíc" stejným
měřítkem + DO-15 pojmenovaný základ srovnání u GMI / CV / TDD.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-R-1-TEXTY-REPORTU-2026-10-06.md``
oddíl „### R-1.2".

* **Dnes** (HEAD): ``prev_tir`` z 12měsíčního trendu je VŽDY mezinárodní
  3,9–10,0, ale šipka ho odečítala od TIR za cílem PACIENTA ⇒ vlastní cíl
  3,6–9,0 (TIR 60 %, mezinárodní 75 %, minulý měsíc 75 %) ukázal
  „↓ -15.0 % vs predchozi mesic", i když se mezinárodní TIR nezměnil.
  Jednotka „%" místo p. b., základ srovnání nepojmenovaný (DO-15: plete se
  s „vs. predchozi obdobi" M204).
* **Po opravě:** vlastní cíl ⇒ mezinárodní TIR období (``tir_std_pct``) proti
  předchozímu kalendářnímu měsíci, „p. b. vs predchozi kalendarni mesic
  (mezinarodni)"; bez ``tir_std_pct`` ⇒ bez šipky; standard ⇒ stejné číslo,
  jen p. b. a základ; GMI / CV / TDD „vs predchozi kalendarni mesic".

Každý test „dnes spadne → po opravě projde". Bez DB (``_build_html``).
Čísla, prahy, barvy a ``export_report`` beze změny.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

UTC = timezone.utc


def _mesic(label: str, tir: float) -> dict:
    return {"has_data": True, "month_label": label, "tir": tir, "gmi": 7.4, "cv": 30.0,
            "avg_glucose": 8.0, "tdd": 60.0, "hypo_count": 1, "low_coverage": False,
            "coverage_pct": 95.0}


def _blok(tir: float) -> dict:
    return {"tir_percent": tir, "tbr1_percent": 1.0, "tbr2_percent": 0.0,
            "tar1_percent": 99.0 - tir, "avg_cgm": 8.0, "reading_count": 500,
            "below_target_percent": 1.0, "min_cgm": 4.2}


def _render(*, lo: float, hi: float, tir: float, tir_std: float | None,
            prev_tir: float, locale: str = "cs") -> str:
    """``tir`` = TIR za cílem pacienta, ``tir_std`` = mezinárodní TIR období,
    ``prev_tir`` = mezinárodní TIR předchozího kalendářního měsíce (trend)."""
    now = datetime.now(UTC)
    adv = {
        "user_profile": {"target_low": lo, "target_high": hi, "weight_kg": 70},
        "night_stats": _blok(tir), "day_stats": _blok(tir), "late_evening_stats": _blok(tir),
        "trend": {"has_historical": True, "tir_scale": {"low": 3.9, "high": 10.0},
                  "monthly": [_mesic("2026-08", prev_tir), _mesic("2026-09", prev_tir),
                              _mesic("2026-10", prev_tir)]},
    }
    if tir_std is not None:
        adv["tir_std_pct"] = tir_std
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=tir, tbr1_percent=1.0, tar1_percent=99.0 - tir,
            below_target_percent=1.0, total_readings=4000, avg_glucose=8.0,
            sd_glucose=2.4, cv_percent=33.0, sensor_active_percent=95.0,
            gmi_percent=7.0, gmi_mmolmol=53.0),
        insulin=er.ReportInsulinData(isf_estimates=[], avg_tdd=50.0,
                                     avg_rapid_daily=35.0, avg_slow_daily=15.0),
        quality=er.ReportDataQuality(period_days=14),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


_KARTA_TIR = re.compile(r'<div class="mc [^"]*"><div class="ml">[^<]*\(TIR\)</div>')
#: řádek šipky pod kartou (TIR / GMI / CV / TDD)
_RADEK_SIPKY = re.compile(r'margin-top:3px">([^<]*)</div>')


def _karta_tir(html: str) -> str:
    m = _KARTA_TIR.search(html)
    assert m, "karta TIR nenalezena"
    konec = html.find('<div class="mc ', m.end())
    return html[m.start():konec]


def _sipka_tir(html: str) -> str | None:
    radky = _RADEK_SIPKY.findall(_karta_tir(html))
    assert len(radky) <= 1, radky
    return radky[0] if radky else None


VLASTNI = {"lo": 3.6, "hi": 9.0, "tir": 60.0}
STANDARD = {"lo": 3.9, "hi": 10.0}


# ── vlastní cíl: stejné měřítko ─────────────────────────────────────────────

@pytest.mark.parametrize("locale", ["cs", "en"])
def test_r1_2_vlastni_cil_stejny_mezinarodni_tir_bez_poklesu_2026_10_06(locale):
    """Dnes spadne: „↓ -15.0 % vs predchozi mesic" (60 za cílem − 75 mezinárodně)."""
    s = _sipka_tir(_render(**VLASTNI, tir_std=75.0, prev_tir=75.0, locale=locale))
    assert s is not None
    assert s.startswith("→"), s
    assert "↓" not in s and "↑" not in s and "15" not in s, s
    if locale == "cs":
        assert s == "→ vs předchozí kalendářní měsíc (mezinárodní)", s
    else:
        assert s == "→ vs previous calendar month (international)", s


def test_r1_2_vlastni_cil_rozdil_mezinarodniho_tir_v_pb_cs_2026_10_06():
    """Dnes spadne: „↓ -15.0 % vs predchozi mesic" místo −3,0 p. b. mezinárodně."""
    s = _sipka_tir(_render(**VLASTNI, tir_std=72.0, prev_tir=75.0))
    assert s is not None
    assert re.fullmatch(r"↓ -3,0\s+p\. b\. vs předchozí kalendářní měsíc \(mezinárodní\)", s), s
    assert "%" not in s and "-15" not in s


def test_r1_2_vlastni_cil_rozdil_mezinarodniho_tir_v_pp_en_2026_10_06():
    """Dnes spadne: „↓ -15.0 % vs previous month"."""
    html = _render(**VLASTNI, tir_std=72.0, prev_tir=75.0, locale="en")
    s = _sipka_tir(html)
    assert s is not None
    assert re.fullmatch(r"↓ -3\.0\s+pp vs previous calendar month \(international\)", s), s
    assert _czech_hits(_karta_tir(html)) == []
    assert "," not in re.sub(r"<[^>]+>", " ", s)


@pytest.mark.parametrize("locale", ["cs", "en"])
def test_r1_2_vlastni_cil_bez_mezinarodniho_tir_bez_sipky_2026_10_06(locale):
    """Dnes spadne: starší report bez ``tir_std_pct`` ⇒ šipka ze dvou měřítek.
    DK11: neznámé ≠ „beze změny" ⇒ ani „→"."""
    karta = _karta_tir(_render(**VLASTNI, tir_std=None, prev_tir=75.0, locale=locale))
    assert _RADEK_SIPKY.findall(karta) == [], karta
    assert "vs předchozí" not in karta and "vs previous" not in karta


# ── standardní cíl: stejné číslo, jednotka p. b. a základ ───────────────────

def test_r1_2_standard_sipka_dal_v_pb_cs_2026_10_06():
    """Dnes spadne: „↑ +5.0 % vs predchozi mesic" (jednotka %, bez základu)."""
    s = _sipka_tir(_render(**STANDARD, tir=80.0, tir_std=80.0, prev_tir=75.0))
    assert s is not None
    assert re.fullmatch(r"↑ \+5,0\s+p\. b\. vs předchozí kalendářní měsíc", s), s
    assert "mezinarodni" not in s


def test_r1_2_standard_sipka_dal_v_pp_en_2026_10_06():
    """Dnes spadne: „↑ +5.0 % vs previous month"."""
    html = _render(**STANDARD, tir=80.0, tir_std=80.0, prev_tir=75.0, locale="en")
    s = _sipka_tir(html)
    assert s is not None
    assert re.fullmatch(r"↑ \+5\.0\s+pp vs previous calendar month", s), s
    assert "international" not in s
    assert _czech_hits(_karta_tir(html)) == []


def test_r1_2_standard_bez_tir_std_pct_sipka_zustava_2026_10_06():
    """Standard bez ``tir_std_pct`` (hlavní TIR = mezinárodní) ⇒ šipka zůstává.
    (Dnes projde jako „↑ +5.0 % vs predchozi mesic"; hlídá, že oprava N-1
    standardní cíl neschová — pojistka, ne „dnes spadne".)"""
    s = _sipka_tir(_render(**STANDARD, tir=80.0, tir_std=None, prev_tir=75.0))
    assert s is not None and s.startswith("↑ +5"), s


# ── DO-15: GMI / CV / TDD se stejným základem ───────────────────────────────

@pytest.mark.parametrize("nastaveni", ["vlastni", "standard"])
@pytest.mark.parametrize("locale", ["cs", "en"])
def test_r1_2_gmi_cv_tdd_zaklad_kalendarni_mesic_2026_10_06(nastaveni, locale):
    """Dnes spadne: „… vs predchozi mesic" bez pojmenovaného základu."""
    kw = (dict(**VLASTNI, tir_std=72.0) if nastaveni == "vlastni"
          else dict(**STANDARD, tir=80.0, tir_std=80.0))
    html = _render(**kw, prev_tir=75.0, locale=locale)
    zaklad = "vs předchozí kalendářní měsíc" if locale == "cs" else "vs previous calendar month"
    for ml in ("GMI (", "Variabilita (CV)" if locale == "cs" else "(CV)",
               "Celková denní dávka" if locale == "cs" else "daily"):
        i = html.find(ml, html.find('<div class="mc '))
        assert i != -1, ml
        a = html.rfind('<div class="mc ', 0, i)
        b = html.find('<div class="mc ', i)
        radky = _RADEK_SIPKY.findall(html[a:b if b != -1 else a + 4000])
        assert len(radky) == 1, (ml, radky)
        assert radky[0].endswith(" " + zaklad), (ml, radky)
        # „(mezinarodni)" jen u TIR — GMI / CV / TDD nemají dvě měřítka
        assert "mezinarodni" not in radky[0] and "international" not in radky[0]
    assert "vs předchozí měsíc" not in html
    if locale == "en":
        assert "vs previous month" not in html

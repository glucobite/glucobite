"""⭐ D3-1 (4. 10. 2026, K-D2-1) — hranice „od 65 let" VČETNĚ + karta
„Bazál a noční hypoglykémie" z tabulky.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D2-A-D3-2026-10-04.md``
oddíl „### D3-1":
* jedna funkce ``export_report.vekova_skupina(vek)``: ``vek >= 65`` ⇒
  ``"senior"``, ``vek < 18`` ⇒ ``"pediatrie"``, jinak (i ``None``)
  ``"dospeli"``; používá ji ``_build_report_data_core`` i karta vzorce;
* karta „Bazál a noční hypo" se ukáže od cíle z ``SEMAFOR_PRAHY_B207``
  (``pod_3_9`` 4 %, od 65 let ``pod_3_9_65`` 1 %), text cíle z tabulky
  („cíl &lt;1 % (od 65 let)").

Modely:
* 65 let, pod 3,9 celkem 2,5 %: dnes „dospělý" (``> 65``), zeleně „OK",
  „cíl < 4 %" → nově senior, červeně „ZVYSENO", „Cil &lt;1 % (od 65 let)",
  banner;
* 64 let ⇒ beze změny (cíl 4 %);
* 67 let, bazál, noční pod 3,9 2 %: dnes karta chybí (natvrdo ≥ 4 %) →
  nově ano s „cíl &lt;1 % (od 65 let)";
* 40 let, noční 3 % ⇒ karta ne; 40 let, noční 4 % ⇒ karta ano (beze změny).

Každý test „dnes spadne → po opravě projde". Bez DB:
    python -m pytest tests/test_d3_1_vek_65_vcetne_2026_10_04.py -q --noconftest
"""
from __future__ import annotations

import inspect
import re
from datetime import datetime, timezone

from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc

_BANNER = "Hypoglykemie — primární nález tohoto reportu"
_KARTA_TITULEK = "Bazál a noční hypoglykemie"


def _bazal_noc(noc_tbr: float) -> dict:
    return {"has_basal": True, "noc_tbr": noc_tbr, "med_hour": 22,
            "units_per_day": 18.0, "spread_h": 1.0}


def _karty(vek, noc_tbr: float, *, locale: str = "cs") -> list[dict]:
    tok = er._report_locale_var.set(locale)
    try:
        return er._detect_patterns({"basal_nocturnal": _bazal_noc(noc_tbr)},
                                   age_group=er.vekova_skupina(vek))
    finally:
        er._report_locale_var.reset(tok)


def _karta_bazal(karty: list[dict], locale: str = "cs"):
    titulek = (_KARTA_TITULEK if locale == "cs"
               else "Basal insulin and overnight hypoglycaemia")
    najdene = [k for k in karty if k["title"] == titulek]
    assert len(najdene) <= 1
    return najdene[0] if najdene else None


def _blok(tbr1: float) -> dict:
    return {"tir_percent": 90.0, "tbr1_percent": tbr1, "tbr2_percent": 0.0,
            "tar1_percent": 10.0 - tbr1, "avg_cgm": 7.0, "reading_count": 500,
            "below_target_percent": tbr1, "min_cgm": 3.5}


def _render(tbr1: float, *, vek, locale="cs", patterns=None) -> str:
    """Render ``_build_html`` bez DB; ``age_group`` přesně tak, jak ho
    ``_build_report_data_core`` dá do ``user_profile`` (vekova_skupina)."""
    now = datetime.now(UTC)
    up = {"target_low": 3.9, "target_high": 10.0, "age": vek,
          "age_group": er.vekova_skupina(vek)}
    adv = {"user_profile": up, "tir_std_pct": 90.0,
           "night_stats": _blok(0.5), "day_stats": _blok(0.5),
           "late_evening_stats": _blok(0.5),
           "hypo_level2": 0, "hypo_count": 0, "hypo_events_l2": []}
    if patterns is not None:
        adv["patterns"] = patterns
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=90.0, tbr1_percent=tbr1, tbr2_percent=0.0,
            tar1_percent=10.0 - tbr1, below_target_percent=tbr1,
            total_readings=4000, avg_glucose=7.0, sensor_active_percent=95.0,
        ),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _kpi_tbr1(html: str) -> str:
    i = html.index('text-transform:uppercase">TBR1</div>')
    return html[i - 200:i + 420]


# ─── jedna funkce, jedna hranice ─────────────────────────────────────────────

def test_vekova_skupina_od_65_vcetne_2026_10_04():
    assert er.vekova_skupina(65) == "senior"      # dřív `> 65` ⇒ „dospeli"
    assert er.vekova_skupina(66) == "senior"
    assert er.vekova_skupina(67) == "senior"
    assert er.vekova_skupina(64) == "dospeli"
    assert er.vekova_skupina(40) == "dospeli"
    assert er.vekova_skupina(18) == "dospeli"
    assert er.vekova_skupina(17) == "pediatrie"
    assert er.vekova_skupina(None) == "dospeli"   # bez data narození jako dřív
    assert er.VEK_SENIOR_OD == 65


def test_jadro_reportu_pouziva_jednu_funkci_2026_10_04():
    """``_build_report_data_core``: skupina z ``vekova_skupina`` (user_profile
    i karta vzorců), ⛔ žádná druhá kopie hranice ``> 65`` / ``>= 65``."""
    src_core = inspect.getsource(er._build_report_data_core)
    assert "_age_group_rd = vekova_skupina(_up_age_rd)" in src_core
    assert re.search(r"_detect_patterns\(\s*advanced,\s*age_group=vekova_skupina\(_up_age_rd\)\)",
                     src_core)
    # věk se počítá dřív, než se volá karta vzorců
    assert src_core.index("_up_age_rd = (_today_rd.year") < src_core.index("_detect_patterns(")
    for modul in (er, rh):
        src = inspect.getsource(modul)
        assert not re.search(r"age\w*\s*(>|>=|<|<=)\s*65\b", src), modul.__name__
        assert not re.search(r"\b65\s*(<|<=)\s*_?\w*age", src), modul.__name__


# ─── model: 65 let, pod 3,9 celkem 2,5 % ─────────────────────────────────────

def test_model_65_let_2_5_procenta_senior_2026_10_04():
    html = _render(2.5, vek=65)
    kpi = _kpi_tbr1(html)
    assert "#C62828" in kpi and "ZVÝŠENO" in kpi
    assert "Cíl &lt;1 % (od 65 let)" in kpi
    assert _BANNER in html
    assert "času &lt;3,9 mmol/L (cíl &lt;1 %, od 65 let)" in html


def test_model_64_let_beze_zmeny_2026_10_04():
    html = _render(2.5, vek=64)
    kpi = _kpi_tbr1(html)
    assert "#2E7D32" in kpi and ">OK<" in kpi
    assert "Cíl &lt;4 %" in kpi
    assert _BANNER not in html


# ─── karta „Bazál a noční hypoglykémie" ──────────────────────────────────────

def test_model_67_let_nocni_2_procenta_karta_ano_2026_10_04():
    karta = _karta_bazal(_karty(67, 2.0))
    assert karta is not None
    assert "2 % času — cíl &lt;1 % (od 65 let)." in karta["text"]
    assert "cíl &lt;4 %" not in karta["text"]


def test_hranice_karty_65_let_od_1_procenta_2026_10_04():
    assert _karta_bazal(_karty(65, 1.0)) is not None       # ≥ cíl jako tabulka
    assert _karta_bazal(_karty(65, 0.9)) is None
    assert _karta_bazal(_karty(64, 2.0)) is None            # 64 let ⇒ cíl 4 %


def test_model_40_let_beze_zmeny_2026_10_04():
    assert _karta_bazal(_karty(40, 3.0)) is None
    karta = _karta_bazal(_karty(40, 4.0))
    assert karta is not None
    assert "4 % času — cíl &lt;4 %." in karta["text"]
    assert "od 65 let" not in karta["text"]
    # bez věku (None) i bez parametru (starší volání) = standardní cíl 4 %
    assert _karta_bazal(_karty(None, 3.0)) is None
    assert _karta_bazal(er._detect_patterns(
        {"basal_nocturnal": _bazal_noc(4.0)})) is not None


def test_karta_cil_z_tabulky_2026_10_04(monkeypatch):
    """Změna tabulky se propíše do prahu i textu karty (žádná vlastní kopie)."""
    monkeypatch.setitem(er.SEMAFOR_PRAHY_B207, "pod_3_9_65", 2.0)
    assert _karta_bazal(_karty(67, 1.5)) is None
    karta = _karta_bazal(_karty(67, 2.0))
    assert karta is not None and "cíl &lt;2 % (od 65 let)" in karta["text"]


def test_karta_v_reportu_cs_2026_10_04():
    html = _render(0.5, vek=67, patterns=_karty(67, 2.0))
    assert _KARTA_TITULEK in html
    assert "cíl &lt;1 % (od 65 let)" in html


# ─── anglicky ────────────────────────────────────────────────────────────────

def test_anglicky_bez_cestiny_d3_1_2026_10_04():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    karta = _karta_bazal(_karty(67, 2.0, locale="en"), locale="en")
    assert karta is not None
    assert "target &lt;1 % (age 65+)" in karta["text"]
    karta40 = _karta_bazal(_karty(40, 4.0, locale="en"), locale="en")
    assert "target &lt;4 %" in karta40["text"] and "65+" not in karta40["text"]
    for vek in (65, 67):
        html = _render(2.5, vek=vek, locale="en",
                       patterns=_karty(vek, 2.0, locale="en"))
        assert _czech_hits(html) == [], vek
        assert "target &lt;1 % (age 65+)" in html
        assert "Target &lt;1 % (age 65+)" in html
        assert "od 65 let" not in html

"""⭐ D8-4 (6. 10. 2026) — jídla a inzulin (T-16, T-17, T-19).

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-D7-D8-REPORT-2026-10-06.md``
oddíl „#### D8-4" a ``OTAZKY-D7-D8.md`` T-16, T-17, T-19:

* S5-33 (box opožděné absorpce) — „Tuk a bilkoviny mohou zpusobit pozdni
  vzestup glykemie po jidle" + ``cit("L3-04")``; ⛔ „90–180 min misto obvyklych
  45–60 min", „Riziko: korekce v okne 2–4h vytvari stacking", „Hypo 3–6h …
  pozdni tail efekt". Okno detekce 90–180 min zůstává jen jako definice kritéria
  v boxu nezaznamenaných jídel.
* S5-35 (Bolus timing, s daty i „málo dat") — „Prandialni inzulin se podle
  konsenzu podava asi 15 min pred jidlem" + ``cit("L1-19")``; ⛔ „Novorapid
  ~15 min, Fiasp ~5 min", „byva spojen s vyssim postprandialnim spikem",
  „ovlivnuje vysku postprandialniho peaku" (L1-56 není v registru).
* S5-113 (popis modelu IOB, 3 místa) — kód počítá JEDNU exponenciálu oref0
  (``iob_service._iob_fraction_biexp``) ⇒ „exponencialni krivka ucinku podle
  OpenAPS oref0" + ``cit("L2-35")``; Walsh 2014 jen u DIA + ``cit("L2-23")``;
  ⛔ „biexponencialni". ⛔ Model IOB beze změny (hlídá test níže).

Každý test „dnes spadne → po opravě projde" (kromě strážného testu modelu).
Bez DB (``--noconftest``).
"""
from __future__ import annotations

import inspect
from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh
from services import iob_service
from tests import test_d2_2_stacking_minimum_2026_10_03 as d22
from tests.test_d7_4_jidla_bolusy_2026_10_06 import _adv as _adv_d74
from tests.test_d8_2_citace_2026_10_06 import _cislo, _cituje
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

UTC = timezone.utc

ZAKAZANE_CS = (
    "místo obvyklých 45", "45–60 min", "vytváří stacking", "pozdní tail efekt",
    "Opožděná absorpce: tuky", "Novorapid ~15", "Fiasp ~5", "bývá spojen s vyšším",
    "ovlivňuje výšku postprandiálního", "biexponencial",
)
ZAKAZANE_EN = (
    "instead of the usual", "creates stacking", "tail effect", "NovoRapid ~15",
    "Fiasp ~5", "associated with a higher postprandial", "affects the height",
    "biexponential",
)

TUK = "Tuk a bílkoviny mohou způsobit pozdní vzestup glykemie po jídle"
TUK_EN = "Fat and protein can cause a late rise in glucose after a meal"
BT = "min před jídlem"
BT_EN = "min before the meal"
OREF = "exponenciální křivka účinku podle OpenAPS oref0"
OREF_EN = "exponential insulin action curve according to OpenAPS oref0"
DIA = "; k délce účinku (DIA) viz Walsh 2014"
DIA_EN = "; on the duration of insulin action (DIA) see Walsh 2014"


def _render(locale: str = "cs", *, bt_count: int = 5) -> str:
    """Report s opožděnou absorpcí (phantom low_delayed > 0), sekcí Bolus
    timing a profilem IOB × CGM (avg_iob_hourly)."""
    now = datetime.now(UTC)
    adv = _adv_d74(
        phantom_meals={"count": 3, "high_confidence": 1, "medium_confidence": 0,
                       "low_confidence": 1, "low_delayed_confidence": 1},
        bolus_timing={"count": bt_count, "avg_min": 12 if bt_count else None,
                      "pred_jidlem_pct": 40.0 if bt_count else None, "buckets": {}},
        avg_iob_hourly=[{"hour": h, "avg_iob": 1.2, "avg_cgm": 7.5} for h in range(24)],
    )
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
            below_target_percent=1.0, total_readings=4000, avg_glucose=7.5,
            sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


@pytest.fixture(scope="module")
def html_cs() -> str:
    return _render("cs")


@pytest.fixture(scope="module")
def html_en() -> str:
    return _render("en")


# ── zakázané fráze ───────────────────────────────────────────────────────────

def test_zakazane_fraze_pryc_cz_2026_10_06(html_cs):
    assert [f for f in ZAKAZANE_CS if f in html_cs] == []


def test_zakazane_fraze_pryc_en_2026_10_06(html_en):
    assert [f for f in ZAKAZANE_EN if f.lower() in html_en.lower()] == []


# ── S5-33 · opožděná absorpce ────────────────────────────────────────────────

def test_opozdena_absorpce_obecna_veta_s_l3_04_2026_10_06(html_cs):
    assert TUK in html_cs
    assert _cituje(html_cs, TUK, "L3-04")
    # okno detekce zůstává jen jako definice kritéria (box nezaznamenaných jídel)
    assert "nárůst +1,5 za 90–180 min po bolusu" in html_cs


def test_opozdena_absorpce_bez_boxu_bez_kandidatu_2026_10_06():
    """Bez opožděných kandidátů se box (ani citace L3-04) neukáže — beze změny."""
    now = datetime.now(UTC)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
                             below_target_percent=1.0, total_readings=4000,
                             avg_glucose=7.5, sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=_adv_d74(phantom_meals={"count": 1, "high_confidence": 1,
                                         "low_delayed_confidence": 0}),
    )
    html = rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale="cs")
    assert TUK not in html


# ── S5-35 · Bolus timing ─────────────────────────────────────────────────────

def test_bolus_timing_konsenzus_15_min_s_l1_19_2026_10_06(html_cs):
    veta = f"Prandiální inzulin se podle konsenzu podává asi {rh.BOLUS_PRED_JIDLEM_MIN_D84} {BT}"
    assert veta in html_cs
    assert _cituje(html_cs, veta, "L1-19")
    assert "Kladné = inzulin po jídle.<br>" in html_cs


def test_bolus_timing_malo_dat_konsenzus_s_l1_19_2026_10_06():
    html = _render("cs", bt_count=0)
    veta = f"Prandiální inzulin se podle konsenzu podává asi {rh.BOLUS_PRED_JIDLEM_MIN_D84} {BT}"
    assert veta in html
    assert _cituje(html, veta, "L1-19")
    assert "ovlivňuje výšku" not in html


def test_bolus_timing_cislo_z_konstanty_2026_10_06(monkeypatch):
    monkeypatch.setattr(rh, "BOLUS_PRED_JIDLEM_MIN_D84", 77)
    assert "podává asi 77 min před jídlem" in _render("cs")


# ── S5-113 · popis modelu IOB ────────────────────────────────────────────────

def test_iob_profil_exponencialni_oref0_s_citacemi_2026_10_06(html_cs):
    assert "IOB: " + OREF in html_cs
    assert _cituje(html_cs, OREF, "L2-35")
    assert _cituje(html_cs, DIA, "L2-23")


@pytest.mark.parametrize("zname,stacking,celkem", [(30, 12, 60), (0, 0, 40)])
def test_stacking_popis_modelu_iob_2026_10_06(zname, stacking, celkem):
    html = d22._render(d22._stats(zname, stacking, celkem))
    assert "IOB model: " + OREF in html
    assert _cituje(html, OREF, "L2-35")
    assert _cituje(html, DIA, "L2-23")
    assert "biexponencial" not in html


def test_model_iob_v_kodu_je_exponenciala_oref0_beze_zmeny_2026_10_06():
    """Strážní: text reportu tvrdí „exponenciála oref0" ⇒ kód ji musí počítat
    (vzorec L2-35: tau, a, S). ⛔ Model se v D8-4 neměnil — jen čtení."""
    src = inspect.getsource(iob_service._iob_fraction_biexp)
    assert "tau = peak * (1 - peak / dia) / (1 - 2 * peak / dia)" in src
    assert "a = 2 * tau / dia" in src
    assert iob_service.IOB_MODEL == "biexponential"  # historický NÁZEV konfigurace


def test_zdroje_l2_35_l3_04_l1_19_v_oddilu_2026_10_06(html_cs):
    for k in ("L2-35", "L2-23", "L3-04", "L1-19"):
        assert _cislo(html_cs, k)


# ── EN ───────────────────────────────────────────────────────────────────────

def test_anglicky_report_d8_4_bez_cestiny_2026_10_06(html_en):
    assert TUK_EN in html_en
    assert BT_EN in html_en
    assert "IOB: " + OREF_EN in html_en
    assert DIA_EN in html_en
    assert _czech_hits(html_en) == []


def test_anglicky_stacking_a_malo_dat_bez_cestiny_2026_10_06():
    html = d22._render(d22._stats(30, 12), locale="en")
    assert "IOB model: " + OREF_EN in html
    assert DIA_EN in html
    assert _czech_hits(html) == []
    assert _czech_hits(_render("en", bt_count=0)) == []

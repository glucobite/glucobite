"""⭐ D8-3 (6. 10. 2026) — noční hypo, zátěž, popisy pásem (T-12, T-13, T-14).

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-D7-D8-REPORT-2026-10-06.md``
oddíl „#### D8-3" a ``OTAZKY-D7-D8.md`` T-12 až T-14:

* S5-89 (noční profil, sekce hypoglykémií) — „Nocni hypoglykemie jsou
  bezpecnostni priorita c.1 — pacient je nevnima. Ref: ADA Standards 2025." /
  „Nocni prihody jsou zvlaste zavazne — pacient je nevnima." ⇒ „Nocni
  hypoglykemie byva bez priznaku" + ``cit("L5-46")``;
* S5-132 (pravidlo „Noční hypoglykémie po fyzické zátěži") — ⛔ „Pokles po
  treninku prichazi typicky ve spanku, kdy ho pacient nevnima…" ⇒ věta
  L5-46 + „po intenzivni zatezi je riziko opozdene hypoglykemie" ``cit("L4-22b")``;
* S5-37 (sekce Glykémie během aktivity) — ⛔ „nejnebezpecnejsi", „4–12 h",
  „typicky v noci, ve spanku" ⇒ tytéž dvě věty; okno 4–12 h zůstává jen
  jako definice počítání („Pozdni hypo = …");
* S5-90 (tabulka CGM statistik, sekce hypoglykémií) — popisy pásem jen jako
  definice (L4-01), u úrovně 2 „vyzaduje okamzitou akci" + ``cit("L4-20")``;
  ⛔ „poceni, tres, hlad", „riziko ztraty vedomi — absolutni priorita",
  „poskozuje cevy, nervy a ledviny", „riziko DKA".
* **Doplněk D7-2:** automatické shrnutí „TIR X % — pod cilem" dřív červeně
  (``.note.bad`` #C62828) ⇒ žlutá „nesplňuje" (#F9A825, jako ``_tir_barva_d72``);
  nízká glykémie a bazál zůstávají ``bad``.

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh
from tests.test_d8_2_citace_2026_10_06 import _cituje, _sup_za
from tests.test_report_en_p3b_2026_09_28 import _czech_hits
from tests.test_report_no_false_reassurance_2026_08 import _dense_heatmap

UTC = timezone.utc

#: ⛔ fráze, které D8-3 z reportu odstraňuje (CZ šablona bez diakritiky)
ZAKAZANE_CS = (
    "bezpečnostní priorita", "pacient je nevnímá", "kdy ho pacient nevnímá",
    "Ref: ADA Standards 2025", "typicky ve spánku", "typicky v noci, ve spánku",
    "nejnebezpecnejsi", "pocení, třes, hlad", "ztráty vědomí", "Absolutní priorita",
    "poškozuje cévy", "ketoacidozy", "(DKA)", "zvláště závažné",
    "okamžitá léčba nutná",
)
ZAKAZANE_EN = (
    "safety priority no. 1", "does not perceive", "ADA Standards 2025", "during sleep",
    "most dangerous", "sweating", "loss of consciousness", "damages blood vessels",
    "ketoacidosis", "particularly serious",
)

NOCNI = "Noční hypoglykemie bývá bez příznaku"
NOCNI_EN = "Nocturnal hypoglycaemia is often asymptomatic"
ZATEZ = "; po intenzivní zátěži je riziko opožděné hypoglykemie"
ZATEZ_EN = "; after intense exercise there is a risk of delayed hypoglycaemia"


def _c(x: float) -> str:
    return rh._cislo_cz_d73(x)


def _render(locale: str = "cs", *, tir: float = 80.0, tbr1: float = 5.0,
            tbr2: float = 1.5, tar2: float = 6.0) -> str:
    """Report s noční hypo po zátěži (pravidlo), sekcí aktivit, sekcí
    hypoglykémií (hypo_count > 0) a tabulkou CGM statistik."""
    now = datetime.now(UTC)
    adv = {
        "user_profile": {"target_low": 3.9, "target_high": 10.0},
        "tir_std_pct": tir,
        "hypo_count": 3, "hypo_nocturnal": 1, "hypo_level2": 1,
        "heatmap_data": _dense_heatmap(),
        "activity_glucose": {
            "available": True, "count": 2, "post_min": 360, "late_from_min": 240,
            "late_min": 720, "hypo_threshold": 3.9, "low_confidence_count": 0,
            "hypo_during_count": 0, "hypo_after_count": 0, "hypo_late_count": 1,
            "hypo_late_nocturnal_count": 1, "late_evaluable_count": 2,
            "by_load": {"aerobic": {"label": "aerobic", "n": 2, "hypo_during": 0,
                                    "hypo_after": 0, "hypo_late": 1}},
            "activities": [],
        },
    }
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=tir, tbr1_percent=tbr1, tbr2_percent=tbr2,
            tar1_percent=100.0 - tir - tbr1, tar2_percent=tar2,
            below_target_percent=tbr1, total_readings=4000,
            avg_glucose=7.5, sensor_active_percent=95.0,
        ),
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
    spatne = [f for f in ZAKAZANE_CS if f in html_cs]
    assert spatne == []


def test_zakazane_fraze_pryc_en_2026_10_06(html_en):
    nizko = html_en.lower()
    spatne = [f for f in ZAKAZANE_EN if f.lower() in nizko]
    assert spatne == []


# ── S5-89 / S5-132 / S5-37 · noční hypo a zátěž ─────────────────────────────

def test_nocni_hypo_vsude_s_citaci_l5_46_2026_10_06(html_cs):
    # noční profil, sekce hypoglykémií, sekce aktivit, pravidlo (karta pravidla
    # je v reportu dvakrát — hlavní část i lékařský souhrn)
    assert html_cs.count(NOCNI) >= 4
    assert _cituje(html_cs, NOCNI, "L5-46")


def test_zatez_s_citaci_l4_22b_sekce_i_pravidlo_2026_10_06(html_cs):
    assert html_cs.count(ZATEZ) >= 2
    assert _cituje(html_cs, ZATEZ, "L4-22b")


def test_nocni_profil_bez_ref_ada_okno_zustava_2026_10_06(html_cs):
    assert re.search(re.escape(NOCNI) + r'<sup class="cit"[^>]*>\[\d+\]</sup>'
                     r'\. Noc 00:00&#8211;05:59\.', html_cs)


def test_sekce_aktivit_okno_jen_jako_definice_2026_10_06(html_cs):
    i = html_cs.index("Glykemie během aktivity a po ní")
    sekce = html_cs[i:i + 6000]
    assert "<b>Proč to tu je:</b> " + NOCNI in sekce
    assert "Z holé CGM křivky není vidět, kdy se cvičilo." in sekce
    # okno 4–12 h jen v definici „Pozdni hypo = … v okne 4–12 h po skonceni"
    # (a v záhlaví sloupců), ⛔ ve větě „Proc to tu je"
    proc = sekce[sekce.index("Proč to tu je"):]
    proc = proc[:proc.index("<br>")]
    assert "&#8211;" not in proc and "&#160;h" not in proc
    assert "v okně 4&#8211;12&#160;h po skončení" in sekce
    assert "<b>Pozdní hypo</b> = hodnota pod" in sekce
    assert "opožděný pokles" not in sekce


def test_pravidlo_zatez_dve_vety_a_diskuse_2026_10_06(html_cs):
    i = html_cs.index("Noční hypoglykemie po fyzické zátěži")
    prav = html_cs[i:i + 2500]
    assert (NOCNI in prav and ZATEZ in prav
            and "K diskusi s lékařem &#8212; režim v tréninkové dny" in prav)
    assert "Pokles po tréninku" not in prav


# ── S5-90 · popisy pásem = definice ──────────────────────────────────────────

def test_tabulka_cgm_definice_pasem_hypo_2026_10_06(html_cs):
    l1 = (f"Hypoglykemie úroveň 1 = {_c(rh.HYPO_L2_POD_D83)}&#8211;"
          f"{_c(rh.HYPO_L1_DO_D83)} mmol/L, úroveň 2 = pod {_c(rh.HYPO_L2_POD_D83)} mmol/L. ")
    assert l1 in html_cs
    l2 = f"Hypoglykemie úroveň 2 = pod {_c(rh.HYPO_L2_POD_D83)} mmol/L"
    assert _cituje(html_cs, l2, "L4-01")
    assert _cituje(html_cs, " &#8212; vyžaduje okamžitou akci", "L4-20")


def test_tabulka_cgm_definice_pasem_hyper_2026_10_06(html_cs):
    t2 = _c(rh.TAR2_PRAH_D73)
    assert _cituje(html_cs, f"Hyperglykemie úroveň 1 = {_c(rh.HYPER_L1_OD_D83)}&#8211;{t2} "
                            f"mmol/L, úroveň 2 = nad {t2} mmol/L.", "L4-01", "L4-20")
    assert _cituje(html_cs, f"Hyperglykemie úroveň 2 = nad {t2} mmol/L", "L4-01")


def test_sekce_hypo_definice_a_okamzita_akce_2026_10_06(html_cs):
    i = html_cs.index("Příhoda = glykem. pod 3,9 mmol/L po dobu >=15 minut.")
    se = html_cs[i:html_cs.index("</div>", i)]
    assert "Hypoglykemie úroveň 1 =" in se
    assert ". Úroveň 2 vyžaduje okamžitou akci" in se
    assert _cituje(html_cs, ". Úroveň 2 vyžaduje okamžitou akci", "L4-20")
    assert NOCNI in se and "sympt. hypo" not in se


def test_cisla_pasem_z_konstant_2026_10_06(monkeypatch):
    monkeypatch.setattr(rh, "HYPO_L1_DO_D83", 3.7)
    html = _render("cs")
    assert f"{_c(rh.HYPO_L2_POD_D83)}&#8211;3,7 mmol/L" in html


# ── doplněk D7-2 · „TIR X % — pod cilem" žlutě ──────────────────────────────

def test_tir_pod_cilem_zlute_ne_cervene_2026_10_06():
    html = _render("cs", tir=60.0)
    assert '<div class="note tirmiss">TIR 60,0% — pod cílem</div>' in html  # 1432: čárka
    assert '<div class="note bad">TIR' not in html
    assert f".note.tirmiss{{color:{rh.TIR_NESPLNUJE_BARVA_D72}}}" in html
    assert rh.TIR_NESPLNUJE_BARVA_D72 == "#F9A825"
    # nízká glykémie zůstává červeně (bad)
    assert '<div class="note bad">Nízká glykem.' in html


def test_tir_splnuje_cil_zustava_zelene_2026_10_06(html_cs):
    assert '<div class="note good">TIR 80,0% — splňuje cíl' in html_cs  # 1432: čárka
    assert "note tirmiss" not in html_cs


# ── EN ───────────────────────────────────────────────────────────────────────

def test_anglicky_report_bez_cestiny_2026_10_06(html_en):
    assert _czech_hits(html_en) == []
    for kotva in (NOCNI_EN, ZATEZ_EN, "Hypoglycaemia level 1 =",
                  "Hypoglycaemia level 2 = below", "&#8212; requires immediate action",
                  ". Level 2 requires immediate action", "Hyperglycaemia level 1 =",
                  "Hyperglycaemia level 2 = above", "Night 00:00&#8211;05:59.",
                  "The bare CGM curve does not show when the exercise took place.",
                  "For discussion with the clinician &#8212; the routine on training days"):
        assert kotva in html_en, kotva
    assert all(s is not None for s in _sup_za(html_en, NOCNI_EN))
    assert "režim v tréninkové" not in html_en


def test_anglicky_tir_pod_cilem_zlute_2026_10_06():
    html = _render("en", tir=60.0)
    assert '<div class="note tirmiss">TIR 60.0%' in html
    assert _czech_hits(html) == []

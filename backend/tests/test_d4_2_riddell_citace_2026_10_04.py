"""⭐ D4-2 (5. 10. 2026, K-D3-1) — ruční odkazy „Riddell 2017" → ``cit("L4-27")``.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D3-A-D4-2026-10-04.md``
oddíl „### D4-2": report měl Riddell 2017 ručně na třech místech — pravidlo
„Noční hypoglykémie po fyzické zátěži" („…režim v tréninkové dny (Riddell MC,
Lancet Diabetes Endocrinol 2017)."), nadpis „Post-cvičení TAR (Riddell 2017)"
a box o anaerobní zátěži („…běžná fyziologická reakce (Riddell 2017)."); věta
„Aerobní zátěž glykémii typicky sráží … anaerobní ji naopak zvedá" byla bez
citace. Nově všude stejné číslo ``[n]`` z registru (L4-27) a Riddell jen
v oddílu „Zdroje", jednou. Obsah vět beze změny.

Model:
* report s pravidlem noční hypo po zátěži, podsekcí Post-cvičení TAR a boxem
  o anaerobní zátěži — dnes ručně „(Riddell 2017)" ×3, nově všude stejné
  ``[n]`` a Riddell ve „Zdrojích" přesně jednou;
* v pravidle jen jedna citace (bez věty o aerobní zátěži na konci, s ní jen
  u ní — ⛔ dvakrát totéž ``[n]`` v jednom pravidle);
* EN bez češtiny.

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import pytest

from locales import cs, en
from routers import export_report as er
import routers.report_html as rh
from tests.test_report_no_false_reassurance_2026_08 import _dense_heatmap

UTC = timezone.utc
DOI = "10.1016/S2213-8587(17)30014-1"
STRAZ = ("(riddell 2017)", "(riddell mc, lancet")

#: kotvy (text těsně před značkou citace) — CZ / EN
# 🟡 R-1.5 (6. 10. 2026, DO-10): box o anaerobní zátěži („… je to bezna
# fyziologicka reakce [L4-27]") smazán — ZDROJE.md tvrzení u L4-27 nedokládá
# ⇒ kotva "box_anaerobni" pryč (CZ i EN); ostatní tři místa beze změny.
# 🟡 RUN8 B4 (R-1.5, 5. 11. 2026): i obecná věta boxu „Podle typu zateze"
# („aerobni … srazi, anaerobni ji naopak zveda" [L4-27]) smazána — stejná
# slabina zdroje ⇒ kotva "veta_aerobni" pryč (CZ i EN); zbylá dvě místa beze změny.
KOTVY_CS = {
    "nadpis": "&#127939; Post-cvičení TAR",
    "pravidlo": "režim v tréninkové dny",
}
KOTVY_EN = {
    "nadpis": "&#127939; Post-exercise TAR",
    "pravidlo": "the routine on training days",
}
VETA_KROKY_CS = ("Literatura popisuje, že po fyzické zátěži bývá citlivost na inzulin vyšší "
                 "a riziko hypoglykemie může trvat i hodiny po skončení.")
AERO_CS = ("(literatura popisuje vyšší citlivost na inzulin ještě hodiny po "
           "aerobní zátěži")


def _render(locale: str, *, zatez: str = "anaerobic") -> str:
    """Report s pravidlem noční hypo po zátěži (``zatez`` = typ zátěže
    pozdní hypo), boxem „Podle typu zateze" a podsekcí Post-cvičení TAR."""
    now = datetime.now(UTC)
    adv = {
        "user_profile": {"target_low": 3.9, "target_high": 10.0},
        "tir_std_pct": 80.0,
        # heatmapa ≥ 50 buněk ⇒ sekce „vzorce" s podsekcí Post-cvičení TAR
        "heatmap_data": _dense_heatmap(),
        "activity_glucose": {
            "available": True, "count": 2, "post_min": 360, "late_from_min": 240,
            "late_min": 720, "hypo_threshold": 3.9, "low_confidence_count": 0,
            "hypo_during_count": 0, "hypo_after_count": 0, "hypo_late_count": 1,
            "hypo_late_nocturnal_count": 1, "late_evaluable_count": 2,
            "by_load": {zatez: {"label": zatez, "n": 2, "hypo_during": 0,
                                "hypo_after": 0, "hypo_late": 1}},
            "activities": [],
        },
    }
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


def _cislo_za(html: str, kotva: str) -> str | None:
    """Číslo horního indexu hned za kotvou (``…kotva<sup …>[n]</sup>``)."""
    i = html.index(kotva) + len(kotva)
    m = re.match(r"<sup[^>]*>\[?(\d+)", html[i:])
    return m.group(1) if m else None


def _pravidlo(html: str, kotva_nadpis: str) -> str:
    i = html.index(kotva_nadpis)
    return html[i:i + 2500]


@pytest.mark.parametrize("locale", ["cs", "en"])
def test_zadny_rucni_riddell_v_reportu_jen_zdroje_2026_10_05(locale):
    html = _render(locale)
    nizko = html.lower()
    for f in STRAZ:
        assert f not in nizko, f
    # Riddell jen v oddílu „Zdroje", přesně jednou
    assert nizko.count("riddell") == 1
    assert DOI in html
    assert "⟦CIT:" not in html


@pytest.mark.parametrize("katalog", [cs.REPORT_TEXTS, en.REPORT_TEXTS],
                         ids=["cs", "en"])
def test_katalog_bez_rucniho_riddella_2026_10_05(katalog):
    spatne = [k for k, v in katalog.items()
              if any(f in v.lower() for f in STRAZ)]
    assert spatne == []


@pytest.mark.parametrize("locale,kotvy", [("cs", KOTVY_CS), ("en", KOTVY_EN)])
def test_vsude_stejne_cislo_citace_2026_10_05(locale, kotvy):
    html = _render(locale)
    cisla = {jmeno: _cislo_za(html, kotva) for jmeno, kotva in kotvy.items()}
    assert None not in cisla.values(), cisla
    assert len(set(cisla.values())) == 1, cisla


def test_stejne_cislo_jako_veta_v_sekci_kroku_2026_10_05():
    html = _render("cs")
    assert _cislo_za(html, VETA_KROKY_CS) == _cislo_za(html, KOTVY_CS["nadpis"])


def test_pravidlo_po_aerobni_zatezi_jedna_citace_2026_10_05():
    html = _render("cs", zatez="aerobic")
    prav = _pravidlo(html, "Noční hypoglykemie po fyzické zátěži")
    assert AERO_CS in prav and "režim v tréninkové dny." in prav
    # 🟡 D8-3 (6. 10. 2026, S5-132): pravidlo nově nese i věty „Nocni hypoglykemie
    # byva bez priznaku" [L5-46] a „po intenzivni zatezi … opozdene hypoglykemie"
    # [L4-22b] ⇒ dřív „v pravidle právě 1 <sup>", teď „L4-27 právě jednou"
    # (pojistka proti zdvojenému [n] téhož zdroje beze změny) + jiné dvě značky.
    n27 = _cislo_za(html, KOTVY_CS["nadpis"])
    cisla = re.findall(r"<sup[^>]*>\[?(\d+)",
                       prav[:prav.index("režim v tréninkové dny.") + 30])
    assert cisla.count(n27) == 1 and len(cisla) == 3 and len(set(cisla)) == 3
    assert "kdy ho pacient nevnímá" not in prav  # 🟡 D8-3: starý text už není
    assert _cislo_za(html, AERO_CS) == _cislo_za(html, KOTVY_CS["nadpis"])


def test_pravidlo_bez_aerobni_zateze_citace_na_konci_2026_10_05():
    html = _render("cs", zatez="anaerobic")
    prav = _pravidlo(html, "Noční hypoglykemie po fyzické zátěži")
    konec = prav.index("režim v tréninkové dny") + len("režim v tréninkové dny")
    assert AERO_CS not in prav
    # 🟡 D8-3 (6. 10. 2026, S5-132): + značky L5-46 a L4-22b u nových vět ⇒
    # dřív „právě 1 <sup>", teď „L4-27 právě jednou, a to na konci".
    n27 = _cislo_za(html, KOTVY_CS["nadpis"])
    cisla = re.findall(r"<sup[^>]*>\[?(\d+)", prav[:konec + 80])
    assert cisla.count(n27) == 1 and cisla[-1] == n27 and len(cisla) == 3
    assert "kdy ho pacient nevnímá" not in prav  # 🟡 D8-3: starý text už není


def test_obsah_vet_beze_zmeny_2026_10_05():
    html = _render("cs")
    for f in ("K diskusi s lékařem &#8212; režim v tréninkové dny",):
        assert f in html, f
    # 🟡 RUN8 B4 (R-1.5): obecná věta boxu „Podle typu zateze" už v reportu není
    assert "anaerobní ji naopak" not in html
    assert "Zařazení je <b>hrubé zjednodušení</b>" in html
    # 🟡 R-1.5 (DO-10): věta boxu o anaerobní zátěži už v reportu není
    assert "je to běžná fyziologická reakce" not in html
    assert "ne každé cvičení glykemii snižuje" not in html


@pytest.mark.parametrize("zatez", ["aerobic", "anaerobic"])
def test_anglicky_report_bez_cestiny_2026_10_05(zatez):
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render("en", zatez=zatez)
    assert _czech_hits(html) == []
    for kotva in KOTVY_EN.values():
        assert kotva in html, kotva

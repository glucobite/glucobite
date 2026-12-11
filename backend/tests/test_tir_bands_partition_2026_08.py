"""⭐ „17 % nizko + 88 % v cili + 0 % vysoko = 105 %" — regrese (2026-08-27).

CO SE STALO
-----------
Na hodinkach (stranka „Statistiky") stala tri cisla pod popisky
„nizko / v cili / vysoko". Souctem davala **105 %**. Nebyla to chyba
vypoctu ani prenosu:

  * `tbr` (nizko) ma **FIXNI klinicky prah 3,9 mmol/L** (ATTD/Battelino 2019),
  * `tir` (v cili) zacina na **prahu PACIENTA** (`user_profiles.target_low`),
  * pacient mel cil zacinajici POD 3,9 → hodnoty mezi `target_low` a 3,9
    patrily do OBOU pasem a v souctu se zapocitaly dvakrat.

Tri cisla vedle sebe pod popisky ale kazdy cte jako **rozdeleni celku**.
Report pro lekarku kreslil totez (stohovany pruh „Cas v rozmezich" + legenda),
takze stejny nesmysl videla i doktorka.

CO SE S TIM UDELALO
-------------------
Sdilena funkce `glucose_stats.glucose_band_percentages` vraci nove i pasmo
**`below_target`** (`v < tir_low`). Trojice `below_target + tir + tar1` je
ROZKLAD — sectena da presne 100 % pro jakekoli meze pacienta. Klinicke
`tbr1` (< 3,9) zustava beze zmeny, ale zobrazuje se **vedle**, jako
samostatny, jinak popsany udaj („z toho pod 3,9" / radek „Pod 3,9 (hypo)").

⛔ POZOR NA DRUHOU DEFINICI (nalez AUD8-004). Hodinky i report musi brat
cisla z TEHOZ volani teze funkce. Test parity nize je jedina pojistka, ktera
to hlida bez toho, aby se cely report renderoval.

Testy NEVYZADUJI PostgreSQL (ciste funkce + kontrola zdrojoveho kodu).

Spusteni (z adresare backend/):
    pytest tests/test_tir_bands_partition_2026_08.py -q --noconftest
"""
from __future__ import annotations

import os
import random
from pathlib import Path

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "Qx7vLmPz3RtWnKdY8sJfHb2Ge5AcVu9M")
os.environ.setdefault("ADMIN_PASSWORD", "Zk9Wm3Qx7vLmPz3RtWnKdY8sJf")

from services import cgm_window_stats as cws  # noqa: E402
from services import glucose_stats as gs  # noqa: E402


# ── override: tenhle modul nepotrebuje PostgreSQL ────────────────────────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu DB nepotrebuji."""
    yield


class _Row:
    """Minimalni nahrada radku z `glucose_readings` pro `cws._summarize`."""

    def __init__(self, value: float, source: str = "libre_api") -> None:
        self.value = value
        self.source = source
        self.timestamp = None


#: Hodnoty schvalne rozsete pres vsechny hranice, ktere delaji problemy:
#: pod 3,0 | mezi 3,0 a 3,9 | tesne pod 3,9 | mezi 3,9 a 4,5 | v cili |
#: kolem 10,0 | nad 13,9.
TRICKY = [2.8, 3.0, 3.4, 3.5, 3.6, 3.85, 3.9, 4.0, 4.4, 4.5,
          5.5, 7.0, 7.8, 9.4, 9.9, 10.0, 10.1, 11.5, 13.9, 14.2]

#: Meze, ktere si uzivatel realne muze nastavit (posuvnik v appce: 3,5–5,0
#: dole, 7,0–15,0 nahore) + vychozi ADA hodnoty.
TARGETS = [(3.5, 10.0), (3.6, 9.0), (3.9, 10.0), (4.0, 8.0),
           (4.5, 9.0), (5.0, 7.5), (3.5, 15.0)]


# ═══════════════════════════════════════════════════════════════════════════
#  1. ⭐ Rozklad se secte na 100 % — vzdycky
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("tir_low,tir_high", TARGETS)
def test_partition_sums_to_100_for_any_patient_target(tir_low, tir_high):
    b = gs.glucose_band_percentages(TRICKY, tir_low=tir_low, tir_high=tir_high)
    total = b["below_target"] + b["tir"] + b["tar1"]
    assert total == pytest.approx(100.0), (
        f"cíl {tir_low}–{tir_high}: pod cílem {b['below_target']} + v cíli "
        f"{b['tir']} + nad cílem {b['tar1']} = {total}"
    )


def test_partition_survives_random_data():
    """Fuzz: nahodna data i nahodne meze — rozklad musi drzet vzdy."""
    rnd = random.Random(20260827)
    for _ in range(200):
        vals = [round(rnd.uniform(1.5, 22.0), 1) for _ in range(rnd.randint(1, 80))]
        low = round(rnd.uniform(3.0, 5.5), 1)
        high = round(low + rnd.uniform(1.5, 10.0), 1)
        b = gs.glucose_band_percentages(vals, tir_low=low, tir_high=high)
        assert b["below_target"] + b["tir"] + b["tar1"] == pytest.approx(100.0)


def test_clinical_tbr_is_not_a_partition_and_that_is_expected():
    """⚠️ Kontrolni test opacneho tvrzeni: stara trojice rozklad NENI.

    Kdyby nekdy zacala vychazet na 100 % i pro cil mimo 3,9, znamenalo by to,
    ze se nekdo „opravil" fixni klinicky prah TBR — a to je klinicka zmena,
    ne kosmetika.
    """
    under = gs.glucose_band_percentages(TRICKY, tir_low=3.5, tir_high=10.0)
    assert under["tbr1"] + under["tir"] + under["tar1"] > 100.0   # prekryv
    over = gs.glucose_band_percentages(TRICKY, tir_low=4.5, tir_high=9.0)
    assert over["tbr1"] + over["tir"] + over["tar1"] < 100.0      # dira


@pytest.mark.parametrize("tir_low", [3.5, 3.9, 4.5])
def test_below_target_equals_clinical_tbr_only_at_39(tir_low):
    b = gs.glucose_band_percentages(TRICKY, tir_low=tir_low, tir_high=10.0)
    if tir_low == 3.9:
        assert b["below_target"] == pytest.approx(b["tbr1"])
    else:
        assert b["below_target"] != pytest.approx(b["tbr1"])


# ═══════════════════════════════════════════════════════════════════════════
#  2. ⭐⭐ PARITA HODINKY ↔ REPORT nad TYMIZ daty
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("tir_low,tir_high", TARGETS)
def test_watch_and_report_show_the_same_numbers(tir_low, tir_high):
    """⛔ Jedina pojistka proti AUD8-004 podruhe.

    Vlevo hodinky (`cgm_window_stats._summarize` → `WindowStats`), vpravo
    DOSLOVA to, co dela `export_report.build_report_data` (ř. ~5027):
    tataz funkce, tytez prahy, totez zaokrouhleni na 1 desetinu.
    """
    rows = [_Row(v) for v in TRICKY]

    watch = cws._summarize(rows, tz=None, tir_low=tir_low, tir_high=tir_high,
                           window_h=24, min_readings=1)

    _bands = gs.glucose_band_percentages(TRICKY, tir_low=tir_low, tir_high=tir_high)
    report_tir = round(_bands["tir"], 1)
    report_tbr1 = round(_bands["tbr1"], 1)
    report_tar1 = round(_bands["tar1"], 1)
    report_below = round(_bands["below_target"], 1)

    assert watch.tir == report_tir
    assert watch.tbr == report_tbr1
    assert watch.tar == report_tar1
    assert watch.below == report_below
    # …a to, co se na obou mistech kresli jako rozdeleni celku, dava 100 %.
    assert watch.bands_sum_to_100 is True
    assert report_below + report_tir + report_tar1 == pytest.approx(100.0, abs=0.1)


def test_the_exact_105_percent_screen():
    """Rekonstrukce toho, co bylo videt na displeji."""
    # 15 % pod 3,5 | 5 % mezi 3,5 a 3,9 (prekryv) | zbytek v cili
    vals = [3.1] * 3 + [3.7] * 1 + [6.0] * 16
    b = gs.glucose_band_percentages(vals, tir_low=3.5, tir_high=10.0)
    assert b["tbr1"] + b["tir"] + b["tar1"] > 100.0            # stary displej
    assert b["below_target"] + b["tir"] + b["tar1"] == pytest.approx(100.0)


# ═══════════════════════════════════════════════════════════════════════════
#  3. Report: pruh „Cas v rozmezich" se kresli z ROZKLADU (kontrola zdroje)
# ═══════════════════════════════════════════════════════════════════════════
#
# Plny render `_build_html()` chce kompletni ReportDataResponse (integracni
# test). Guard nad zdrojovym kodem je levny a chyti presne tu regresi, o kterou
# jde: kdyby nekdo vratil do stohovaneho pruhu `tbr1`, cisla v nem zase dajou
# pres 100 %.

def _report_html_source() -> str:
    import routers.report_html as report_html_mod

    return Path(report_html_mod.__file__).read_text(encoding="utf-8")


def test_report_bars_use_the_partition_not_the_clinical_tbr():
    src = _report_html_source()
    # Tri stohovane pruhy (lekarsky souhrn, exec grid, hlavni report) —
    # cerveny segment i legenda musi brat `below_t`.
    assert src.count("round(below_t)") == 3, "pruh nekreslí pod-cílové pásmo"
    assert "round(tbr1)" not in src, (
        "stohovany pruh zase používá klinické TBR — soucet vyleze nad 100 %"
    )


def test_report_shows_clinical_hypo_next_to_the_bar():
    """Klinicke TBR z reportu nezmizelo — jen se presunulo vedle pruhu."""
    src = _report_html_source()
    assert "_bands_hypo_note" in src
    assert "klinická hypo" in src
    # a jen tehdy, kdyz se prah pacienta od 3,9 lisi (jinak by to bylo dvakrat totez)
    assert "abs(_tir_low_html - 3.9) < 0.05" in src


def test_report_data_model_carries_the_partition_band():
    from routers.export_report import ReportCGMData

    assert "below_target_percent" in ReportCGMData.model_fields
    # ⛔ Klinicke pasmo se nesmi „opravit" pryc — porad se pouziva pro TBR
    # karty, GRI i klinicka pravidla.
    assert "tbr1_percent" in ReportCGMData.model_fields


def _render(tir_low: float, tir_high: float, *, below: float, tir: float,
            tar1: float, tbr1: float) -> str:
    """Plny render `_build_html` nad umele slozenymi cisly."""
    from datetime import datetime, timezone

    from routers import export_report as er
    import routers.report_html as rh

    now = datetime.now(timezone.utc)
    data = er.ReportDataResponse(
        period_days=14,
        period_from=now.isoformat(),
        period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=tir, tbr1_percent=tbr1, tar1_percent=tar1,
            below_target_percent=below, total_readings=1000,
            avg_glucose=6.5, sensor_active_percent=95.0,
        ),
        insulin=er.ReportInsulinData(),
        quality=er.ReportDataQuality(),
        advanced={
            "user_profile": {"target_low": tir_low, "target_high": tir_high},
            "tir_std_pct": 70.0,
        },
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale="cs")


def test_rendered_report_bar_adds_up_to_100_for_a_target_under_39():
    """⭐ Presne pacient z nalezu: cil 3,5–10,0, 25 % casu pod 3,9.

    V pruhu musi byt 15 + 85 + 0 = 100 %, klinickych 25 % vedle jako
    samostatny, jinak popsany udaj.
    """
    markup = _render(3.5, 10.0, below=15.0, tir=85.0, tar1=0.0, tbr1=25.0)

    assert "Pod cílem (&lt;3,5) 15,0%" in markup  # 1432: mez s desetinnou čárkou
    assert "V cíli 3,5&#8211;10,0 85,0%" in markup or "V cíli 3,5–10,0 85,0%" in markup
    # 🟡 R-1.1 (6. 10. 2026, DO-1): dřív „z toho klinicka hypo" (25 % „z" 15 %)
    # → teď při dolní mezi < 3,9 „samostatne"; číslo beze změny.
    assert "samostatně klinická hypo &lt;3,9 mmol/L (TBR1): <b>25,0%</b>" in markup
    assert "z toho klinická hypo" not in markup
    # ⛔ 25 % se uz nikde netvari jako dil rozdeleni celku vedle 85 % v cili.
    assert "Nízká (TBR1 25.0%)" not in markup
    assert "Nízká 25.0%" not in markup
    # Sirsi nez ADA rozsah → nalepka „Cil: ≥ 70%" tam byt nesmi, misto ni
    # rozsah + poznamka s mezinarodnim (standardnim) TIR.
    assert "3,5–10,0 · vlastní cíl" in markup
    # 🔴 18. 9. 2026: poznamka se prejmenovala („Standardni TIR" →
    # „TIR ... ve dvou meritkach") a ukazuje se nove VZDY, ne jen u
    # nestandardniho cile. Test si drzi PUVODNI zamer: vedle headline TIR
    # za cilem pacienta musi byt videt i mezinarodni cislo.
    assert "dvou měřítkách" in markup
    assert "mezinárodní" in markup
    assert "70,0 %" in markup, "mezinárodní TIR (tir_std_pct) v sestavě chybí"


def test_rendered_report_is_unchanged_for_the_default_target():
    """U vychoziho cile 3,9–10,0 je „pod cilem" totez cislo jako TBR1 —
    v pruhu se tedy proti drivejsku NIC nezmenilo (jen popisek)."""
    markup = _render(3.9, 10.0, below=6.0, tir=74.0, tar1=20.0, tbr1=6.0)

    assert "Pod cílem (&lt;3,9) 6,0%" in markup  # 1432
    # zadna poznamka o klinicke hypo — byla by to tataz hodnota dvakrat
    assert "klinická hypo" not in markup
    assert "Cíl: ≥ 70%" in markup
    # ⭐ 18. 9. 2026 (rozhodnuti majitele): poznamka o DVOU MERITKACH je
    # v sestave i u standardniho cile — mezinarodni TIR je jedine cislo
    # srovnatelne s literaturou a jedine, ktere krmi Wellness Score.
    # Drive se pri shode mezi ukazovala jen nalepka „Cil: ≥ 70%".
    assert "dvou měřítkách" in markup
    assert "shoduje" in markup, "u shodnych mezi musí rict, že čísla sedi"


def test_standard_tir_label_checks_both_bounds():
    """FB-R1: nalepka „Cil: ≥ 70%" smi byt jen u ADA rozsahu.

    Do 2026-08-27 se testovala jen HORNI mez, takze cil 3,5–10,0 (sirsi nez
    konsenzus) se tvaril jako standardni a poznamka se standardnim TIR se
    vubec neukazala.

    V6-Z (PREDAT V3-15, R22): dřív ZDROJOVÝ test (hlídal doslovný řetězec
    podmínky) ⇒ přepsáno na BEHAVIORÁLNÍ: nálepku rozhoduje
    ``report_html.is_standard_tir_range`` a plný render ji musí dát jen
    rozsahu 3,9–10,0 (obě meze oboustranně).
    """
    from datetime import datetime, timezone

    import routers.report_html as rh
    from routers import export_report as er

    assert rh.is_standard_tir_range(3.9, 10.0) is True
    assert rh.is_standard_tir_range(3.5, 10.0) is False  # širší dolní mez
    assert rh.is_standard_tir_range(4.0, 10.0) is False
    assert rh.is_standard_tir_range(3.9, 13.0) is False  # horní mez (R22)
    assert rh.is_standard_tir_range(3.9, 9.0) is False

    def _render(low: float, high: float) -> str:
        now = datetime.now(timezone.utc)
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
            advanced={"user_profile": {"target_low": low, "target_high": high},
                      "tir_std_pct": 80.0},
        )
        return rh._build_html(data, [], expires_str="e", remaining_str="r",
                              snapshots=[], locale="cs")

    assert "3,9–10,0 · Cíl: ≥ 70%" in _render(3.9, 10.0)
    sirsi = _render(3.5, 10.0)
    assert "3,5–10,0 · Cíl: ≥ 70%" not in sirsi
    assert "3,5–10,0 · vlastní cíl" in sirsi
    vyssi = _render(3.9, 13.0)
    assert "3,9–13,0 · Cíl: ≥ 70%" not in vyssi
    assert "3,9–13,0 · vlastní cíl" in vyssi

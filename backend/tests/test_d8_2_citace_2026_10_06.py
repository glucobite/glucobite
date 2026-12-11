"""⭐ D8-2 (6. 10. 2026) — citace tam, kde zdroj je (T-10, T-11, T-15, T-18; K-D6-4).

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-D7-D8-REPORT-2026-10-06.md``
oddíl „#### D8-2" a ``OTAZKY-D7-D8.md`` T-10, T-11, T-15, T-18:

* S5-87 — „ideal ≥ 70 %" (trend 12 měsíců), „splnuje cil (>=70%)"
  (automatické shrnutí), „TAR1 cil < 25 % … TAR2 < 5 % | ATTD 2019"
  ⇒ ``cit("L4-01", "L4-20")``, ruční „ATTD 2019" pryč;
* S5-107 — „Cil: ≥ 70%" (KPI TIR, karta TIR), „(mezinarodni, ADA/ATTD …)"
  (poznámka o dvou měřítkách, popis Wellness Score) ⇒ ``cit("L4-01")``,
  ruční „ADA/ATTD" pryč (i u AGP, kde citace L4-16 / L4-17 už je);
* S5-108 — pediatrie ⇒ ``cit("L3-44")`` místo L4-01;
* S5-109 — „U casu pod 3,9 (kolem 5 %) … ±2 body." ⇒ ``cit("LX3-04")``;
* S5-118 — „Po snidani byva vysoko" ⇒ práh 10,0 s ``cit("L4-01")``;
* S5-122 — „CGM aktivita X % (cil > 70 %)" ⇒ ``cit("L4-01")`` (jen v reportu,
  data ``quality.warnings`` beze změny);
* S5-133 — „Pod 33 % = velmi stabilni" ⇒ „Poznamka konsenzu: < 33 %" + L4-01;
* S5-91 — „Noc = 00:00–05:59 podle mezinarodniho konsenzu" + ``cit("L4-02")``;
* S5-131 — „Muze vest k kumulativni hypoglykemii." (2 místa) + ``cit("L2-23")``;
* K-D6-4 — zóny GRI ``cit("L4-06", "L4-07")`` (vzorec dál jen L4-06).

Každý test „dnes spadne → po opravě projde". Bez DB.
"""
from __future__ import annotations

import ast
import html as _html
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from routers import export_report as er
import routers.report_html as rh
from services import report_zdroje as rz
from tests.test_report_en_p3b_2026_09_28 import _czech_hits
from tests import test_b25_report_texty_2026_10_03 as b25
from tests import test_d2_1_pod_3_9_jedna_tabulka_2026_10_03 as d21
from tests import test_d2_2_stacking_minimum_2026_10_03 as d22
from tests import test_d6_5_hlavicka_kompenzace_2026_10_05 as d65
from tests import test_d7_2_cas_v_rozmezi_trendy_2026_10_06 as d72
from tests import test_d7_6_interni_skore_nositelna_2026_10_06 as d76
from utils.i18n import translator

UTC = timezone.utc


# ── pomocníci ────────────────────────────────────────────────────────────────

def _cislo(html: str, klic: str) -> str:
    """Číslo položky ``klic`` v oddílu „Zdroje"."""
    assert 'id="zdroje"' in html, "oddil Zdroje chybí"
    oddil = html.split('id="zdroje"')[1]
    text = _html.escape(rz.ZDROJE[klic], quote=False)
    m = re.search(r"<b>\[(\d+)\]</b> " + re.escape(text), oddil)
    assert m, klic
    return m.group(1)


def _sup_za(html: str, kotva: str) -> list[set[str]]:
    """Množiny čísel citace hned za KAŽDÝM výskytem ``kotva`` (None ⇒ bez citace)."""
    vyskyty = [m.end() for m in re.finditer(re.escape(kotva), html)]
    assert vyskyty, kotva
    out = []
    for i in vyskyty:
        m = re.match(r'<sup class="cit"[^>]*>\[([\d,]+)\]</sup>', html[i:])
        out.append(set(m.group(1).split(",")) if m else None)
    return out


def _cituje(html: str, kotva: str, *klice: str) -> bool:
    """Za každým výskytem ``kotva`` stojí citace PŘESNĚ s klíči ``klice``."""
    cisla = {_cislo(html, k) for k in klice}
    return all(s == cisla for s in _sup_za(html, kotva))


@pytest.fixture(scope="module")
def html_76() -> str:
    return d76._render()


@pytest.fixture(scope="module")
def html_76_en() -> str:
    return d76._render("en")


# ── S5-87 · cíl ≥ 70 %, TAR1 / TAR2 ──────────────────────────────────────────

def test_trend_12_mesicu_cil_70_s_citaci_bez_ideal_2026_10_06():
    html = d72._render(60.0)
    assert "ideál &ge;70 %" not in html
    assert _cituje(html, f", cíl &ge;{rh.TIR_CIL_PCT_D72} %", "L4-01", "L4-20")


def test_automaticke_shrnuti_splnuje_cil_s_citaci_2026_10_06(html_76):
    assert _cituje(html_76, "— splňuje cíl (>=70%)", "L4-01", "L4-20")


def test_automaticke_shrnuti_vlastni_cil_s_citaci_2026_10_06():
    # vlastní cíl 3,9–12,0, mezinárodní TIR 60 % ⇒ „pod cilem (>=70%)"
    html = d65._render(tir=80.0, tir_std=60.0, target_high=12.0)
    assert _cituje(html, "— pod cílem (>=70%)", "L4-01", "L4-20")
    html = d65._render(tir=80.0, tir_std=None, target_high=12.0)
    assert _cituje(html, "nelze hodnotit proti cíli (>=70%).", "L4-01", "L4-20")


def test_tar_cile_bez_attd_2019_s_citaci_2026_10_06(html_76):
    assert "ATTD 2019" not in html_76
    # 🟡 D8-9: v CZ desetinná čárka (dřív „13.9" / „10.0" s tečkou, ❔ D8-2).
    assert _cituje(html_76, "TAR2 (&gt;13,9 mmol/L): cíl &lt;5%",
                   "L4-01", "L4-20")
    assert "TAR1 (&gt;10,0 mmol/L): cíl &lt;25% &nbsp;|&nbsp;" in html_76
    assert "TAR2 (&gt;13.9 mmol/L)" not in html_76 and "TAR1 (&gt;10.0 mmol/L)" not in html_76


def test_tar_cile_z_tabulky_b207_2026_10_06(monkeypatch):
    monkeypatch.setitem(er.SEMAFOR_PRAHY_B207, "nad_10_0", 30.0)
    monkeypatch.setitem(er.SEMAFOR_PRAHY_B207, "nad_13_9", 6.0)
    html = d76._render()
    assert "cíl &lt;30% &nbsp;|&nbsp; TAR2" in html and "cíl &lt;6%<sup" in html


# ── S5-107 · cíl ≥ 70 % bez ruční „ADA/ATTD" ─────────────────────────────────

def test_bez_rucniho_ada_attd_v_reportu_2026_10_06(html_76):
    assert "ADA/ATTD" not in html_76
    assert "Primární vizuál dle ADA/ATTD" not in html_76


def test_dve_meritka_tir_cil_s_citaci_2026_10_06():
    note = rh.build_tir_scale_note(tir_patient=80.0, tir_low=3.9, tir_high=12.0,
                                   tir_std=65.0)
    assert "ADA/ATTD" not in note
    html = rh.ocisluj(note + rz.ODDIL_ZNACKA, nadpis="Zdroje", uvod="")[0]
    assert _cituje(html, f"(mezinárodní 3,9&#8211;10,0 mmol/L, cíl &#8805;{rh.TIR_CIL_PCT_D72} %",
                   "L4-01")
    assert "): <b>65,0 %</b>" in html


def test_wellness_popis_tir_cil_s_citaci_2026_10_06(html_76):
    assert _cituje(html_76, f"cílové rozmezí (cíl &#8805;{rh.TIR_CIL_PCT_D72} % času v pásmu",
                   "L4-01")


def test_karta_a_kpi_tir_cil_s_citaci_2026_10_06(html_76):
    # karta TIR (L4-01) a karta Aktivita senzoru (už dřív L4-01 + L4-20)
    l401, l420 = _cislo(html_76, "L4-01"), _cislo(html_76, "L4-20")
    assert _sup_za(html_76, '<div class="ms">Cíl: >= 70%') == [{l401}, {l401, l420}]
    assert _cituje(html_76, " · Cíl: ≥ 70%", "L4-01")
    assert _cituje(html_76, ". Zlepšení TIR o 5 % je podle konsenzu klinicky významné.", "L4-01")


def test_karta_tir_vlastni_cil_s_citaci_2026_10_06():
    html = d65._render(tir=80.0, tir_std=60.0, target_high=12.0)
    assert _cituje(html, "Cíl >= 70% platí jen pro mezinárodní TIR", "L4-01")


def test_agp_bez_ada_attd_citace_zustava_2026_10_06(html_76):
    assert _cituje(html_76, "Primární vizuál dle konsenzu.", "L4-16", "L4-17")


# ── S5-108 · pediatrie L3-44 ─────────────────────────────────────────────────

def test_pediatrie_cituje_ispad_l3_44_2026_10_06():
    html = d21._render(2.5, age_group="pediatrie")
    assert _cituje(html, "Pediatrie (&lt;18 let): TIR ≥70%, TBR &lt;4%", "L3-44")


# ── S5-109 · přesnost času pod 3,9 ───────────────────────────────────────────

def test_presnost_casu_pod_3_9_cituje_lx3_04_2026_10_06(html_76):
    assert _cituje(html_76, "je to za 14 dní zhruba &#177;&#160;2 body.", "LX3-04")


# ── S5-118 · po snídani vysoko ───────────────────────────────────────────────

def test_po_snidani_vysoko_prah_10_s_citaci_2026_10_06():
    html = b25._render("cs")
    # 🟡 D8-9: „(nad 10,0" s čárkou (dřív „(nad 10.0").
    assert _cituje(html, "11,2&#160;mmol/L (nad 10,0", "L4-01")
    assert "(nad 10.0" not in html
    # text, který hlídá B25, zůstává
    assert "Po snídani bývá vysoko — medián vrcholu: 11,2 mmol/L" in b25._visible(html)


def test_po_snidani_pod_10_bez_prahu_2026_10_06():
    adv = dict(b25.ADV, po_snidani={"dni": 8, "median_vrchol": 9.4, "median_min": 60})
    html = b25._render("cs", adv=adv)
    assert "Po snídani &#8212; medián vrcholu: 9,4&#160;mmol/L;" in html
    assert "(nad 10.0" not in html


# ── S5-122 · CGM aktivita v kvalitě dat ──────────────────────────────────────

def _render_kvalita(locale: str = "cs") -> str:
    now = datetime.now(UTC)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
                             below_target_percent=1.0, total_readings=2500,
                             avg_glucose=7.0, sensor_active_percent=60.0),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(
            warnings=[translator(locale)("report.quality.cgm", percent=60.0),
                      translator(locale)("report.quality.no_iob")]),
        advanced={"user_profile": {"target_low": 3.9, "target_high": 10.0},
                  "tir_std_pct": 80.0},
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def test_kvalita_dat_cgm_aktivita_cituje_l4_01_2026_10_06():
    html = _render_kvalita()
    assert _cituje(html, '<div class="warn">CGM aktivita 60% (cíl >70%)', "L4-01")
    # jiné varování citaci nedostane
    # 🟡 R-1.7 (6. 10. 2026, N-4): varování „… Naskenujte pero." se v HTML tiskne
    # jako „Chybí data aktivního inzulinu (IOB)." (data beze změny) ⇒ nová kotva.
    assert _sup_za(html, "Chyb&#237; data aktivn&#237;ho inzulinu (IOB).") == [None]
    assert "Naskenujte pero" not in html


def test_kvalita_dat_data_beze_zmeny_2026_10_06():
    """Text varování v datech (export_report) beze změny — značka citace jen v HTML."""
    assert translator("cs")("report.quality.cgm", percent=60.0) == "CGM aktivita 60% (cíl >70%)"
    assert "⟦" not in translator("cs")("report.quality.cgm", percent=60.0)


def test_kvalita_dat_en_cituje_bez_cestiny_2026_10_06():
    html = _render_kvalita("en")
    assert _czech_hits(html) == [], _czech_hits(html)
    assert _cituje(html, '<div class="warn">CGM active 60% (target >70%)', "L4-01")


# ── S5-133 · CV < 33 % ───────────────────────────────────────────────────────

def test_cv_poznamka_konsenzu_33_bez_velmi_stabilni_2026_10_06(html_76):
    assert "velmi stabilní" not in html_76
    kotva = f"Poznámka konsenzu: &lt;{rh.CV_POZNAMKA_PCT_D82}&#160;%"
    assert len(_sup_za(html_76, kotva)) == 2  # karta CV + tabulka CGM statistik
    assert _cituje(html_76, kotva, "L4-01")


# ── S5-91 · noc 00:00–05:59 ──────────────────────────────────────────────────

def test_noc_podle_konsenzu_cituje_l4_02_2026_10_06(html_76):
    assert _cituje(html_76, "Noc = 00:00&#8211;05:59 podle mezinárodního konsenzu", "L4-02")
    assert ("podle mezinárodního konsenzu" in html_76
            and ". Pozdní večer ukazujeme zvlášť, protože sem padají hypa po večeři a "
                "večerní dávce. Hypo epizoda přes půlnoc se počítá do okna, kde začala." in html_76)


# ── S5-131 · stacking ────────────────────────────────────────────────────────

@pytest.mark.parametrize("zname,stacking,celkem", [(30, 12, 60), (0, 0, 40)])
def test_stacking_kumulativni_hypo_cituje_l2_23_2026_10_06(zname, stacking, celkem):
    html = d22._render(d22._stats(zname, stacking, celkem))
    assert _cituje(html, "Může vést k kumulativní hypoglykemii.", "L2-23")


# ── K-D6-4 · zóny GRI ────────────────────────────────────────────────────────

def test_gri_zony_l4_06_a_l4_07_vzorec_jen_l4_06_2026_10_06():
    html = d65._render(gri=15.0)
    cisla = {_cislo(html, "L4-06"), _cislo(html, "L4-07")}
    assert _sup_za(d65._gri_karta(html), ">zóna A") == [cisla]
    assert _cituje(html, "zóny A&#8211;E: A 0&#8211;20 &#8230; E 81&#8211;100", "L4-06", "L4-07")
    assert _cituje(html, "GRI = 3,0×VLow + 2,4×Low + 1,6×VHigh + 0,8×High", "L4-06")


# ── EN a šablona ─────────────────────────────────────────────────────────────

def test_anglicky_report_bez_cestiny_d8_2_2026_10_06(html_76_en):
    htmls = [html_76_en, d72._render(60.0, locale="en"), b25._render("en"),
             d21._render(2.5, age_group="pediatrie", locale="en"),
             d22._render(d22._stats(30, 12), locale="en"),
             d65._render(tir=80.0, tir_std=60.0, target_high=12.0, locale="en")]
    for h in htmls:
        assert _czech_hits(h) == [], _czech_hits(h)
        for stare in ("ATTD 2019", "ADA/ATTD", "very stable", "ideál &ge;70"):
            assert stare not in h, stare
    en = html_76_en
    assert _cituje(en, f"Consensus note: &lt;{rh.CV_POZNAMKA_PCT_D82}&#160;%", "L4-01")
    assert _cituje(en, "Night = 00:00&#8211;05:59 according to the international consensus",
                   "L4-02")
    assert _cituje(en, "TAR2 (&gt;13.9 mmol/L): target &lt;5%", "L4-01", "L4-20")
    assert _cituje(en, f"target range (target &#8805;{rh.TIR_CIL_PCT_D72} % time in range",
                   "L4-01")
    assert _cituje(b25._render("en"), "11.2&#160;mmol/L (above 10.0", "L4-01")
    assert _cituje(d72._render(60.0, locale="en"), ", target &ge;70 %", "L4-01", "L4-20")


def test_sablona_bez_rucnich_odkazu_2026_10_06():
    """V tištěných řetězcích šablony (bez docstringů) nezůstal ruční odkaz."""
    src = Path(rh.__file__).read_text(encoding="utf-8")
    strom = ast.parse(src)
    doc = set()
    for u in ast.walk(strom):
        if isinstance(u, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if u.body and isinstance(u.body[0], ast.Expr) and isinstance(
                    getattr(u.body[0], "value", None), ast.Constant):
                doc.add(id(u.body[0].value))
    retezce = [u.value for u in ast.walk(strom)
               if isinstance(u, ast.Constant) and isinstance(u.value, str) and id(u) not in doc]
    for fraze in ("ATTD 2019", "ADA/ATTD", "velmi stabilní", "ideál &ge;70"):
        assert [r[:80] for r in retezce if fraze in r] == [], fraze

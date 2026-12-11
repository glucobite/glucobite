"""⭐ D8-1 (6. 10. 2026, T-31): registr citací a ZDROJE.md pro věty reportu D8.

Zadání: docs/audit-overeni-2026-10-02/PROMPT-D7-D8-REPORT-2026-10-06.md, bod D8-1.

* Do ``report_zdroje.ZDROJE`` přibývá 1:1 z ``ZDROJE.md``: L4-07, L3-04, L3-44,
  L4-22b, L5-46, L2-23, L2-35 (D8-4: kód IOB = vzorec oref0) a z doplňku
  ``ZDROJE-DOPLNEK-D8.md`` LX5-01 až LX5-04 (řádek „Citace pro registr").
* ``ZDROJE.md`` dostává oddíl ``### LX5 — report D8 (doplněno 6. 10. 2026)``
  za ``### LX4`` (1:1 z doplňku) a k ostatním poznámku „V reportu jako cit(...)".
* Citace se v tomto bodu do reportu NEpřipojují (to je D8-2 a dál) ⇒ render se
  ověřuje přes :func:`report_zdroje.ocisluj` (krok, který skládá oddíl „Zdroje").

Dnes (před D8-1) spadne: klíče v registru nejsou, ``cit("LX5-01")`` hodí
KeyError, oddíl LX5 v ZDROJE.md chybí.
"""
from __future__ import annotations

import html as _html
import re
from pathlib import Path

import pytest

from services import report_zdroje as rz
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

_DOCS = Path(__file__).resolve().parents[2] / "docs"
_ZDROJE_MD = _DOCS / "audit-medicinsky-2026-10" / "ZDROJE.md"
_DOPLNEK = _DOCS / "audit-overeni-2026-10-02" / "ZDROJE-DOPLNEK-D8.md"

_Z_ZDROJE_MD = ("L4-07", "L3-04", "L3-44", "L4-22b", "L5-46", "L2-23", "L2-35")
_LX5 = ("LX5-01", "LX5-02", "LX5-03", "LX5-04")
_NOVE = _Z_ZDROJE_MD + _LX5

_docs = pytest.mark.skipif(not _ZDROJE_MD.exists() or not _DOPLNEK.exists(),
                           reason="docs/ není v kontejneru")


def _citace_pro_registr() -> dict[str, str]:
    """Klíč → text z řádku „Citace pro registr" v doplňku D8."""
    md = _DOPLNEK.read_text(encoding="utf-8")
    out: dict[str, str] = {}
    for blok in re.split(r"\n(?=\*\*LX5-0\d\*\*)", md):
        k = re.match(r"\*\*(LX5-0\d)\*\*", blok)
        if not k:
            continue
        m = re.search(r"\*\*Citace pro registr:\*\* `([^`]+)`", blok)
        assert m, k.group(1)
        out[k.group(1)] = m.group(1)
    return out


# ─── a) registr ──────────────────────────────────────────────────────────────

def test_d8_1_nove_klice_jsou_v_registru_2026_10_06():
    chybi = [k for k in _NOVE if k not in rz.ZDROJE]
    assert not chybi, chybi
    for k in _NOVE:
        assert rz.cit(k) == "⟦CIT:" + k + "⟧"


def test_d8_1_texty_z_zdroje_md_2026_10_06():
    """Modely: text registru = autoři, název, časopis, rok, strany, DOI ze ZDROJE.md."""
    assert rz.ZDROJE["L2-23"] == (
        "Walsh J, Roberts R, Heinemann L. Confusion Regarding Duration of Insulin Action: "
        "A Potential Source for Major Insulin Dose Errors by Bolus Calculators. "
        "J Diabetes Sci Technol. 2014;8(1):170-178. doi:10.1177/1932296813514319")
    assert rz.ZDROJE["L3-04"] == (
        "Bell KJ, Smart CE, Steil GM, Brand-Miller JC, King B, Wolpert HA. Impact of fat, "
        "protein, and glycemic index on postprandial glucose control in type 1 diabetes… "
        "Diabetes Care. 2015;38(6):1008-1015. doi:10.2337/dc15-0100")
    assert rz.ZDROJE["L3-44"] == (
        "de Bock M, Codner E, Craig ME, et al. ISPAD Clinical Practice Consensus Guidelines "
        "2022: Glycemic targets and glucose monitoring for children, adolescents, and young "
        "people with diabetes. Pediatr Diabetes. 2022;23(8):1270-1276. doi:10.1111/pedi.13455")
    assert rz.ZDROJE["L4-07"] == (
        "Diabetes Technology Society. Glycemia Risk Index. https://www.diabetestechnology.org/gri/")
    assert rz.ZDROJE["L4-22b"] == (
        "American Diabetes Association Professional Practice Committee. 5. Facilitating "
        "Positive Health Behaviors and Well-being to Improve Health Outcomes: Standards of "
        "Care in Diabetes—2026. Diabetes Care. 2026;49(Suppl 1):S89-S131. "
        "doi:10.2337/dc26-S005")
    assert rz.ZDROJE["L5-46"] == (
        "Graveling AJ, Frier BM. The risks of nocturnal hypoglycaemia in insulin-treated "
        "diabetes. Diabetes Res Clin Pract. 2017;133:30-39. doi:10.1016/j.diabres.2017.08.012")
    assert "https://github.com/openaps/oref0" in rz.ZDROJE["L2-35"]
    # stejný článek jen jednou (vzor L1-19 / L2-45)
    for duplikat in ("L4-25", "L6-17", "L6-28", "L3-46"):
        assert duplikat not in rz.ZDROJE
    assert sum("de Bock M" in t for t in rz.ZDROJE.values()) == 1
    assert sum("Walsh J, Roberts R, Heinemann L" in t for t in rz.ZDROJE.values()) == 1


@_docs
def test_d8_1_kusy_textu_jsou_doslova_v_zdroje_md_2026_10_06():
    """⛔ nic z hlavy: názvy a autoři jsou v ZDROJE.md doslova (bez Markdownu)."""
    md = _ZDROJE_MD.read_text(encoding="utf-8").replace("*", "")
    for kus in (
        "Walsh J, Roberts R, Heinemann L. Confusion Regarding Duration of Insulin Action: "
        "A Potential Source for Major Insulin Dose Errors by Bolus Calculators.",
        "Bell KJ, Smart CE, Steil GM, Brand-Miller JC, King B, Wolpert HA. Impact of fat, "
        "protein, and glycemic index on postprandial glucose control in type 1 diabetes…",
        "de Bock M, Codner E, Craig ME, et al. ISPAD Clinical Practice Consensus Guidelines "
        "2022: Glycemic targets and glucose monitoring for children, adolescents, and young "
        "people with diabetes.",
        "Diabetes Technology Society. Glycemia Risk Index (web, https://www.diabetestechnology.org/gri/)",
        "American Diabetes Association Professional Practice Committee. 5. Facilitating "
        "Positive Health Behaviors and Well-being to Improve Health Outcomes: Standards of "
        "Care in Diabetes—2026.",
        "10.2337/dc26-S005",
        "Graveling AJ, Frier BM. The risks of nocturnal hypoglycaemia in insulin-treated diabetes.",
        "OpenAPS oref0 — zdrojový kód `lib/iob/calculate.js`, `lib/iob/total.js`, "
        "`lib/iob/history.js`. https://github.com/openaps/oref0",
    ):
        assert kus in md, kus


@_docs
def test_d8_1_lx5_presne_citace_pro_registr_2026_10_06():
    citace = _citace_pro_registr()
    assert sorted(citace) == list(_LX5)
    for k in _LX5:
        assert rz.ZDROJE[k] == citace[k], k


# ─── b) ZDROJE.md ────────────────────────────────────────────────────────────

@_docs
def test_d8_1_kazdy_novy_klic_je_v_zdroje_md_s_poznamkou_2026_10_06():
    md = _ZDROJE_MD.read_text(encoding="utf-8")
    for k in _NOVE:
        assert md.count("**" + k + "**") >= 1, k
    for k in _Z_ZDROJE_MD:
        assert 'V reportu jako `cit("' + k + '")`' in md, k


@_docs
def test_d8_1_oddil_lx5_za_lx4_jedna_ku_jedne_z_doplnku_2026_10_06():
    md = _ZDROJE_MD.read_text(encoding="utf-8")
    dop = _DOPLNEK.read_text(encoding="utf-8")
    nadpis = "### LX5 — report D8 (doplněno 6. 10. 2026)"
    assert md.count("\n" + nadpis + "\n") == 1
    i_lx4, i_lx5, i_lx1 = (md.index("### LX4 — modely"), md.index("\n" + nadpis + "\n"),
                           md.index("### LX1 — jídla a pizza"))
    assert i_lx4 < i_lx5 < i_lx1
    # 1:1 = celý oddíl doplňku od nadpisu do konce (vč. „Nenalezeno / nevracet")
    blok = dop[dop.index("\n" + nadpis + "\n") + 1:].rstrip("\n")
    assert blok in md
    for k in _LX5:
        assert md.count("**" + k + "**") == 1, k


# ─── c) render: citace ⇒ položka v oddílu „Zdroje" ──────────────────────────

def test_d8_1_render_s_citaci_vypise_polozku_ve_zdrojich_2026_10_06():
    markup = "".join(f"<p>veta {i}{rz.cit(k)}</p>" for i, k in enumerate(_NOVE)) + rz.ODDIL_ZNACKA
    out, poradi = rz.ocisluj(markup, nadpis="Zdroje", uvod="u")
    assert poradi == list(_NOVE)
    oddil = out.split('id="zdroje"')[1]
    for i, k in enumerate(_NOVE, start=1):
        assert f"<b>[{i}]</b> " + _html.escape(rz.ZDROJE[k], quote=False) in oddil, k
    assert "⟦" not in out


def test_d8_1_citace_bez_cestiny_pro_en_report_2026_10_06():
    """Citace jsou stejné pro cs i en ⇒ ⛔ česky (L2-35 má v ZDROJE.md české metadata)."""
    for k in _NOVE:
        assert not _czech_hits(rz.ZDROJE[k]), (k, _czech_hits(rz.ZDROJE[k]))


@_docs
def test_d8_1_strazni_test_registru_zeleny_2026_10_06():
    from tests.test_report_b19_2026_10_02 import test_b19_7_registr_jen_ze_zdroje_md_2026_10_02
    test_b19_7_registr_jen_ze_zdroje_md_2026_10_02()

"""⭐ D8-9 (6. 10. 2026) — desetinná tečka v anglickém reportu + cache v23.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-D7-D8-REPORT-2026-10-06.md``
oddíl „#### D8-9" (T-30, T-33, T-35): v anglickém reportu desetinná TEČKA
u čísel, která šablona skládá mimo český fragment katalogu (D6 / D7 / D8:
„3,9–10,0" → „3.9–10.0", „7,0–7,5" → „7.0–7.5", popisek čáry „< 7,5 %"
→ „< 7.5 %"). Jedno místo: ``report_html._carka_d89`` + ContextVar, kterou
nastaví ``_build_html`` podle ``locale``. Český report beze změny (kromě
„13.9" / „10.0" s tečkou v CZ — ❔ D8-2 — teď „13,9" / „10,0").

Cache ``gb024-v22`` → ``gb024-v23``: stará cache nemá pole
``eating_window.late_meal_night_hyper_pct_d86`` (D8-6) ⇒ box pozdního jídla by
se do její expirace nekreslil; nová verze změní klíč cache.

Modelové situace: 70letý pacient EN (cíl HbA1c 7.0–7.5 / 8.0, čára 7.5), PPG
< 10.0, legenda heatmapy průměru a SD, ADA 0.4–1.0 U/kg/den a 4.4–7.2 mmol/L,
TAR1 / TAR2 v lékařském souhrnu, box pozdního jídla.

Každý test „dnes spadne → po opravě projde" (kromě pojistky „CZ beze změny",
která prochází i před). Bez DB (``--noconftest``).
"""
from __future__ import annotations

import html as _html
import re

import pytest

import routers.report_html as rh
from tests import test_d6_6_inzulin_bazal_nalacno_2026_10_05 as d66
from tests import test_d7_5_heatmapy_glykemie_2026_10_06 as d75
from tests import test_d7_6_interni_skore_nositelna_2026_10_06 as d76
from tests import test_d8_6_prahy_zjisteni_2026_10_06 as d86
from tests import test_d8_8_cile_kategorie_2026_10_06 as d88
from tests import test_report_en_p3b_2026_09_28 as p3b
from tests.test_b25_report_texty_2026_10_03 import _render as b25_render

# Desetinná čárka: číslice , číslice, která NENÍ oddělovač tisíců (4,000).
_CARKA = re.compile(r"\d,\d(?!\d\d)")


def _viditelny_text(html: str) -> str:
    """Text stránky bez <script>/<style>, tagů a seznamů citací „[1,4]"."""
    t = re.sub(r"<script\b.*?</script>", " ", html, flags=re.S)
    t = re.sub(r"<style\b.*?</style>", " ", t, flags=re.S)
    t = _html.unescape(re.sub(r"<[^>]+>", "", t))
    return re.sub(r"\[\d+(?:,\d+)*\]", "[]", t)


def _carky(html: str) -> list[str]:
    t = _viditelny_text(html)
    return [t[max(0, m.start() - 30):m.end() + 15] for m in _CARKA.finditer(t)]


# ── D8-8: cíle HbA1c a PPG ────────────────────────────────────────────────────

def test_en_hba1c_seniori_desetinna_tecka_2026_10_06():
    html = d88._render(age_group="senior", locale="en")
    assert "healthy older adults &lt;&#160;7.0&#8211;7.5&#160;%" in html
    assert "more complex health status &lt;&#160;8.0&#160;% (ADA 2026)" in html
    assert "7,0&#8211;7,5" not in html and "8,0&#160;%" not in html


def test_en_cara_grafu_hba1c_7_5_2026_10_06():
    html = d88._render(age_group="senior", locale="en")
    i = html.index("getElementById('hba1cTrendChart')")
    js = html[i:html.index("})();", i)]
    assert "content:'< 7.5 % (ADA 2026, 65+)'" in js
    assert "< 7,5 %" not in js


def test_en_ppg_10_0_2026_10_06():
    html = d88._render(locale="en")
    assert "1&#8211;2 h after the start of a meal &lt;&#160;10.0&#160;mmol/L" in html
    assert "10,0&#160;mmol/L" not in html


def test_cz_cile_beze_zmeny_s_carkou_2026_10_06():
    """Pojistka: český report má dál desetinnou čárku (prochází i před opravou)."""
    html = d88._render(age_group="senior")
    assert "zdraví senioři &lt;&#160;7,0&#8211;7,5&#160;%" in html
    assert "content:'< 7,5 % (ADA 2026, 65+)'" in html
    assert ("ADA uvádí pro kapilární glykemii 1&#8211;2 h po začátku jídla &lt;&#160;"
            "10,0&#160;mmol/L") in d88._render()


# ── D7-5: legenda heatmap ─────────────────────────────────────────────────────

def test_en_legenda_heatmap_prumer_a_sd_2026_10_06():
    html = d75._render(locale="en")
    t = _viditelny_text(html)
    for ok in ("3.9–10.0", "10.0–13.9", ">13.9", "SD <0.5", "SD 0.5–1.0", "SD 1.5–2.0", "SD ≥2.0"):
        assert ok in t, ok
    for stare in ("3,9–10,0", "SD 0,5–1,0", "SD <0,5"):
        assert stare not in t, stare


# ── D6-6: rozmezí ADA 2026 ────────────────────────────────────────────────────

def test_en_rozmezi_ada_tdd_a_nalacno_2026_10_06():
    html = d66._render(locale="en")
    t = _viditelny_text(html)
    assert "0.4–1.0 U/kg/day" in t
    assert "4.4–7.2 mmol/L" in t
    assert "0,4–1,0" not in t and "4,4–7,2" not in t


# ── D8-2: TAR v lékařském souhrnu, „(nad 10,0" ────────────────────────────────

def test_tar_souhrn_cz_carka_en_tecka_2026_10_06():
    cz = d76._render()
    assert "TAR1 (&gt;10,0 mmol/L): cíl &lt;25%" in cz
    assert "TAR2 (&gt;13,9 mmol/L): cíl &lt;5%" in cz
    assert "TAR2 (&gt;13.9 mmol/L)" not in cz and "TAR1 (&gt;10.0 mmol/L)" not in cz
    en = d76._render(locale="en")
    assert "TAR2 (&gt;13.9 mmol/L): target &lt;5%" in en
    assert "TAR1 (&gt;10.0 mmol/L)" in en


def test_po_snidani_nad_10_cz_carka_en_tecka_2026_10_06():
    assert "mmol/L (nad 10,0<sup" in b25_render("cs")
    en = b25_render("en")
    assert "(above 10.0<sup" in en and "10,0" not in _viditelny_text(en)


# ── D8-6: box pozdního jídla v EN ─────────────────────────────────────────────

def test_en_box_pozdniho_jidla_tecka_2026_10_06():
    html = d86._render(d86._ew(60.0), "en")
    t = _viditelny_text(html)
    assert "10.0 mmol/L" in t and "11.0 mmol/L" in t
    assert "10,0 mmol/L" not in t and "11,0 mmol/L" not in t


# ── celoplošně: viditelný text EN renderů bez desetinné čárky ────────────────

@pytest.mark.parametrize("render", [
    lambda: d88._render(age_group="senior", locale="en"),
    lambda: d88._render(locale="en"),
    lambda: d75._render(locale="en"),
    lambda: d75._render(locale="en", target_high=12.0),
    lambda: d76._render(locale="en"),
    lambda: d66._render(locale="en"),
    lambda: p3b._render("en"),
    lambda: b25_render("en"),
    lambda: d86._render(d86._ew(60.0), "en"),
], ids=["d88_senior", "d88", "d75", "d75_cil12", "d76", "d66", "p3b", "b25", "d86"])
def test_en_viditelny_text_bez_desetinne_carky_2026_10_06(render):
    assert _carky(render()) == []


# ── oddělovač podle jazyka: jedno místo, po renderu zpět ─────────────────────

def test_helper_podle_jazyka_a_navrat_po_renderu_2026_10_06():
    assert rh._cislo_cz_d73(3.9) == "3,9"
    d88._render(locale="en")
    # po EN renderu se modulové funkce chovají zase česky (ContextVar vrácena)
    assert rh._cislo_cz_d73(3.9) == "3,9"
    assert rh._cislo_cz(2.5) == "2,5"
    assert rh._rozmezi_cz_d66(0.4, 1.0) == "0,4&#8211;1,0"
    tok = rh._DESETINNA_CARKA_D89.set(False)
    try:
        assert rh._cislo_cz_d73(13.9) == "13.9"
        assert rh._rozmezi_cz_d66(0.4, 1.0) == "0.4&#8211;1.0"
        assert rh.hba1c_cara_d88(True)[1] == "< 7.5 % (ADA 2026, 65+)"
    finally:
        rh._DESETINNA_CARKA_D89.reset(tok)


def test_navrat_i_po_chybe_renderu_2026_10_06():
    with pytest.raises(Exception):
        rh._build_html(None, [], locale="en")
    assert rh._cislo_cz_d73(10.0) == "10,0"


# ── cache v23 ─────────────────────────────────────────────────────────────────

def test_cache_verze_v23_2026_10_06():
    # 🟡 R-1.9 (7. 10. 2026): pátá kontrola verze (zadání znalo 4) — bump cache
    # v23 → v24 (R-1.9 mění zobrazené počty v datech reportu).
    assert rh._REPORT_CACHE_SCHEMA_VERSION == "gb024-v27"  # diakritika 20. 11. 2026: v25 → v26; V3-2 / V3-5 24. 11.: v27


def test_cache_klic_se_zmenil_2026_10_06(monkeypatch):
    """Bump je účinný: stejná data, okno a jazyk ⇒ jiný klíč než ve v22 ⇒
    artefakt bez `late_meal_night_hyper_pct_d86` (D8-6) se nenačte."""
    args = (7, 14, "en", "rev-1", "2026-10-06")
    novy = rh._report_cache_key(*args)
    monkeypatch.setattr(rh, "_REPORT_CACHE_SCHEMA_VERSION", "gb024-v22")
    stary = rh._report_cache_key(*args)
    assert novy != stary
    assert novy.startswith("u7-") and stary.startswith("u7-")

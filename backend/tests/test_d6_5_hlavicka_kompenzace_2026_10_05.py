"""⭐ D6-5 (5. 10. 2026, S5-01 / S5-20 / S5-93, rozhodnutí 1) — hlavička
kompenzace, klíčová zjištění, zóny GRI.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-PREVZETI-D5-A-D6-2026-10-05.md``
oddíl „### D6-5":

a) Hlavička: „Vyborna / Dobra / Prijatelna kompenzace / Kompenzace pod cilem"
   z GMI a prahů 85 / 50 % (bez zdroje) → jen „Cas v rozmezi X % (3,9–10,0)
   — cil ≥ 70 % splnen / nesplnen" + ``cit("L4-01")``, dvě barvy. Hypo větev
   (pod 3,0 ≥ 1 % nebo pod 3,9 ≥ cíl) zůstává + ``cit("L4-01")``, větev
   „málo dat" zůstává.
b) Klíčová zjištění: „Vyborna kompenzace … vyrazne nad cilem 70%" a „Dobra
   kompenzace" → jedno „TIR X % splnuje cil ≥ 70 %" + ``cit("L4-01")``.
c) GRI: „0-20 = vyborna" a slovní zóny → zóny A–E + ``cit("L4-06")``.

Modely: TIR 90 % / GMI 6,2 ⇒ hlavička bez „Vyborna"; TIR 60 % ⇒ „nesplnen";
TBR 6 % ⇒ hypo větev; GRI 15 ⇒ „zona A".

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh
from services import glucose_stats as gs

UTC = timezone.utc

_SLOVNI = ("Výborná", "Dobrá kompenzace", "Přijatelná", "Kompenzace pod cílem",
           "výrazně nad cílem")
_CIT = r'<sup class="cit"[^>]*>\[?\d+'


def _blok() -> dict:
    return {"tir_percent": 80.0, "tbr1_percent": 0.5, "tbr2_percent": 0.0,
            "tar1_percent": 19.5, "avg_cgm": 7.0, "reading_count": 500,
            "below_target_percent": 0.5, "min_cgm": 3.5}


def _render(*, tir: float = 90.0, tbr1: float = 0.5, tbr2: float = 0.0,
            gmi: float = 6.2, gri: float = 15.0, tir_std="=",
            target_high: float = 10.0, locale: str = "cs") -> str:
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": target_high},
           "night_stats": _blok(), "day_stats": _blok(),
           "late_evening_stats": _blok(),
           "hypo_level2": 0, "hypo_count": 0, "hypo_events_l2": []}
    if tir_std == "=":
        adv["tir_std_pct"] = tir
    elif tir_std is not None:
        adv["tir_std_pct"] = tir_std
    cgm = er.ReportCGMData(
        tir_percent=tir, tbr1_percent=tbr1, tbr2_percent=tbr2,
        tar1_percent=max(0.0, 100.0 - tir - tbr1), below_target_percent=tbr1,
        total_readings=4000, avg_glucose=7.0, sensor_active_percent=95.0,
        gmi_percent=gmi, gri=gri)
    cgm.gri_zone = gs.gri_zone(gri)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(), cgm=cgm,
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(), advanced=adv)
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _hlavicky(html: str) -> list[tuple[str, str]]:
    """(barva, text) obou zobrazení hodnocení — hero a lékařský souhrn."""
    vzory = (
        r'background:(#[0-9A-Fa-f]{6});color:#1A237E;padding:6px 14px;border-radius:20px;'
        r'font-size:13px;font-weight:700">(.*?)</div>',
        r'background:(#[0-9A-Fa-f]{6});color:#1A237E;padding:4px 12px;border-radius:14px;'
        r'font-size:12px;font-weight:700;margin-bottom:6px">(.*?)</div>',
    )
    out = []
    for v in vzory:
        m = re.search(v, html, re.S)
        assert m, v
        out.append((m.group(1), m.group(2)))
    return out


def _zjisteni(html: str) -> list[str]:
    return re.findall(r'border-bottom:1px solid #f0f0f0">(.*?)</div>', html, re.S)


# ─── a) hlavička ─────────────────────────────────────────────────────────────

def test_hlavicka_tir_90_gmi_6_2_bez_vyborna_2026_10_05():
    """Dnes: „🏆 Vyborna kompenzace" (TIR ≥ 85 a GMI < 6,5)."""
    for barva, text in _hlavicky(_render(tir=90.0, gmi=6.2)):
        for slovo in _SLOVNI:
            assert slovo not in text, slovo
        assert text.startswith(
            "&#9989; Čas v rozmezí 90,0 % (3,9&#8211;10,0) &#8212; cíl &#8805;&#160;70 % splněn")
        assert re.search(r"splněn" + _CIT, text)
        assert barva == "#C8E6C9"


def test_hlavicka_tir_60_nesplnen_2026_10_05():
    """Dnes: „⚠️ Prijatelna kompenzace" (práh 50 % bez zdroje)."""
    for barva, text in _hlavicky(_render(tir=60.0)):
        assert "Přijatelná" not in text
        assert "Čas v rozmezí 60,0 % (3,9&#8211;10,0) &#8212; cíl &#8805;&#160;70 % nesplněn" in text
        assert re.search(r"nesplněn" + _CIT, text)
        assert barva == "#FFE082"


def test_hlavicka_bez_gmi_a_prahu_85_50_jen_dve_barvy_2026_10_05():
    """GMI v podmínce ani prahy 85 / 50 už nerozhodují: TIR 75 + GMI 8,0
    (dřív „Prijatelna") ⇒ splněn; TIR 40 (dřív „Kompenzace pod cilem",
    červeně) ⇒ nesplněn stejnou barvou jako 60 %."""
    barvy = set()
    for tir, gmi, ceka in ((75.0, 8.0, "splněn"), (95.0, 7.5, "splněn"),
                           (60.0, 6.0, "nesplněn"), (40.0, 6.0, "nesplněn")):
        for barva, text in _hlavicky(_render(tir=tir, gmi=gmi)):
            assert f"cíl &#8805;&#160;70 % {ceka}" in text, (tir, gmi)
            for slovo in _SLOVNI:
                assert slovo not in text
            barvy.add(barva)
    assert barvy == {"#C8E6C9", "#FFE082"}


def test_hlavicka_tbr_6_hypo_vetev_s_citaci_2026_10_05():
    for barva, text in _hlavicky(_render(tir=85.0, tbr1=6.0)):
        assert text.startswith("&#9888;&#65039; Zvýšené hypoglykemické riziko")
        assert re.search(r"riziko" + _CIT, text)
        assert "Čas v rozmezí" not in text
        assert barva == "#FFCDD2"
    # pod 3,0 ≥ 1 % (podmínka beze změny)
    _, text = _hlavicky(_render(tir=85.0, tbr1=2.0, tbr2=1.0))[0]
    assert "Zvýšené hypoglykemické riziko" in text


def test_hlavicka_bez_mezinarodniho_tir_beze_zmeny_2026_10_05():
    for barva, text in _hlavicky(_render(tir=90.0, tir_std=None, target_high=13.0)):
        assert text == "&#9898; Kompenzaci podle TIR nelze hodnotit (chybí mezinárodní TIR)"
        assert barva == "#E0E0E0"


def test_hlavicka_vlastni_cil_hodnoti_mezinarodni_tir_2026_10_05():
    """Vlastní cíl 3,9–13,0: TIR pacienta 90 %, mezinárodní 60 % ⇒ „nesplnen"
    s číslem 60 (ne 90)."""
    for _, text in _hlavicky(_render(tir=90.0, tir_std=60.0, target_high=13.0)):
        assert "Čas v rozmezí 60,0 %" in text and "nesplněn" in text


# ─── b) klíčová zjištění ─────────────────────────────────────────────────────

def test_zjisteni_tir_92_jedno_splnuje_cil_2026_10_05():
    """Dnes: „Vyborna kompenzace: TIR 92.0% vyrazne nad cilem 70%."."""
    zj = [z for z in _zjisteni(_render(tir=92.0)) if "splňuje cíl" in z]
    assert zj, "zjištění o TIR chybí"
    for z in zj:
        assert z.startswith("&#9989; TIR 92,0 % splňuje cíl &#8805;&#160;70 %")
        assert re.search(r"70 %" + _CIT, z)
    html = _render(tir=92.0)
    assert "<strong>Výborná kompenzace:</strong>" not in html
    assert "výrazně nad cílem" not in html


def test_zjisteni_tir_75_bez_dobra_kompenzace_2026_10_05():
    html = _render(tir=75.0, gmi=6.8)
    assert "<strong>Dobrá kompenzace:</strong>" not in html
    assert "&#9989; TIR 75,0 % splňuje cíl &#8805;&#160;70 %<sup" in html
    # pod cílem žádné zjištění „splnuje"
    assert "% splňuje cíl &#8805;" not in _render(tir=60.0)


# ─── c) GRI ──────────────────────────────────────────────────────────────────

def _gri_karta(html: str) -> str:
    i = html.index('letter-spacing:.5px">GRI</div>')
    return html[i:html.index("</div></div>", i)]


def _gri_tabulka(html: str) -> str:
    i = html.index("GRI (Glycemia Risk Index)</td>")
    return html[i:html.index("</tr>", html.index("</tr>", i) + 5)]


def test_gri_15_zona_a_s_citaci_2026_10_05():
    """Dnes: karta „Vyborna", tabulka „0-20 = vyborna" a „Zona: Vyborna"."""
    html = _render(gri=15.0)
    karta, tab = _gri_karta(html), _gri_tabulka(html)
    assert re.search(r">zóna A" + _CIT, karta)
    assert "Výborná" not in karta
    assert "0-20 = výborná" not in html
    assert re.search(r"zóny A&#8211;E: A 0&#8211;20 &#8230; E 81&#8211;100" + _CIT, tab)
    # 🟡 D7-6 (6. 10. 2026, T-05): zóny GRI bez barvy — dřív `color:#2E7D32`
    # (zelená zóny A), teď neutrální #455A64; zóna A–E jako text beze změny.
    assert 'Výsledek: <span style="font-weight:600;color:#455A64">zóna A</span>' in tab
    assert 'color:#2E7D32">zóna A' not in tab
    assert "Výborná" not in tab
    # stejná citace (L4-06) u vzorce, rozsahu zón i karty
    cisla = set(re.findall(r'<sup class="cit"[^>]*>\[(\d+)\]', karta + tab))
    assert len(cisla) == 1


@pytest.mark.parametrize("gri,zona", [(20.0, "A"), (30.0, "B"), (50.0, "C"),
                                      (70.0, "D"), (90.0, "E")])
def test_gri_zony_a_az_e_podle_hranic_2026_10_05(gri, zona):
    html = _render(gri=gri)
    assert f">zóna {zona}<sup" in _gri_karta(html)
    for slovo in ("Výborná", "Dobrá", "Přijatelná", "Špatná", "Velmi špatná"):
        assert f">{slovo}<" not in _gri_karta(html)
        assert f">{slovo}</span>" not in _gri_tabulka(html)


def test_legenda_mapy_jidel_zustava_s5_53_2026_10_05():
    """⚠️ Klíč ``p3b.good_compensation`` sdílí legenda mapy jídel (S5-53) —
    mění se až v D7/D8. Hlavička ho už nepoužívá, legenda ano."""
    from locales import cs, en
    assert cs.REPORT_TEXTS["report.p3b.good_compensation"] == "Dobrá kompenzace"
    assert en.REPORT_TEXTS["report.p3b.good_compensation"] == "Good compensation"
    import inspect
    src = inspect.getsource(rh)
    assert src.count("Dobra kompenzace") >= 1
    assert '"&#9989; Dobrá kompenzace"' not in src


# ─── EN ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("tir,tbr1,gri,tir_std,th", [
    (90.0, 0.5, 15.0, "=", 10.0), (60.0, 0.5, 55.0, "=", 10.0),
    (85.0, 6.0, 90.0, "=", 10.0), (90.0, 0.5, 30.0, None, 13.0)])
def test_anglicky_report_bez_cestiny_d6_5_2026_10_05(tir, tbr1, gri, tir_std, th):
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render(tir=tir, tbr1=tbr1, gri=gri, tir_std=tir_std, target_high=th,
                   locale="en")
    assert _czech_hits(html) == []
    for cz in ("Čas v rozmezí", "splněn", "splňuje", "zóna ", "zóny", "Výsledek",
               "Škála 0-100", "Zóna:"):
        assert cz not in html, cz
    karta = _gri_karta(html)
    assert re.search(r">zone [A-E]<sup", karta)
    if tir_std == "=" and tbr1 < 4:
        _, text = _hlavicky(html)[0]
        assert ("target &#8805;&#160;70 % met" in text) is (tir >= 70)
        assert ("not met" in text) is (tir < 70)

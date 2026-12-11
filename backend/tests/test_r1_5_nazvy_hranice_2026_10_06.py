"""⭐ R-1.5 (6. 10. 2026) — názvy a hranice (DO-8, DO-9, DO-10, DO-13, DO-14, N-11).

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-R-1-TEXTY-REPORTU-2026-10-06.md``
oddíl „### R-1.5". Jen texty — barvy čar, pásem a rámečků beze změny.

* DO-8 — legenda „Denni profily CGM": „hranice VASEHO ciloveho rozmezi" →
  „hranice ciloveho rozmezi pacienta"; při vlastním cíli bez „zelena /
  cervena / oranzova" (graf beze změny).
* DO-9 — práh ≠ 10,0 ⇒ „nad cilem pacienta (> X)" místo „hyperglykemie"
  (post-cvičení TAR, TAR clustery, vzorec hyper_repeat s pevným prahem 9,0);
  při 10,0 beze změny.
* DO-10 — box „Pozor — ne kazde cviceni glykemii snizuje … anaerobni zatez
  ZVYSI" smazán: ``ZDROJE.md`` u L4-27 (Riddell 2017) tvrzení nedokládá
  (ověřen jen abstrakt, report smí citovat jen obecnou větu o citlivosti na
  inzulin) ⇒ rozhodnutí 8, ⛔ nedomýšlet.
* DO-13 — dlaždice „Doporuceni N" → „Navrhy kalkulacky"; nadpisy
  „Doporuceni pro diskusi s lekarem / endokrinologem" → „Body k diskusi
  s lekarem" (barvy rámečků beze změny).
* DO-14 — druhé „Wellness Score" (denní, TIR 40 / hypo 30 / BB 20 / stres 10)
  → „Denni skore zateze (Garmin)" + štítek interního ukazatele; první
  (GlucoBite Wellness Score, str. 1) beze změny.
* N-11 — fáze spánku „?" → „bdeni / ostatni"; Deep / REM / Light česky.

Dnes spadne: HEAD 3debd36b tiskne „VASEHO", „(cervena)" i při vlastním cíli,
„Hyperglykemicke vzorce" / „Post-cviceni hyperglykemie" při mezi 9,0 / 8,0,
box o anaerobní zátěži, „Doporuceni", druhé „Wellness Score" a „?" u fází.
Bez DB (``rh._build_html``), CZ i EN.
"""
from __future__ import annotations

import html as _html
import re

import pytest

from locales import cs, en
import routers.report_html as rh
from services.report_zdroje import INTERNI_STITEK
from tests import test_r1_sanity_renderu_2026_10_06 as san
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

VLASTNI = ["vlastni_3_6", "vlastni_4_4"]
VSECHNA = [n for n, _, _ in san.NASTAVENI]

_FAZE = {"has_enough_data": True, "nights_with_phases": 6, "avg_deep_pct": 20.0,
         "avg_rem_pct": 22.0, "avg_light_pct": 50.0, "avg_sleep_hours": 7.1}
_DEN = {"date": "2026-10-01", "day_name": "St", "date_label": "1.10.", "tir_percent": 70,
        "avg_glucose": 7.5, "reading_count": 288, "expected_readings": 288,
        "coverage_pct": 100, "has_hypo": False, "low_coverage": False,
        "cgm_points": [], "dose_points": []}

_CACHE: dict = {}


def _render(nastaveni: str, locale: str, *, faze: bool = True) -> str:
    """Sanity model R-1.T + fáze spánku a jeden denní profil."""
    key = (nastaveni, locale, faze)
    if key not in _CACHE:
        d = san._model(nastaveni, locale).model_copy(deep=True)
        d.advanced["daily_profiles"] = [dict(_DEN)]
        # denní skóre (DO-14) — sekce „Unikatni GlucoBite analyza" se kreslí
        d.advanced.setdefault("wellness_scores", [
            {"date": f"2026-09-{i:02d}", "score": 60 + i, "tir": 70.0} for i in range(1, 8)])
        d.advanced["sleep_phases"] = dict(_FAZE) if faze else {
            "has_enough_data": False, "nights_with_phases": 1, "source_labels": ["Garmin"]}
        _CACHE[key] = rh._build_html(d, [], expires_str="e", remaining_str="r",
                                     snapshots=[], locale=locale)
    return _CACHE[key]


def _t(markup: str) -> str:
    """Rozbalené entity, bez diakritiky, NBSP → mezera (tagy zůstávají)."""
    return san._fold(_html.unescape(markup)).replace("\xa0", " ")


def _legenda_dp(markup: str) -> str:
    """Úsek sekce „Denni profily CGM" (popis + legenda) před mřížkou karet."""
    konec = markup.index('id="dailyGrid"')
    zac = markup.rindex('<div class="sec">', 0, konec)
    kon2 = markup.index("</div>", markup.index("TIR%", konec))
    return markup[zac:kon2]


def _cislo(x: float, locale: str) -> str:
    s = f"{x:.1f}"
    return s.replace(".", ",") if locale == "cs" else s


# ── DO-8 · legenda denních profilů ──────────────────────────────────────────

@pytest.mark.parametrize("nastaveni", VLASTNI)
@pytest.mark.parametrize("locale", san.LOCALES)
def test_r1_5_do8_vlastni_cil_legenda_bez_barev_2026_10_06(nastaveni, locale):
    leg = _t(_legenda_dp(_render(nastaveni, locale)))
    _, lo, hi = next(n for n in san.NASTAVENI if n[0] == nastaveni)
    if locale == "cs":
        assert "hranice ciloveho rozmezi pacienta (dolni / horni):" in leg
        assert f"Cilove rozmezi pacienta {_cislo(lo, locale)}-{_cislo(hi, locale)} mmol/L" in leg
        for spatne in ("VASEHO", "(cervena)", "(oranzova)", "Zelena zona"):
            assert spatne not in leg, spatne
    else:
        assert "limits of the patient target range (lower / upper):" in leg
        assert f"Patient target range {lo:.1f}-{hi:.1f} mmol/L" in leg
        for spatne in ("YOUR", "(red)", "(orange)", "Green zone"):
            assert spatne not in leg, spatne
    assert f"<strong>{_cislo(lo, locale)}</strong> / <strong>{_cislo(hi, locale)}</strong>" in leg


@pytest.mark.parametrize("locale", san.LOCALES)
def test_r1_5_do8_standard_pacienta_barvy_zustavaji_2026_10_06(locale):
    leg = _t(_legenda_dp(_render("standard", locale)))
    if locale == "cs":
        assert ("hranice ciloveho rozmezi pacienta: dolni <strong>3,9</strong> (cervena) "
                "a horni <strong>10,0</strong> mmol/L (oranzova)") in leg
        assert "Zelena zona = cilove rozmezi 3,9-10,0 mmol/L" in leg
        assert "VASEHO" not in leg
    else:
        assert "limits of the patient target range: lower" in leg
        assert "(red) and upper" in leg and "YOUR" not in leg


@pytest.mark.parametrize("nastaveni", VSECHNA)
def test_r1_5_do8_barvy_car_grafu_beze_zmeny_2026_10_06(nastaveni):
    """Jen text legendy — barvy mřížky grafu (dolní / horní mez) zůstávají."""
    m = _render(nastaveni, "cs")
    assert "'rgba(239,83,80,0.3)':'rgba(251,140,0,0.2)'" in m


# ── DO-9 · „nad cílem pacienta" místo „hyperglykémie" při prahu ≠ 10,0 ─────

@pytest.mark.parametrize("nastaveni", VLASTNI)
@pytest.mark.parametrize("locale", san.LOCALES)
def test_r1_5_do9_prah_mimo_10_nad_cilem_pacienta_2026_10_06(nastaveni, locale):
    t = _t(_render(nastaveni, locale))
    _, _, hi = next(n for n in san.NASTAVENI if n[0] == nastaveni)
    h = _cislo(hi, locale)
    if locale == "cs":
        assert f"Vzorce nad cilem pacienta (> {h}; TAR clustering)" in t
        assert f"nad cilem pacienta (> {h})" in t
        for spatne in ("Hyperglykemicke vzorce", "Post-cviceni hyperglykemie",
                       "Zadna post-cviceni hyperglykemie", "Opakovana hyperglykemie"):
            assert spatne not in t, spatne
    else:
        assert f"Patterns above the patient target (> {h}; TAR clustering)" in t
        assert f"above the patient target (> {h})" in t
        for spatne in ("Hyperglycaemic patterns", "Post-exercise hyperglycaemia",
                       "No post-exercise hyperglycaemia", "Recurring hyperglycaemia"):
            assert spatne not in t, spatne


@pytest.mark.parametrize("locale", san.LOCALES)
def test_r1_5_do9_hyper_repeat_pevny_prah_9_2026_10_06(locale):
    """Vzorec hyper_repeat má v exportu pevný práh 9,0 (⛔ export beze změny):
    horní mez 9,0 ⇒ „nad cilem pacienta (> 9,0)", jinak „prumer nad 9,0"."""
    h9 = _cislo(9.0, locale)
    t36 = _t(_render("vlastni_3_6", locale))
    t44 = _t(_render("vlastni_4_4", locale))
    tst = _t(_render("standard", locale))
    if locale == "cs":
        assert f"Opakovane nad cilem pacienta (> {h9})" in t36
        assert f"Opakovane prumer nad {h9} mmol/L" in t44
        assert f"Opakovane prumer nad {h9} mmol/L" in tst
        assert "Opakovana hyperglykemie" not in tst
    else:
        assert f"Recurring above the patient target (> {h9})" in t36
        assert f"Recurring mean above {h9} mmol/L" in t44
        assert "Recurring hyperglycaemia" not in tst


@pytest.mark.parametrize("locale", san.LOCALES)
def test_r1_5_do9_prah_10_beze_zmeny_2026_10_06(locale):
    t = _t(_render("standard", locale))
    if locale == "cs":
        assert "Hyperglykemicke vzorce (TAR clustering)" in t
        assert "Post-cviceni hyperglykemie" in t
    else:
        assert "Hyperglycaemic patterns (TAR clustering)" in t
        assert "Post-exercise hyperglycaemia" in t
    assert "nad cilem pacienta" not in t and "above the patient target" not in t


def test_r1_5_do9_prazdny_stav_po_aktivite_2026_10_06():
    """Bez TAR po aktivitě: při 9,0 „Po aktivite zadne hodnoty nad cilem
    pacienta (> 9,0)", při 10,0 původní věta (O-1.3 kotva)."""
    from tests.test_o1_barvy_2026_10_06 import _o13_ex, _o13_render
    ex9 = _o13_ex(0, 4)
    ex9["exercise_tar"]["tir_high"] = 9.0
    for loc, ocek in (("cs", "&#10003; Po aktivitě žádné hodnoty nad cílem pacienta (&gt;&#160;9,0) detekovány (4 aktivních"),
                      ("en", "&#10003; After activity no values above the patient target (&gt;&#160;9.0) detected (4 ")):
        m = _o13_render(ex9, loc)
        assert ocek in m, loc
        assert "post-cvičení hyperglykemie" not in m and "post-exercise hyperglycaemia" not in m
    m10 = _o13_render(_o13_ex(0, 4), "cs")
    assert "&#10003; Žádná post-cvičení hyperglykemie detekována (4 aktivních dní hodnoceno)." in m10


# ── DO-10 · box o anaerobní zátěži pryč (zdroj tvrzení nedokládá) ───────────

@pytest.mark.parametrize("nastaveni", VSECHNA)
@pytest.mark.parametrize("locale", san.LOCALES)
def test_r1_5_do10_box_anaerobni_zatez_smazan_2026_10_06(nastaveni, locale):
    t = _t(_render(nastaveni, locale)).lower()
    for spatne in ("ne kazde cviceni glykemii snizuje", "bezna fyziologicka reakce",
                   "not every exercise lowers glucose", "normal physiological response",
                   "adrenalin"):
        assert spatne not in t, spatne
    # podsekce Post-cvičení TAR a její citace L4-27 zůstávají
    m = _render(nastaveni, locale)
    kotva = "&#127939; Post-cvičení TAR" if locale == "cs" else "&#127939; Post-exercise TAR"
    assert re.search(re.escape(kotva) + r"<sup[^>]*>\[?\d+", m)


# ── DO-13 · Návrhy kalkulačky / Body k diskusi s lékařem ────────────────────

@pytest.mark.parametrize("nastaveni", VSECHNA)
@pytest.mark.parametrize("locale", san.LOCALES)
def test_r1_5_do13_navrhy_a_body_k_diskusi_2026_10_06(nastaveni, locale):
    m = _render(nastaveni, locale)
    if locale == "cs":
        assert '<div class="ml">Návrhy kalkulačky</div>' in m
        assert ">Doporučení</div>" not in m
        assert "Doporučení pro diskusi" not in m
        assert m.count("Body k diskusi s lékařem</div>") == 2  # sekce + kompaktní přehled
    else:
        assert '<div class="ml">Calculator suggestions</div>' in m
        assert ">Recommendation</div>" not in m
        assert "Items to discuss with the" not in m
        assert m.count("Points to raise with the clinician</div>") == 2
    assert "doporuceno" not in _t(m).lower()  # strážní D6-9
    # barvy rámečků beze změny (🅰️ O-1)
    assert ('</div><div style="background:#FFEBEE;border:2px solid #C62828;border-radius:8px;'
            'padding:12px 16px;margin-bottom:16px">') in m


# ── DO-14 · druhé skóre = Denní skóre zátěže (Garmin) ───────────────────────

@pytest.mark.parametrize("locale", san.LOCALES)
def test_r1_5_do14_denni_skore_zateze_2026_10_06(locale):
    m = _render("standard", locale)
    nazev = "Denní skóre zátěže (Garmin)" if locale == "cs" else "Daily load score (Garmin)"
    # 🟡 R-1.6 (6. 10. 2026, N-6): štítek „UNIKATNI" za názvem smazán (reklamní
    # tvrzení) ⇒ dřív `{nazev} <span class="unique-badge">`, teď `{nazev} <span`
    # (hned INTERNI_STITEK) a „unique-badge" u nadpisu není.
    assert f'&#127919; {nazev} <span' in m
    i = m.index(f"&#127919; {nazev}")
    assert "unique-badge" not in m[i:i + 200]
    # štítek interního ukazatele (INTERNI_STITEK, v EN přeložený)
    stitek = (INTERNI_STITEK if locale == "cs" else
              'border-radius:10px;font-weight:600">internal')
    assert stitek in m[i:i + 600]
    assert "&#127919; Wellness Score <span" not in m
    t = _t(m)
    assert ("Pro lekare:</b> Denni skore zateze (Garmin) je experimentalni" in t if locale == "cs"
            else "The daily load score (Garmin) is an experimental" in t)
    # první skóre (str. 1) beze změny
    assert "GlucoBite Wellness Score" in m


def test_r1_5_do14_bez_dat_legenda_2026_10_06():
    """Stav „Nedostatek dat pro unikatni analyzy" jmenuje totéž skóre."""
    src = open(rh.__file__, encoding="utf-8").read()
    assert ("'&#127919; <b>Denní skóre zátěže (Garmin)</b> — kompozitní denní skóre 0-100 "
            "(TIR + hypo absence + Body Battery + stres), interní ukazatel<br>'") in src
    assert "'&#127919; <b>Wellness Score</b> — kompozitni" not in src
    from utils.i18n import localize_report_html
    en_txt = localize_report_html(
        "<head></head>&#127919; <b>Denní skóre zátěže (Garmin)</b> — kompozitní denní skóre 0-100 "
        "(TIR + hypo absence + Body Battery + stres), interní ukazatel<br>", "en")
    assert ("<b>Daily load score (Garmin)</b> — composite daily score 0-100 (TIR + hypo absence "
            "+ Body Battery + stress), internal indicator") in en_txt


# ── N-11 · fáze spánku česky, „?" → „bdění / ostatní" ──────────────────────

@pytest.mark.parametrize("locale", san.LOCALES)
def test_r1_5_n11_faze_spanku_2026_10_06(locale):
    m = _render("standard", locale)
    t = _t(m)
    if locale == "cs":
        assert ">hluboky 20.0%</div>" in t and ">lehky 50.0%</div>" in t
        assert ">bdeni / ostatni 8.0%</div>" in t
        assert ">hluboky</div>" in t and ">lehky</div>" in t
        assert ">Deep" not in t and ">Light" not in t
    else:
        assert ">Deep 20.0%</div>" in t and ">Light 50.0%</div>" in t
        assert ">awake / other 8.0%</div>" in t
        assert ">Deep</div>" in t and ">Light</div>" in t
    assert ">REM 22.0%</div>" in t
    assert ">? 8.0%" not in t


@pytest.mark.parametrize("locale", san.LOCALES)
def test_r1_5_n11_faze_bez_dat_2026_10_06(locale):
    t = _t(_render("standard", locale, faze=False))
    assert ("(hluboky / REM / lehky):" if locale == "cs"
            else "Sleep composition (deep / REM / light):") in t
    assert "(Deep / REM / Light)" not in t


# ── klíče a EN bez češtiny ──────────────────────────────────────────────────

KLICE_R15 = [k for k in cs.REPORT_TEXTS if k.startswith("report.r1.") and k in {
    "report.r1.dp_uvod_cil_pacienta", "report.r1.dp_cary_pacienta",
    "report.r1.dp_cary_pacienta_vlastni", "report.r1.dp_stejne_hodnoty",
    "report.r1.opakovane_nad_cilem", "report.r1.opakovane_prumer_nad",
    "report.r1.prumer_nad_cilem", "report.r1.vzorce_nad_cilem",
    "report.r1.zadne_vzorce_nad_cilem",
    "report.r1.detekovany_v_poslednich", "report.r1.po_aktivite_nad_cilem",
    "report.r1.po_aktivite_zadne", "report.r1.detekovany_zavorka",
    "report.r1.navrhy_kalkulacky", "report.r1.body_k_diskusi",
    "report.r1.denni_skore_zateze", "report.r1.denni_skore_zateze_pro_lekare",
    "report.r1.kompozitni_denni_interni", "report.r1.faze_hluboky_pruh",
    "report.r1.faze_lehky_pruh", "report.r1.faze_bdeni_ostatni_pruh",
    "report.r1.faze_hluboky", "report.r1.faze_lehky", "report.r1.slozeni_spanku_faze"}]


def test_r1_5_klice_cs_en_2026_10_06():
    assert len(KLICE_R15) == 24
    for k in KLICE_R15:
        assert k in en.REPORT_TEXTS, k
        assert "Doporuceno" not in cs.REPORT_TEXTS[k]


@pytest.mark.parametrize("nastaveni", VSECHNA)
def test_r1_5_en_bez_cestiny_2026_10_06(nastaveni):
    for faze in (True, False):
        m = _render(nastaveni, "en", faze=faze)
        assert _czech_hits(m) == [], _czech_hits(m)[:5]
        t = _t(m)
        for cz in ("pacienta", "Navrhy", "Body k diskusi", "zateze", "hluboky", "lehky",
                   "bdeni", "Opakovane", "Vzorce nad", "Po aktivite"):
            assert cz not in t, cz

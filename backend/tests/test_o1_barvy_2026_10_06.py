"""⭐ O-1 (6. 10. 2026, varianta 🅰️ majitele) — dorovnání barev reportu před 1.37.6.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-O-1-BARVY-2026-10-06.md`` (oddíl
„## 🔧 Body podrobně"), nálezy ``KONTROLA-D7-D8.md``. Každý bod má vlastní
oddíl ``# --- O-1.x ---``. Testy „dnes spadne → po opravě projde", bez DB.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc


# --- O-1.1 ---
# Řádek TIR pod cílem v tabulce „CGM Statistiky" žlutě (K-D78-1, rozhodnutí 1A).
# Dřív `class="hl"` (.hl td #FFF3E0 / #E65100) + `dr w` (#FF9800) = oranžová,
# zatímco hlavička / KPI / karta ukazují pod 70 % žlutou #F9A825.
# Nové třídy: `tgtmiss` (hlavní řádek) a `dr tgtmiss` (popisný řádek).
# `.hl` a `.dr.w` zůstávají pro TBR / TAR / Senzor.

def _o11_render(tir: float, *, vlastni: bool = False, tir_std: float | None = None,
                tbr1: float = 1.0, locale: str = "cs") -> str:
    now = datetime.now(UTC)
    lo, hi = (3.9, 13.0) if vlastni else (3.9, 10.0)
    adv: dict = {"user_profile": {"target_low": lo, "target_high": hi, "weight_kg": 70}}
    if tir_std is not None:
        adv["tir_std_pct"] = tir_std
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=tir, tbr1_percent=tbr1, tar1_percent=max(0.0, 100.0 - tir - tbr1),
            below_target_percent=tbr1, total_readings=4000, avg_glucose=8.0,
            sd_glucose=2.4, cv_percent=30.0, sensor_active_percent=95.0,
            gmi_percent=7.0, gmi_mmolmol=53.0),
        insulin=er.ReportInsulinData(isf_estimates=[], avg_tdd=50.0,
                                     avg_rapid_daily=35.0, avg_slow_daily=15.0),
        quality=er.ReportDataQuality(period_days=14),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _o11_tir_radky(html: str) -> list[str]:
    """Hlavní řádek(y) TIR v tabulce „CGM Statistiky" + následující popisný řádek."""
    return re.findall(r'(<tr[^>]*><td>TIR [^<]*</td><td>[^<]*</td><td>[^<]*</td></tr>\n'
                      r'<tr class="[^"]*"><td colspan="3">)', html)


def test_o11_tir_65_standard_radek_zlute_ne_hl_2026_10_06():
    """TIR 65 % (standardní cíl) ⇒ řádek TIR `tgtmiss`, popis `dr tgtmiss`; dřív `hl` / `dr w`."""
    html = _o11_render(65.0)
    assert ('<tr class="tgtmiss"><td>TIR (3,9–10,0)</td><td>65,0%</td><td>>= 70%</td></tr>\n'
            '<tr class="dr tgtmiss"><td colspan="3">Čas v cílovém rozmezí.') in html
    assert '<tr class="hl"><td>TIR (' not in html
    for r in _o11_tir_radky(html):
        assert 'class="hl"' not in r and 'class="dr w"' not in r, r


def test_o11_css_tgtmiss_zluta_hl_beze_zmeny_2026_10_06():
    """CSS: nové třídy žlutě podle palety; `.hl` a `.dr.w` samotné beze změny."""
    html = _o11_render(65.0)
    assert ".tgtmiss td{background:#FFF8E1;color:#37474F}" in html
    assert ".tgtmiss td:first-child{border-left:3px solid #F9A825}" in html
    assert ".dr.tgtmiss td{background:#FFFDE7;border-left:3px solid #F9A825;color:#555}" in html
    assert rh.TIR_NESPLNUJE_BARVA_D72 == "#F9A825"
    # ponechané (TBR / TAR / Senzor)
    assert ".hl td{background:#FFF3E0;color:#E65100}" in html
    assert ".dr.w td{background:#FFF8E1;border-left:3px solid #FF9800;color:#7B4700}" in html
    # nová pravidla neobsahují oranžovou
    css = re.findall(r'\.(?:dr\.)?tgtmiss td[^{]*\{[^}]*\}', html)
    assert len(css) == 3, css
    for pravidlo in css:
        for b in ("#FF9800", "#E65100", "#FFF3E0", "#7B4700", "#C62828"):
            assert b not in pravidlo, (b, pravidlo)


def test_o11_vlastni_cil_mezinarodni_65_zlute_2026_10_06():
    """Vlastní cíl 3,9–13,0 + mezinárodní TIR 65 % ⇒ řádek „TIR mezinarodni" `tgtmiss`."""
    html = _o11_render(90.0, vlastni=True, tir_std=65.0)
    assert ('<tr class="tgtmiss"><td>TIR mezinárodní (3,9–10,0)</td><td>65,0%</td>'
            '<td>>= 70%</td></tr>\n<tr class="dr tgtmiss"><td colspan="3">') in html
    assert '<tr class="hl"><td>TIR mezinárodní' not in html
    # vlastní rozmezí bez zvýraznění (CL-NEW-03 beze změny)
    assert '<tr><td>TIR vlastní cíl (3,9–13,0)</td><td>90,0%</td>' in html


def test_o11_tir_75_bez_zvyrazneni_2026_10_06():
    """TIR 75 % ⇒ řádek TIR bez třídy, popis jen `dr`."""
    html = _o11_render(75.0)
    assert ('<tr ><td>TIR (3,9–10,0)</td><td>75,0%</td><td>>= 70%</td></tr>\n'
            '<tr class="dr"><td colspan="3">Čas v cílovém rozmezí.') in html
    assert 'class="tgtmiss"' not in html and 'class="dr tgtmiss"' not in html


def test_o11_vlastni_cil_mezinarodni_80_bez_zvyrazneni_2026_10_06():
    html = _o11_render(60.0, vlastni=True, tir_std=80.0)
    assert '<tr ><td>TIR mezinárodní (3,9–10,0)</td><td>80,0%</td>' in html
    assert 'class="tgtmiss"' not in html


def test_o11_tbr_nad_cilem_dal_hl_2026_10_06():
    """TBR nad cílem ⇒ řádek „Pod 3,9 celkem" dál `class="hl"` + `dr w` (hypo zůstává)."""
    html = _o11_render(65.0, tbr1=8.0)
    assert '<tr class="hl"><td>Pod 3,9 celkem (vč. &lt;3,0)</td><td>8,0%</td>' in html
    i = html.index("<td>Pod 3,9 celkem (vč. &lt;3,0)</td>")
    assert '<tr class="dr w"><td colspan="3">' in html[i:i + 400]
    # a TIR současně žlutě
    assert '<tr class="tgtmiss"><td>TIR (3,9–10,0)</td>' in html


@pytest.mark.parametrize("vlastni,tir,tir_std", [(False, 65.0, None), (True, 90.0, 65.0)])
def test_o11_anglicky_report_zlute_bez_cestiny_2026_10_06(vlastni, tir, tir_std):
    """EN: stejné třídy, žádné `hl` u TIR, bez češtiny."""
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _o11_render(tir, vlastni=vlastni, tir_std=tir_std, locale="en")
    assert _czech_hits(html) == [], _czech_hits(html)
    radky = _o11_tir_radky(html)
    zlute = [r for r in radky if r.startswith('<tr class="tgtmiss"><td>TIR ')]
    assert len(zlute) == 1, radky
    assert '<tr class="dr tgtmiss"><td colspan="3">' in zlute[0]
    assert not re.search(r'<tr class="hl"><td>TIR ', html)
    assert ".dr.tgtmiss td{background:#FFFDE7;border-left:3px solid #F9A825;color:#555}" in html


# --- O-1.2 ---
# CV nad 36 % všude JEDNA žlutá (K-D78-3, analogie rozhodnutí 1A). Práh 36 %
# má zdroj (L4-08), stupeň barvy ne. Dřív: snapshoty a tabulka 12 měsíců
# #C62828, karta `.mc red`, exec KPI #E65100, řádek tabulky „CGM Statistiky"
# `class="hl"` + `dr w` (oranžová). Teď konstanta `CV_NESPLNUJE_BARVA_O1`
# (= #F9A825), karta `mc yellow`, řádek `tgtmiss` / `dr tgtmiss` z O-1.1.
# ≤ 36 % zůstává zeleně (#2E7D32).

O12_ZLUTA = "#F9A825"
O12_ZELENA = "#2E7D32"
O12_STARE = ("#C62828", "#E65100")


def _o12_render(cv: float, locale: str = "cs") -> str:
    from types import SimpleNamespace
    from datetime import date
    from tests.test_d7_2_cas_v_rozmezi_trendy_2026_10_06 import _adv, _daily_tir, _mesic
    now = datetime.now(UTC)
    adv = _adv(75.0)
    adv["trend"]["monthly"] = [_mesic("2026-07", 75.0, 0, cv=cv),
                               _mesic("2026-08", 75.0, 0, cv=cv),
                               _mesic("2026-09", 75.0, 0, cv=cv)]

    def s(d):
        return SimpleNamespace(generated_at=d, period_days=14, metrics={
            "tir_pct": 75.0, "tir_std_pct": 75.0, "cv_pct": cv, "gri": 30.0,
            "gmi_pct": 7.0, "mean_glucose": 8.0, "tdd": 50.0, "sensor_active_pct": 95.0,
            "target_low": 3.9, "target_high": 10.0, "metodika": 2})
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=75.0, tbr1_percent=1.0, tar1_percent=24.0,
            below_target_percent=1.0, total_readings=4000, avg_glucose=8.0,
            sd_glucose=3.2, cv_percent=cv, sensor_active_percent=95.0,
            gmi_percent=7.0, gmi_mmolmol=53.0, daily_tir=_daily_tir()),
        insulin=er.ReportInsulinData(isf_estimates=[], avg_tdd=50.0,
                                     avg_rapid_daily=35.0, avg_slow_daily=15.0),
        quality=er.ReportDataQuality(period_days=14),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[s(date(2026, 10, 3)), s(date(2026, 10, 5))],
                          locale=locale)


def _o12_kpi_barvy(html: str) -> list[str]:
    """Barvy exec KPI „CV" (rámeček, číslo) — oba bloky."""
    out = []
    for m in re.finditer(r'solid (#[0-9A-Fa-f]{6})"><div style="[^"]*">CV</div>'
                         r'<div style="[^"]*color:(#[0-9A-Fa-f]{6})', html):
        out += [m.group(1), m.group(2)]
    return out


def _o12_cv_bunky(html: str, hodnota: str, locale: str) -> list[str]:
    """Barvy buněk CV v tabulce snapshotů a v tabulce 12 měsíců.

    ⭐ R2-12 (29. 10. 2026): oddělovač PODLE JAZYKA (cs čárka, en tečka) —
    dřív ``[.,]`` u obou, takže únik čárky do EN (nebo tečky do cs) prošel."""
    sep = "," if locale == "cs" else r"\."
    return re.findall(r'<td style="color:(#[0-9A-Fa-f]{3,6})">'
                      + re.escape(hodnota).replace(r"\.", sep), html)


def test_o12_konstanta_zluta_2026_10_06():
    assert rh.CV_NESPLNUJE_BARVA_O1 == rh.TIR_NESPLNUJE_BARVA_D72 == O12_ZLUTA


@pytest.mark.parametrize("locale", ["cs", "en"])
def test_o12_cv_40_vsude_zlute_2026_10_06(locale):
    """CV 40 % ⇒ karta `mc yellow`, KPI, snapshoty, 12 měsíců i řádek tabulky žlutě."""
    html = _o12_render(40.0, locale=locale)
    # karta
    assert re.search(r'<div class="mc yellow"><div class="ml">[^<]*\(CV\)</div>', html)
    assert not re.search(r'<div class="mc red"><div class="ml">[^<]*\(CV\)</div>', html)
    # exec KPI (rámeček + číslo) — dřív #E65100
    kpi = _o12_kpi_barvy(html)
    assert kpi and set(kpi) == {O12_ZLUTA}, kpi
    # snapshoty (40.0) a 12 měsíců (40.0%) — dřív #C62828
    bunky = _o12_cv_bunky(html, "40.0", locale)
    assert len(bunky) >= 4, bunky              # 2 snapshoty + 3 měsíce
    assert set(bunky) == {O12_ZLUTA}, bunky
    # řádek tabulky „CGM Statistiky" — dřív `class="hl"` + `dr w`
    assert re.search(r'<tr class="tgtmiss"><td>CV \([^<]*\)</td><td>40\.0%</td><td><= 36%</td></tr>\n'
                     r'<tr class="dr tgtmiss"><td colspan="3">CV = SD'
                     .replace(r"40\.0%", r"40\.0%" if locale != "cs" else "40,0%"), html), \
        html[html.index("<td>CV ("):][:400] if "<td>CV (" in html else "bez řádku CV"
    assert not re.search(r'<tr class="hl"><td>CV \(', html)
    # nikde u CV stará barva
    for b in O12_STARE:
        assert b not in "".join(kpi + bunky), b


@pytest.mark.parametrize("locale", ["cs", "en"])
def test_o12_cv_30_zelene_beze_zmeny_2026_10_06(locale):
    html = _o12_render(30.0, locale=locale)
    assert re.search(r'<div class="mc green"><div class="ml">[^<]*\(CV\)</div>', html)
    kpi = _o12_kpi_barvy(html)
    assert kpi and set(kpi) == {O12_ZELENA}, kpi
    bunky = _o12_cv_bunky(html, "30.0", locale)
    assert len(bunky) >= 4 and set(bunky) == {O12_ZELENA}, bunky
    assert re.search(r'<tr ><td>CV \([^<]*\)</td><td>30\.0%</td><td><= 36%</td></tr>\n'
                     r'<tr class="dr"><td colspan="3">CV = SD'
                     .replace(r"30\.0%", r"30\.0%" if locale != "cs" else "30,0%"), html)  # BE-4: čárka v cs
    assert 'class="tgtmiss"' not in html


def test_o12_anglicky_bez_cestiny_2026_10_06():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _o12_render(40.0, locale="en")
    assert _czech_hits(html) == [], _czech_hits(html)


# --- O-1.3 ---
# 16 míst „❔ bez důvodu" → neutrálně (KONTROLA-D7-D8 oddíl 6 🅱️, číslování
# podle PROMPT-O-1-BARVY oddíl O-1.3). Barva tu hodnotila bez zdroje prahu.
# Neutrální paleta: text #455A64 / #37474F, pozadí #ECEFF1, rámeček #607D8B.
# Text beze změny (jen barvy). Každý test: render s daty, která místo
# vykreslí ⇒ stará barva v úseku není, neutrální je; CZ i EN.

O13_LOCALES = ["cs", "en"]


def _o13_render(extra: dict | None = None, locale: str = "cs") -> str:
    now = datetime.now(UTC)
    adv: dict = {"user_profile": {"target_low": 3.9, "target_high": 10.0},
                 "tir_std_pct": 80.0}
    adv.update(extra or {})
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
            below_target_percent=1.0, total_readings=4000, avg_glucose=7.5,
            sd_glucose=2.0, cv_percent=30.0, sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(period_days=14),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _o13_bez_cestiny(html: str) -> None:
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    assert _czech_hits(html) == [], _czech_hits(html)


# 1 · rámeček „dvě měřítka TIR" (build_tir_scale_note): zelený → neutrální
O13_1_NOVE = ('background:#ECEFF1;border-radius:6px;border-left:3px solid #607D8B;'
              'font-size:10px;color:#555">&#8505; <b>')
O13_1_STARE = 'background:#e8f5e9;border-radius:6px;border-left:3px solid #2E7D32'


def test_o13_1_dve_meritka_tir_funkce_neutralni_2026_10_06():
    note = rh.build_tir_scale_note(tir_patient=90.0, tir_low=3.9, tir_high=13.0,
                                   tir_std=75.0, cgm_readings=4000)
    assert O13_1_NOVE in note and O13_1_STARE not in note
    assert "TIR se v tomto reportu uvádí ve dvou měřítkách." in note  # text beze změny


@pytest.mark.parametrize("locale", O13_LOCALES)
def test_o13_1_dve_meritka_tir_render_neutralni_2026_10_06(locale):
    html = _o13_render(locale=locale)
    assert O13_1_NOVE in html and O13_1_STARE not in html
    if locale == "en":
        _o13_bez_cestiny(html)


# 2 · box pozdního jídla: oranžový → neutrální; štítek „pravidlo GlucoBite" zůstává
def _o13_ew() -> dict:
    return {"eating_window": {"days_with_data": 7, "avg_first_meal_hour": 8.0,
                              "avg_last_meal_hour": 20.5, "avg_window_hours": 12.5,
                              "late_eating_days": 4, "late_meal_night_hyper_pct": 75.0,
                              "late_meal_night_hyper_pct_d86": 60.0}}


@pytest.mark.parametrize("locale", O13_LOCALES)
def test_o13_2_pozdni_jidlo_box_neutralni_2026_10_06(locale):
    html = _o13_render(_o13_ew(), locale)
    novy = ('<div style="padding:10px 14px;background:#ECEFF1;border-left:4px solid #607D8B;'
            'border-radius:0 6px 6px 0;font-size:12px;margin-bottom:8px;color:#455A64">'
            '&#9888; <b>4&times;')
    assert novy in html
    assert "background:#FFF3E0;border-left:4px solid #E65100" not in html
    box = html[html.index(novy):]
    box = box[:box.index("</div>")]
    for b in ("#FFF3E0", "#E65100", "#BF360C"):
        assert b not in box, b
    if locale == "cs":
        assert "pozdní jídlo</b> (po 19:00). V <b>60%</b>" in box
        assert "pravidlo GlucoBite)" in box
    else:
        _o13_bez_cestiny(html)


# 3 + 4 · karta klidového dechu a box „vyšší než baseline"
def _o13_dech(elev) -> dict:
    return {"breathing": {"available": True, "respiration": {
        "resting_avg": 16.4, "elevated_vs_baseline": elev, "baseline": 14.0,
        "recent_3d": 16.5, "days": 12, "baseline_days": 2}}}


def _o13_dech_karta(html: str, locale: str = "cs") -> tuple[str, str]:
    # ⭐ R2-12 (29. 10. 2026): „16,4" v cs, „16.4" v en — ⛔ ``[.,]`` u obou.
    sep = "," if locale == "cs" else r"\."
    m = re.search(r'<div class="mc" style="border-left:3px solid (#[0-9A-Fa-f]{6})">'
                  r'<div class="ml">[^<]*</div><div class="mv" style="color:(#[0-9A-Fa-f]{6})">16'
                  + sep + r'4<',
                  html)
    assert m, "karta klidového dechu chybí"
    return m.group(1), m.group(2)


@pytest.mark.parametrize("locale", O13_LOCALES)
@pytest.mark.parametrize("elev", [True, False])
def test_o13_3_klidovy_dech_karta_neutralni_2026_10_06(locale, elev):
    """Vyšší (dřív #E65100) i v pořádku (dřív #2E7D32) ⇒ #455A64."""
    html = _o13_render(_o13_dech(elev), locale)
    assert _o13_dech_karta(html, locale) == ("#455A64", "#455A64")


def test_o13_3_klidovy_dech_nelze_rozhodnout_seda_zustava_2026_10_06():
    html = _o13_render(_o13_dech(None))
    assert _o13_dech_karta(html) == ("#9E9E9E", "#9E9E9E")


@pytest.mark.parametrize("locale", O13_LOCALES)
def test_o13_4_dech_vyssi_nez_baseline_box_neutralni_2026_10_06(locale):
    html = _o13_render(_o13_dech(True), locale)
    assert ('<div style="padding:6px 10px;background:#ECEFF1;border-left:3px solid #607D8B;'
            'border-radius:0 4px 4px 0;font-size:11px;color:#455A64;margin-top:8px">&#9888; ') in html
    assert "background:#FFF3E0;border-left:3px solid #FF9800;border-radius:0 4px 4px 0" not in html
    if locale == "cs":
        assert "<b>Je to popis dat, ne diagnóza.</b></div>" in html
    else:
        _o13_bez_cestiny(html)


# 5 · karta „Prumerny override" `mc orange` → `mc neutral`
@pytest.mark.parametrize("locale", O13_LOCALES)
def test_o13_5_prumerny_override_mc_neutral_2026_10_06(locale):
    html = _o13_render({"bolus_assistant": {
        "total_suggestions": 5, "confirmed": 4, "meals_evaluated": 10,
        "meals_successful": 4, "meal_success_rate_pct": 40.0, "avg_override": 1.5}}, locale)
    m = re.search(r'<div class="mc (\w+)"><div class="ml">[^<]*</div>'
                  r'<div class="mv">\+1' + ("," if locale == "cs" else r"\.")
                  + r'5 U</div>', html)  # ⭐ R2-12: oddělovač podle jazyka
    assert m, "karta override chybí"
    assert m.group(1) == "neutral", m.group(1)
    assert ".mc.neutral{border-left-color:#607D8B}" in html


# 6 · JS denních karet „✓ bez hypo" (#4CAF50 → neutrální); hypo / neúplná data beze změny
@pytest.mark.parametrize("locale", O13_LOCALES)
def test_o13_6_denni_karty_bez_hypo_neutralni_2026_10_06(locale):
    html = _o13_render(locale=locale)
    i = html.index("d.has_hypo?'<span style=\"color:#C62828\">&#9888;&#65039; ")
    js = html[i:i + 700]
    assert '<span style="color:#4CAF50">&#10003; ' not in js
    assert re.search(r"'<span style=\"color:#455A64\">&#10003; [^<]+</span>'\)", js), js
    # ponechané: šedé „neúplná data" (červené „⚠ hypo" je kotva výše)
    assert '<span style="color:#9E9E9E">' in js


# 7 · „Zadne hypo prihody." (#4CAF50 → #455A64)
@pytest.mark.parametrize("locale", O13_LOCALES)
def test_o13_7_zadne_hypo_prihody_neutralni_2026_10_06(locale):
    # sekce hyp se kreslí i bez hyp, když je detekovaný ranní vzestup
    html = _o13_render({"hypo_events": [], "hypo_count": 0,
                        "dawn": {"detected": True, "median": 2.1, "dni": 5}}, locale)
    assert '<p style="color:#4CAF50">' not in html
    assert re.search(r'<p style="color:#455A64">[^<]+</p>', html)
    if locale == "cs":
        assert '<p style="color:#455A64">Žádné hypo příhody.</p>' in html


# 8 · souhrn „✓ Zadne hypoglykemicke prihody v tomto obdobi." (#4CAF50 → #455A64)
@pytest.mark.parametrize("locale", O13_LOCALES)
def test_o13_8_souhrn_zadne_hypoglykemie_neutralni_2026_10_06(locale):
    html = _o13_render({"hypo_events": []}, locale)
    assert "color:#4CAF50;font-size:12px;margin-bottom:8px" not in html
    novy = '<div style="color:#455A64;font-size:12px;margin-bottom:8px">&#10003; '
    assert novy in html
    if locale == "cs":
        assert novy + "Žádné hypoglykemické příhody v tomto období.</div>" in html


# 9 + 10 + 11 · post-cvičení TAR
def _o13_ex(tar_count: int, eval_days: int) -> dict:
    # heatmapa s ≥ 50 buňkami ⇒ sekce „Automaticky detekovane vzorce" se kreslí
    from tests.test_d7_3_hypo_lecba_2026_10_06 import _heatmapa
    return {"heatmap_data": _heatmapa(0), "exercise_tar": {"available": True, "exercise_tar_count": tar_count,
                             "exercise_day_count": 4, "exercise_evaluable_days": eval_days,
                             "exercise_tar_pct": 0.0, "step_days_pct": 90.0,
                             "tir_high": 10.0, "tar_details": []}}


@pytest.mark.parametrize("locale", O13_LOCALES)
@pytest.mark.parametrize("eval_days", [4, 3])
def test_o13_9_zadna_post_cviceni_hyper_neutralni_2026_10_06(locale, eval_days):
    html = _o13_render(_o13_ex(0, eval_days), locale)
    assert "color:#4CAF50;font-size:12px;padding:6px 0" not in html
    novy = '<div style="color:#455A64;font-size:12px;padding:6px 0">&#10003; '
    assert novy in html
    if locale == "cs":
        assert novy + "Žádná post-cvičení hyperglykemie detekována (" in html


@pytest.mark.parametrize("locale", O13_LOCALES)
def test_o13_10_nadpis_post_cviceni_tar_neutralni_2026_10_06(locale):
    html = _o13_render(_o13_ex(0, 4), locale)
    assert ('font-weight:700;font-size:13px;color:#37474F;border-bottom:2px solid #CFD8DC;'
            'padding-bottom:4px">&#127939; ') in html
    assert "color:#E65100;border-bottom:2px solid #FFE0B2" not in html
    if locale == "cs":
        assert 'padding-bottom:4px">&#127939; Post-cvičení TAR' in html


@pytest.mark.parametrize("locale", O13_LOCALES)
def test_o13_11_box_anaerobni_zatez_neutralni_2026_10_06(locale):
    html = _o13_render(_o13_ex(0, 4), locale)
    # 🟡 R-1.5 (6. 10. 2026, DO-10): box o anaerobní zátěži smazán (zdroj L4-27
    # tvrzení nedokládá) ⇒ dřív „neutrální box je", teď „box není vůbec";
    # pojistka „žádná oranžová" beze změny.
    assert ('<div style="margin-top:6px;padding:8px 12px;background:#ECEFF1;border-left:3px solid #607D8B;'
            'border-radius:0 6px 6px 0;font-size:11px;color:#455A64;line-height:1.6">&#8505; <b>') not in html
    assert "ne každé cvičení glykemii snižuje" not in html
    assert "background:#FFF3E0;border-left:3px solid #FB8C00" not in html
    assert "#7B4700;line-height:1.6" not in html
    if locale == "en":
        _o13_bez_cestiny(html)


# 12 · karta TAR bloku: TAR2 červeně vždy (i 0,0 %) → #37474F; barva karty dál semafor
@pytest.mark.parametrize("locale", O13_LOCALES)
@pytest.mark.parametrize("tar2", [0.0, 6.0])
def test_o13_12_tar_blok_tar2_neutralni_2026_10_06(locale, tar2):
    from tests.test_b20_7_semafory_2026_10_03 import _hyper
    html = _o13_render({"tar_risk_blocks": [_hyper("Večer", 30.0, tar2)]}, locale)
    _t2 = f"{tar2:.1f}" if locale != "cs" else f"{tar2:.1f}".replace(".", ",")  # BE-4: čárka v cs
    assert f'font-size:13px;font-weight:700;color:#37474F;margin-top:2px">{_t2}%</div>' in html
    assert 'font-size:13px;font-weight:700;color:#C62828;margin-top:2px">' not in html


# 13 + 14 · TAR epizody: peak v tabulce a počty v souhrnu
def _o13_tar_ep() -> dict:
    return {"tar_episodes": [{"start_date_local": "11. 9.", "start_local": "14:00",
                              "duration_min": 60, "peak": 12.0, "level": "TAR1",
                              "root_cause": "Bez zapsane davky"}]}


@pytest.mark.parametrize("locale", O13_LOCALES)
def test_o13_13_tar_epizody_peak_neutralni_2026_10_06(locale):
    html = _o13_render(_o13_tar_ep(), locale)
    _v = "12,0" if locale == "cs" else "12.0"  # BE-4: čárka v cs
    assert f'<td style="color:#37474F;font-weight:600">{_v}</td>' in html
    assert f'<td style="color:#E65100;font-weight:600">{_v}</td>' not in html


@pytest.mark.parametrize("locale", O13_LOCALES)
def test_o13_14_tar_souhrn_pocty_neutralni_2026_10_06(locale):
    html = _o13_render(_o13_tar_ep(), locale)
    celkem = ('border-top:3px solid #607D8B"><div style="font-size:24px;font-weight:800;'
              'color:#37474F">1</div>')
    tar2 = ('border-top:3px solid #607D8B"><div style="font-size:24px;font-weight:800;'
            'color:#37474F">0</div>')
    assert celkem in html and tar2 in html
    assert ('border-top:3px solid #E65100"><div style="font-size:24px;font-weight:800;'
            'color:#E65100">') not in html
    assert ('border-top:3px solid #C62828"><div style="font-size:24px;font-weight:800;'
            'color:#C62828">') not in html
    # „nocnich" (modrá) beze změny — mimo O-1.3
    assert ('border-top:3px solid #1565C0"><div style="font-size:24px;font-weight:800;'
            'color:#1565C0">0</div>') in html


# 15 · karty „Den" a „Vikend": rám neutrálně, barvy uvnitř beze změny
O13_15_RAM = ('<div style="background:#FAFAFA;border-radius:10px;padding:16px;'
              'border-left:4px solid #607D8B">\n'
              '<div style="font-size:13px;font-weight:700;color:#37474F;margin-bottom:8px">')


@pytest.mark.parametrize("locale", O13_LOCALES)
def test_o13_15_karty_den_vikend_ram_neutralni_2026_10_06(locale):
    from tests.test_d7_2_cas_v_rozmezi_trendy_2026_10_06 import _adv
    html = _o13_render({"weekday_weekend": _adv(75.0)["weekday_weekend"]}, locale)
    assert O13_15_RAM + "&#9728;&#65039; " in html          # Den
    assert O13_15_RAM + "&#127958; " in html                # Vikend
    for b in ("background:#fffff0", "background:#fffff5",
              "font-size:13px;font-weight:700;color:#F57F17;margin-bottom:8px"):
        assert b not in html, b
    # uvnitř karty Víkend: číslo TIR 45 % dál žlutě podle 70 % (D7-2, beze změny)
    i = html.index(O13_15_RAM + "&#127958; ")
    _tir45 = "45,0%" if locale == "cs" else "45.0%"  # BE-4: čárka v cs
    assert 'font-size:24px;font-weight:800;color:#F9A825">' + _tir45 in html[i:i + 600]
    # uvnitř karty Den: pruhy pod / v / nad beze změny
    j = html.index(O13_15_RAM + "&#9728;&#65039; ")
    assert "background:#388E3C" in html[j:j + 900]


# 16 · vysvětlivka „Korekce pred hypem": oranžová → #f5f5f5 / #607D8B
@pytest.mark.parametrize("locale", O13_LOCALES)
def test_o13_16_vysvetlivka_korekce_pred_hypem_neutralni_2026_10_06(locale):
    from tests.test_d7_3_hypo_lecba_2026_10_06 import _hypo
    html = _o13_render({"hypo_count": 1,
                        "hypo_events": [_hypo(2.5, 60, "Overcorrection")]}, locale)
    novy = ('padding:5px 8px;background:#f5f5f5;border-radius:4px;border-left:3px solid #607D8B">'
            '&#8505; <b>')
    assert novy in html
    assert "background:#fff3e0;border-radius:4px;border-left:3px solid #BF360C" not in html
    if locale == "cs":
        assert novy + "Korekce před hypem</b>" in html
    else:
        _o13_bez_cestiny(html)


# --- O-1.4 ---
# „Bazalni inzulin nezaznamenan" = kvalita dat (chybí záznam), ne klinický
# nález ⇒ třída `note dq` (#BF360C, barva banneru kvality dat) místo
# `note bad` (#C62828). Překlep „nezaznamnan" opraven přes nový klíč
# report.o1.bazal_nezaznamenan (starý report.p3b.* zůstává). „Nizka glykem.
# … nad cilem" (hypo) zůstává `note bad`.

O14_NOVY = '<div class="note dq">Bazální inzulin nezaznamenán</div>'


def _o14_render(avg_slow: float = 0.0, *, tbr1: float = 1.0, locale: str = "cs") -> str:
    now = datetime.now(UTC)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=80.0, tbr1_percent=tbr1, tar1_percent=max(0.0, 20.0 - tbr1),
            below_target_percent=tbr1, total_readings=4000, avg_glucose=7.5,
            sd_glucose=2.0, cv_percent=30.0, sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(isf_estimates=[], avg_tdd=35.0 + avg_slow,
                                     avg_rapid_daily=35.0, avg_slow_daily=avg_slow),
        quality=er.ReportDataQuality(period_days=14),
        advanced={"user_profile": {"target_low": 3.9, "target_high": 10.0},
                  "tir_std_pct": 80.0},
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def test_o14_bazal_nezaznamenan_dq_a_bez_preklepu_2026_10_06():
    """avg_slow_daily == 0 ⇒ `note dq` + opravený text; dřív `note bad` + „nezaznamnan"."""
    html = _o14_render(0.0)
    assert O14_NOVY in html
    assert "nezaznamnan" not in html
    assert '<div class="note bad">Bazální' not in html


def test_o14_css_note_dq_barva_kvality_dat_bad_beze_zmeny_2026_10_06():
    html = _o14_render(0.0)
    assert ".note.dq{color:#BF360C}" in html
    assert ".note.bad{color:#C62828}" in html


def test_o14_bazal_zaznamenan_zadna_poznamka_2026_10_06():
    html = _o14_render(15.0)
    assert 'class="note dq"' not in html
    assert "Bazální inzulin nezaznam" not in html


def test_o14_nizka_glykemie_dal_note_bad_2026_10_06():
    """Hypo nad cílem zůstává červeně (`note bad`), bazál vedle něj `note dq`."""
    html = _o14_render(0.0, tbr1=6.0)
    assert '<div class="note bad">Nízká glykem. 6,0% — nad cílem' in html  # 1432: čárka
    assert O14_NOVY in html


def test_o14_klice_cs_en_novy_a_stary_zustava_2026_10_06():
    from locales import cs, en
    assert cs.REPORT_TEXTS["report.o1.bazal_nezaznamenan"] == "Bazální inzulin nezaznamenán"
    assert en.REPORT_TEXTS["report.o1.bazal_nezaznamenan"] == "Basal insulin not recorded"
    assert (en.REPORT_TEXTS["report.o1.bazal_nezaznamenan"]
            == en.REPORT_TEXTS["report.p3b.basal_insulin_not_recorded"])
    assert "report.p3b.basal_insulin_not_recorded" in cs.REPORT_TEXTS


def test_o14_anglicky_dq_bez_cestiny_2026_10_06():
    html = _o14_render(0.0, tbr1=6.0, locale="en")
    assert '<div class="note dq">Basal insulin not recorded</div>' in html
    assert '<div class="note bad">Basal' not in html
    assert 'class="note bad">' in html  # hypo dál červeně
    _o13_bez_cestiny(html)


# --- O-1.5 ---
# Pediatrie bez cílů D8-8 pro dospělé (K-D78-4). LX5-01 / LX5-03 / LX5-04
# platí pro dospělé, LX5-02 pro léčbu hypertenze u diabetu; hranice BMI WHO
# se u dětí nepoužívají. U `age_group == "pediatrie"` (export_report.
# vekova_skupina, vek < 18) ⇒ žádná věta, štítek ani čára D8-8; BMI jen číslo.
# ⛔ Dětské cíle (ISPAD HbA1c, BMI percentily) se nedomýšlejí. Dospělí a 65+
# beze změny. Render přes helper z test_d8_8 (HbA1c, TK, BMI, PPG, spánek).

from tests.test_d8_8_cile_kategorie_2026_10_06 import _render as _o15_render  # noqa: E402
from tests.test_report_en_p3b_2026_09_28 import _czech_hits as _o15_czech_hits  # noqa: E402
import html as _o15_html  # noqa: E402
from services.report_zdroje import ZDROJE as _O15_ZDROJE  # noqa: E402

#: věty, štítky a popisky čar D8-8 (CZ) — u pediatrie nesmí být nikde
O15_CS_ZAKAZANE = (
    "pro mnoho dospělých", "HbA1c (65+)", "(WHO)", "AASM doporučuje",
    "Cíl TK při léčbě", "ADA uvádí pro kapilární", "% (ADA)'", "cíl ADA při léčbě",
    "nadváha (WHO)", "podváha (WHO)", "130/80",
)
#: totéž v EN reportu (locales/en.py report.d8.*)
O15_EN_ZAKAZANE = (
    "for many adults", "HbA1c (65+)", "(WHO)", "AASM recommends",
    "BP goal when treating", "For capillary glucose", "% (ADA)'", "ADA treatment goal",
    "overweight (WHO)", "underweight (WHO)", "130/80",
)
#: klíče čar D8-8 v JS grafech
O15_CARY = ("tkSysD88", "tkDiaD88", "hba1cCilD88", "bmiWhoD88")


def _o15_zdroj(html: str, klic: str) -> bool:
    """Bibliografie zdroje ``klic`` je v oddílu „Zdroje" (= citace se použila)."""
    return _o15_html.escape(_O15_ZDROJE[klic], quote=False) in html


def _o15_js(html: str, canvas: str) -> str:
    i = html.index(f"getElementById('{canvas}')")
    return html[i:html.index("})();", i)]


@pytest.mark.parametrize("bmi", [17.0, 27.0])
@pytest.mark.parametrize("locale, zakazane", [("cs", O15_CS_ZAKAZANE),
                                              ("en", O15_EN_ZAKAZANE)])
def test_o15_pediatrie_bez_cilu_d8_8_2026_10_06(locale, zakazane, bmi):
    """Dřív: dítě s BMI 17 / 27 dostalo štítek WHO, větu HbA1c „pro mnoho
    dospělých", TK 130/80, PPG ADA, AASM a čáry v grafech."""
    html = _o15_render(age_group="pediatrie", bmi=bmi, locale=locale)
    for t in zakazane:
        assert t not in html, t
    for k in O15_CARY:
        assert k not in html, k
    for canvas in ("bpTrendChart", "hba1cTrendChart", "bmiTrendChart"):
        assert "annotation:{annotations:{}}" in _o15_js(html, canvas), canvas
    for kod in ("LX5-01", "LX5-02", "LX5-03", "LX5-04", "L4-21"):
        assert not _o15_zdroj(html, kod), kod


def test_o15_pediatrie_bmi_jen_cislo_hlavicka_a_karta_2026_10_06():
    html = _o15_render(age_group="pediatrie", bmi=17.0)
    assert "<span>BMI&nbsp;17,0</span>" in html
    i = html.index("Poslední BMI")
    karta = html[i:html.index("</div></div>", i)]
    assert ">17,0<" in karta
    assert "WHO" not in karta and "cit" not in karta
    # grafy, karty a PPG / spánek jako sekce zůstávají (mizí jen cíle)
    for canvas in ("bpTrendChart", "hba1cTrendChart", "bmiTrendChart"):
        assert f'id="{canvas}"' in html
    assert "Jídel pod&#160;10,0&#160;za 2 h" in html
    assert "Průměrná délka spánku: 6,2h za noc.</small></div>" in html
    assert "čistých jídel za sledované období.</p>" in html


def test_o15_pediatrie_en_bez_cestiny_2026_10_06():
    html = _o15_render(age_group="pediatrie", bmi=17.0, locale="en")
    assert _o15_czech_hits(html) == []


@pytest.mark.parametrize("locale, stitek", [("cs", "nadváha (WHO)"),
                                            ("en", "overweight (WHO)")])
def test_o15_dospely_bmi_27_beze_zmeny_2026_10_06(locale, stitek):
    html = _o15_render(age_group="dospeli", bmi=27.0, locale=locale)
    assert re.search(r"<span>BMI&nbsp;27[.,]0&nbsp;&#8212; " + re.escape(stitek)
                     + r'<sup class="cit"[^>]*>\[\d+\]</sup></span>', html)
    assert _o15_zdroj(html, "LX5-03")
    for k in O15_CARY:
        assert k in html, k
    assert "yMin:7.0,yMax:7.0" in _o15_js(html, "hba1cTrendChart")
    if locale == "cs":
        assert "pro mnoho dospělých (ADA)" in html
        assert "AASM doporučuje dospělým 7 a více hodin spánku" in html
        assert "Cíl TK při léčbě hypertenze u diabetu" in html
        assert "ADA uvádí pro kapilární glykemii" in html
        assert "6,2h za noc.</small><br><small" in html
    else:
        assert _o15_czech_hits(html) == []


@pytest.mark.parametrize("locale, veta", [
    ("cs", "HbA1c (65+): zdraví senioři"),
    ("en", "HbA1c (65+): healthy older adults")])
def test_o15_senior_65_l4_21_beze_zmeny_2026_10_06(locale, veta):
    html = _o15_render(age_group="senior", locale=locale)
    assert veta in html
    assert _o15_zdroj(html, "L4-21")
    assert "yMin:7.5,yMax:7.5" in _o15_js(html, "hba1cTrendChart")
    assert "% (ADA 2026, 65+)'" in _o15_js(html, "hba1cTrendChart")
    for k in O15_CARY:
        assert k in html, k


# --- O-1.6 ---
# Vlastní cíl pacienta (CL-NEW-03, ❔ D7-2): denní TIR je ve VLASTNÍM rozmezí
# (export_report daily_tir / daily_profiles s tir_low / tir_high profilu), práh
# 70 % (ADA) platí jen pro 3,9–10,0 ⇒ při vlastním cíli jedna neutrální barva
# #607D8B: čtverečky „TIR den po dni" + legenda (bez „≥ 70 % / < 70 %"), JS
# denních karet (`tc`), denní graf TIR a legenda „Jak cist denni kartu".
# Šedá „neúplná data" zůstává. Standardní cíl beze změny.

O16_NEUTRAL = "#607D8B"
O16_HODNOTICI = ("#388E3C", "#4CAF50", "#F9A825")


def _o16_render(*, vlastni: bool, locale: str = "cs") -> str:
    now = datetime.now(UTC)
    lo, hi = (3.9, 13.0) if vlastni else (3.9, 10.0)
    dny = [("2026-09-28", 85.0, False), ("2026-09-29", 55.0, False),
           ("2026-09-30", 40.0, True)]
    daily_tir = [{"date": d, "tir_percent": t, "avg_glucose": 8.0, "low_coverage": lc}
                 for d, t, lc in dny]
    profily = [{"date": d, "day_name": "Po", "date_label": d[8:10] + "." + d[5:7],
                "tir_percent": t, "low_coverage": lc, "has_hypo": False,
                "has_severe_hypo": False, "avg_glucose": 8.0, "reading_count": 280,
                "expected_readings": 288, "coverage_pct": 97.0, "cgm_points": [],
                "dose_points": []} for d, t, lc in dny]
    adv: dict = {"user_profile": {"target_low": lo, "target_high": hi, "weight_kg": 70},
                 "tir_std_pct": 60.0, "daily_profiles": profily}
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
            below_target_percent=1.0, total_readings=4000, avg_glucose=8.0,
            sd_glucose=2.4, cv_percent=30.0, sensor_active_percent=95.0,
            daily_tir=daily_tir),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(period_days=14),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _o16_ctverecky(html: str) -> str:
    """Úsek „TIR den po dni" (čtverečky + legenda) v lékařském souhrnu."""
    for nadpis in ("TIR den po dni", "TIR day by day"):
        if nadpis in html:
            i = html.index(nadpis)
            return html[i:html.index("</div></div>", html.index("border-radius:1px", i))]
    raise AssertionError("TIR den po dni chybí")


def _o16_js(html: str, kotva: str, delka: int = 400) -> str:
    i = html.index(kotva)
    return html[i:i + delka]


@pytest.mark.parametrize("locale", ["cs", "en"])
def test_o16_vlastni_cil_ctverecky_neutralni_2026_10_06(locale):
    """Dřív: 85 % zeleně #388E3C, 55 % žlutě #F9A825 + legenda ≥ 70 % / < 70 %."""
    ctv = _o16_ctverecky(_o16_render(vlastni=True, locale=locale))
    for b in O16_HODNOTICI:
        assert b not in ctv, b
    assert ctv.count(f"background:{O16_NEUTRAL};border-radius:3px") == 2
    # šedá „neúplná data" zůstává (čtvereček i položka legendy)
    assert ctv.count("background:#9E9E9E;border-radius:3px") == 1
    assert "background:#9E9E9E;border-radius:1px" in ctv
    assert "&#8805;70%" not in ctv and "&lt;70%</span>" not in ctv
    text = ("TIR ve vlastním rozmezí (bez normy)" if locale == "cs"
            else "TIR in own range (no norm)")
    assert (f'background:{O16_NEUTRAL};border-radius:1px;vertical-align:middle">'
            f"</span> {text}</span>") in ctv


@pytest.mark.parametrize("locale", ["cs", "en"])
def test_o16_vlastni_cil_denni_karty_a_graf_neutralni_2026_10_06(locale):
    """Dřív: JS karet `tc` 70 % ⇒ #4CAF50 / #F9A825, denní graf zeleně / žlutě."""
    html = _o16_render(vlastni=True, locale=locale)
    assert f"const tc=d.low_coverage?'#9E9E9E':'{O16_NEUTRAL}';" in html
    assert "d.tir_percent>=70" not in html
    graf = _o16_js(html, "getElementById('tir')")
    assert "backgroundColor:d.map(x=>'rgba(96,125,139,.8)')" in graf
    assert "x.tir_percent>=70" not in html
    assert "rgba(56,142,60,.8)" not in graf and "rgba(249,168,37,.8)" not in graf
    # legenda „Jak cist denni kartu": vzorový pruh + řádek bez zelena / zluta
    i = html.index('id="dailyGrid"')
    leg = html[i - 3000:i]
    assert "background:#4CAF50" not in leg and "#4CAF50,#4CAF50" not in leg
    assert f'width:75%;height:100%;background:{O16_NEUTRAL}"' in leg
    if locale == "cs":
        assert "Barevný pruh = TIR vizuálně, jedna barva: vlastní cíl, bez normy" in leg
        assert "zelená = cíl" not in leg
    else:
        assert "Colour bar = TIR visually, one colour: own target, no norm" in leg
        assert "green = target" not in leg


@pytest.mark.parametrize("locale", ["cs", "en"])
def test_o16_standardni_cil_beze_zmeny_2026_10_06(locale):
    html = _o16_render(vlastni=False, locale=locale)
    ctv = _o16_ctverecky(html)
    assert ctv.count("background:#388E3C;border-radius:3px") == 1      # 85 %
    assert ctv.count("background:#F9A825;border-radius:3px") == 1      # 55 %
    assert ctv.count("background:#9E9E9E;border-radius:3px") == 1      # neúplná
    assert "&#8805;70%</span>" in ctv and "&lt;70%</span>" in ctv
    assert O16_NEUTRAL not in ctv
    assert "const tc=d.low_coverage?'#9E9E9E':d.tir_percent>=70?'#4CAF50':'#F9A825';" in html
    assert "x.tir_percent>=70?'rgba(56,142,60,.8)':'rgba(249,168,37,.8)'" in html
    i = html.index('id="dailyGrid"')
    leg = html[i - 3000:i]
    assert 'width:75%;height:100%;background:#4CAF50"' in leg
    assert "linear-gradient(to right,#4CAF50,#4CAF50)" in leg
    if locale == "cs":
        assert "Barevný pruh = TIR vizuálně: zelená = cíl &#8805;&#160;70 % splněn, žlutá = nesplněn" in leg
    else:
        assert "Colour bar = TIR visually: green = target &#8805;" in leg


def test_o16_anglicky_vlastni_cil_bez_cestiny_2026_10_06():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _o16_render(vlastni=True, locale="en")
    assert _czech_hits(html) == [], _czech_hits(html)


def test_o16_klice_cs_en_2026_10_06():
    from locales import cs, en
    assert cs.REPORT_TEXTS["report.o1.tir_vlastni_bez_normy"] == "TIR ve vlastním rozmezí (bez normy)"
    assert en.REPORT_TEXTS["report.o1.tir_vlastni_bez_normy"] == "TIR in own range (no norm)"
    assert cs.REPORT_TEXTS["report.o1.pruh_tir_vlastni"].startswith("Barevný pruh = ")
    assert en.REPORT_TEXTS["report.o1.pruh_tir_vlastni"].startswith("Colour bar = ")

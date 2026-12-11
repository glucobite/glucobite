"""⭐ R-1.7 (6. 10. 2026) — rady pacientovi → „chybí data" + drobnosti.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-R-1-TEXTY-REPORTU-2026-10-06.md``
oddíl „### R-1.7" (nálezy v KONTROLA-ZAPIS-1.37.6):

* N-4 — rozkazovací tvary pro pacienta („Používejte tlačítko…", „Zapisujte
  léčbu…", „Logujte jídla…", „Skenujte pero…", „Noste Garmin…", „Naskenujte
  pero", „Nastavte typ inzulínu…", „Zadejte poslední HbA1c…", „Pojmenujte
  jídla…", „doplňte přes skenování…") + nálezy R-1.T („Noste CGM senzor…",
  „Pokračujte v nošení senzoru…", EN „Enter the date of birth…") → neutrálně
  „Chybí data: …" (lékařská zpráva je pro lékaře);
* DO-16 — „DM1 1 let", „-0 min", Body Battery s „%", „nespačrované bolusů";
* N-5 — skloňování podle čísla (helper ``sklonuj_r17``): příhoda / příhody /
  příhod, rok / roky / let, vzorek / vzorky tepu; „každý jídle", „ukázatele";
* N-3 — řádek „GMI vs. lab HbA1c" ze stejného zdroje jako sekce (záznamy,
  jinak profil), bez pokynu;
* N-8 — „✓ Poslední jídlo do cíle: 0 z N" bez „✓" (při > 0 beze změny);
* N-9 — popisek trendu TK jako definice;
* N-10 — „Zobrazeno 20 z N (nejnovejsi)." pod oříznutými tabulkami;
* N-12 — noční TBR karty bazálu s 1 desetinným místem;
* EN zbytek „3× z 9 assessable active days".

„Dnes spadne → po opravě projde": puštěno proti HEAD šabloně (fafb2c31) ze
scratchpadu. ⛔ Barvy, prahy, výpočty a export_report beze změny — test
kontroluje jen tištěné texty a výběr řádků tabulek.
"""
from __future__ import annotations

import html as _html
import re
from datetime import datetime, timezone

import pytest

from locales import cs, en
from routers import export_report as er
import routers.report_html as rh
from tests import test_r1_sanity_renderu_2026_10_06 as san
from tests.test_report_en_p3b_2026_09_28 import _czech_hits
from utils.i18n import translator

UTC = timezone.utc
LOCALES = ["cs", "en"]


def _render(advanced: dict, locale: str = "cs", **kw) -> str:
    now = datetime(2026, 10, 5, 22, 0, tzinfo=UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0}, "tir_std_pct": 80.0}
    for k, v in advanced.items():
        if k == "user_profile":
            adv["user_profile"] = {**adv["user_profile"], **v}
        else:
            adv[k] = v
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
                             below_target_percent=1.0, total_readings=4000,
                             avg_glucose=6.5, sensor_active_percent=95.0,
                             gmi_percent=7.0, gmi_mmolmol=53.0),
        insulin=er.ReportInsulinData(isf_estimates=[], avg_tdd=50.0, avg_rapid_daily=32.0,
                                     avg_slow_daily=18.0),
        quality=er.ReportDataQuality(**kw),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _vse(markup: str) -> str:
    """Celé HTML (i atributy) s rozbalenými entitami, bez diakritiky."""
    return san._fold(_html.unescape(markup))


# ═════════════════════════════════════════════════════════════════════════════
# (1) N-4 — modelový render R-1.T bez pokynů pacientovi (CZ i EN, 3 cíle)
# ═════════════════════════════════════════════════════════════════════════════

ZAKAZANE_CS = [
    r"Používejte tlačítko", r"Zapisujte léčbu", r"\blogujte\b", r"Skenujte pero",
    r"\bnoste\b", r"Naskenujte", r"Nastavte typ", r"\bZadejte\b", r"Pojmenujte",
    r"doplňte přes", r"Pokračujte v nošení", r"Zaznamenavejte", r"Povolte sync",
    r"aktualizujte v Profilu", r"Pro aktivaci:",
]
ZAKAZANE_EN = [
    r"\bUse the\b[^.<]{0,40}\bbutton", r"Record (?:the hypo )?treatment", r"\bLog (?:meals|every)",
    r"Scan the", r"\bWear the\b", r"wear the Garmin", r"Set the insulin type", r"\bEnter the\b",
    r"Name meals", r"add them by barcode", r"Keep wearing", r"Enable (?:sleep|step) sync",
    r"update it in the Profile",
]


@pytest.mark.parametrize("nastaveni,locale", san._vsechna())
def test_model_bez_pokynu_pacientovi_2026_10_06(nastaveni, locale):
    h = _vse(san._render(nastaveni, locale))
    for vzor in (ZAKAZANE_CS if locale == "cs" else ZAKAZANE_EN):
        nalezy = [h[max(0, m.start() - 60):m.end() + 40]
                  for m in re.finditer(vzor, h, re.I)]
        assert nalezy == [], (vzor, nalezy[:2])


@pytest.mark.parametrize("locale,ocekavane", [
    ("cs", ["Chybí data: bez zapsané léčby nelze popsat dobu zotavení s léčbou a bez léčby.",
            "Chybí noční data CGM.",
            "bolusů s párovatelným jídlem. Chybí data:",
            "pro analýzu chybí &#8805;3 výskyty stejného jídla (stejný název)",
            "jídel bez údaje o sacharidech (chybí data).",
            "Chybí data z hodinek Garmin.",
            "Typ inzulínu u per není v aplikaci nastavený."]),
    ("en", ["Missing data: without recorded treatment, recovery time with and without "
            "treatment cannot be described.",
            "Missing overnight CGM data.",
            "boluses with a pairable meal. Missing data:",
            "the analysis lacks &#8805;3 occurrences of the same meal (same name)",
            "meals without carbohydrate information (missing data).",
            "Missing data from the Garmin watch.",
            "The insulin type of the pens is not set in the app."]),
])
def test_model_chybi_data_neutralne_2026_10_06(locale, ocekavane):
    h = san._render("vlastni_3_6", locale)
    for t in ocekavane:
        assert t in h, t


def test_m193_a_lecba_0_bez_pokynu_2026_10_06():
    h = san._render("standard", "cs")
    assert ("(0/25). Chybí data: u ostatních příhod léčba není zapsaná &#8212; popis doby "
            "zotavení je proto neúplný.") in h
    assert "<b>Chybí data:</b> zápisy léčby hypa v aplikaci" in h


@pytest.mark.parametrize("nastaveni", [n for n, _, _ in san.NASTAVENI])
def test_model_en_bez_ceskych_zbytku_2026_10_06(nastaveni):
    h = san._render(nastaveni, "en")
    assert _czech_hits(h) == []
    t = san._fold(san._txt(h))
    # ASCII čeština, kterou `_czech_hits` nechytí (R-1.T nálezy)
    for zbytek in ("příhod zaznamenáno", "× z 9", "Zobrazeno", "nejnovější", "Chybí data"):
        assert zbytek not in t, zbytek
    assert "3× of 9 assessable active days" in t


# ═════════════════════════════════════════════════════════════════════════════
# (2) Varování „IOB data nejsou k dispozici. Naskenujte pero." (data beze změny)
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("locale,ocekavane,stare", [
    ("cs", "Chyb&#237; data aktivn&#237;ho inzulinu (IOB).", "Naskenujte pero"),
    ("en", "Missing active insulin (IOB) data.", "Scan the insulin pen"),
])
def test_varovani_no_iob_bez_pokynu_2026_10_06(locale, ocekavane, stare):
    w = translator(locale)("report.quality.no_iob")
    assert stare in w  # text v datech (export, mobil) beze změny
    h = _render({}, locale, warnings=[w])
    assert f'<div class="warn">{ocekavane}</div>' in h
    assert stare not in h


# ═════════════════════════════════════════════════════════════════════════════
# (3) N-3 — GMI vs. lab HbA1c ze stejného zdroje, bez pokynu
# ═════════════════════════════════════════════════════════════════════════════

_GL = {"lab_hba1c_pct": 7.1, "lab_date": "30.09.2026", "gmi_pct": 7.0, "gmi_mmolmol": 53.0,
       "delta_pct": -0.1, "days_since_lab": 6, "stale": False, "source": "hba1c_readings"}


def _radek_gmi(h: str) -> str:
    i = h.index("<tr><td>GMI vs. lab HbA1c")
    return h[i:h.index("</tr>", i)]


@pytest.mark.parametrize("locale", LOCALES)
def test_n3_hba1c_jen_v_zaznamech_radek_ma_cisla_2026_10_06(locale):
    h = _render({"gmi_lab_hba1c": _GL, "gmi_hba1c_delta": None}, locale)
    r = _radek_gmi(h)
    _c = (lambda s: s.replace(".", ",")) if locale == "cs" else (lambda s: s)  # BE-4
    assert _c("GMI&nbsp;7.0%&nbsp;vs.&nbsp;HbA1c&nbsp;7.1%").replace("vs,", "vs.") in r
    assert _c("-0.1") in r
    for z in ("Zadejte", "Enter the", "Chyb", "Missing"):
        assert z not in r, z


def test_n3_zaznam_ma_prednost_pred_profilem_2026_10_06():
    """Sekce i řádek z `gmi_lab_hba1c` (export vybral nejnovější); profil starší."""
    h = _render({"gmi_lab_hba1c": _GL,
                 "gmi_hba1c_delta": {"reliable": False, "gmi_pct": 7.0, "lab_hba1c": 8.0,
                                     "delta": -1.0, "lab_date": "01.01.2026",
                                     "days_since_lab": 278}})
    r = _radek_gmi(h)
    assert "HbA1c&nbsp;7,1%" in r and "8,0%" not in r


@pytest.mark.parametrize("locale,ocekavane", [
    ("cs", "Chyb&#237; data: laboratorn&#237; HbA1c nen&#237; v z&#225;znamech ani v profilu."),
    ("en", "Missing data: laboratory HbA1c is neither in the records nor in the profile."),
])
def test_n3_bez_hba1c_chybi_data_2026_10_06(locale, ocekavane):
    r = _radek_gmi(_render({}, locale))
    assert ocekavane in r
    assert "Zadejte" not in r and "Enter the latest" not in r


def test_n3_stary_lab_bez_aktualizujte_2026_10_06():
    h = _render({"gmi_lab_hba1c": {**_GL, "days_since_lab": 200, "stale": True}})
    r = _radek_gmi(h) + h[h.index("<tr><td>GMI vs. lab HbA1c"):][:900]
    assert "; k diskusi s l&#233;ka&#345;em.</td></tr>" in r
    assert "aktualizujte" not in h


@pytest.mark.parametrize("locale,ocekavane,stare", [
    ("cs", "let). Datum narozen&#237; v profilu chyb&#237; &#8212; c&#237;le bez v&#283;kov&#233;ho",
     "Zadejte datum"),
    ("en", "years). Date of birth is missing in the profile &#8212; targets without age",
     "Enter the date of birth"),
])
def test_datum_narozeni_bez_pokynu_2026_10_06(locale, ocekavane, stare):
    h = _render({}, locale)
    assert ocekavane in h and stare not in h


# ═════════════════════════════════════════════════════════════════════════════
# (4) DO-16 — „1 let", „-0 min", Body Battery bez „%", „nespárované bolusy"
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("roky,cs_tvar,en_tvar", [
    (1, "&nbsp;rok", "&nbsp;year"), (3, "&nbsp;roky", "&nbsp;years"),
    (12, "&nbsp;let", "&nbsp;years"), (0, "&nbsp;let", "&nbsp;years"),
])
def test_dm1_roky_sklonovani_2026_10_06(roky, cs_tvar, en_tvar):
    prof = {"user_profile": {"dm1_years": roky, "diabetes_onset_date": "2014-01-01"}}
    h = _render(prof, "cs")
    assert f"DM1&nbsp;{roky}{cs_tvar}" in h
    assert f"<td>Trvání DM1</td><td>{roky}{cs_tvar} (od 2014)</td>" in h
    he = _render(prof, "en")
    assert f"DM1&nbsp;{roky}{en_tvar}" in he
    assert re.search(r"&nbsp;(?:let|roky?)\b", he) is None


@pytest.mark.parametrize("avg,ocekavane", [(-0.3, "0 min"), (0.4, "0 min"), (-0.5, "0 min"),
                                           (-4.2, "-4 min"), (6.0, "+6 min")])
def test_bolus_timing_bez_minus_nuly_2026_10_06(avg, ocekavane):
    h = _render({"bolus_timing": {"avg_min": avg, "count": 5, "pct_before": 40.0}})
    i = h.find('<div style="font-size:28px;font-weight:700;color:#455A64">')
    assert i != -1
    assert h[i:].split(">", 1)[1].startswith(ocekavane + "<"), h[i:i + 120]


def test_body_battery_bez_procent_2026_10_06():
    from tests import test_d7_6_interni_skore_nositelna_2026_10_06 as d76
    h = d76._render()
    assert ">30,0</td>" in h and ">70,0</td>" in h
    assert ">30.0%</td>" not in h and ">70.0%</td>" not in h
    assert "BB &lt;25%" not in h


def test_nesparovane_bolusy_2026_10_06():
    h = san._render("standard", "cs")
    assert "Korekční dávky a nespárované bolusy se nepočítají." in h
    assert "nespačrované" not in h
    he = san._render("standard", "en")
    assert "Correction doses and unpaired boluses are not counted." in he


# ═════════════════════════════════════════════════════════════════════════════
# (5) N-5 — skloňování podle čísla
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("n,tvar", [(0, 5), (1, 1), (2, 2), (4, 2), (5, 5), (21, 5),
                                    (1.5, 5), (None, 5), (-3, 2)])
def test_tvar_cz_2026_10_06(n, tvar):
    assert rh.tvar_cz_r17(n) == tvar


@pytest.mark.parametrize("n,unit,ocekavane", [
    (288, "vzorků tepu", "288 vzorků tepu"), (2, "vzorků tepu", "2 vzorky tepu"),
    (1, "vzorků tepu", "1 vzorek tepu"), (3, "minutových vzorků", "3 minutové vzorky"),
    (1, "vzorků tepu z telefonu", "1 vzorek tepu z telefonu"),
    (2, "záznamů", "záznamů: 2"), (7, "", "7"),
])
def test_objem_dne_2026_10_06(n, unit, ocekavane):
    assert rh.objem_dne_r17(n, unit) == ocekavane


def test_objem_dne_ve_sablone_2026_10_06():
    import inspect
    src = inspect.getsource(rh._build_html)
    assert src.count("objem_dne_r17(") == 2
    assert '{_q["best_day_volume"]} {_q.get("volume_unit", "")}' not in src


def _hypo(n: int) -> list:
    return [{"start": f"2026-10-0{i + 1}T03:00:00+00:00", "start_local": "05:00",
             "start_date_local": f"0{i + 1}.10", "duration_min": 30, "nadir": 3.5,
             "level": 1, "nocturnal": True, "pozdni_vecer": False, "hour": 5,
             "root_cause": "Nezjistena"} for i in range(n)]


@pytest.mark.parametrize("n,cs_tvar,en_tvar", [(1, "příhoda", "event"), (3, "příhody", "events"),
                                               (5, "příhod", "events")])
def test_prihody_sklonovani_2026_10_06(n, cs_tvar, en_tvar):
    adv = {"hypo_events": _hypo(n), "hypo_count": n, "hypo_nocturnal": n}
    h = _render(adv, "cs")
    assert f"Celkem: <b>{n}</b> {cs_tvar} &nbsp;|&nbsp; Noční:" in h
    assert f"<b>{n}</b> {cs_tvar} za 14 dní" in h
    assert f"{n} {cs_tvar} bez zjištěné souvislosti v datech" in h
    he = _render(adv, "en")
    assert f"Total: <b>{n}</b> {en_tvar} &nbsp;|&nbsp; Overnight:" in he
    assert f"{n} {en_tvar} with no context found in the data" in he
    assert _czech_hits(he) == []
    assert "příhod" not in he


def test_ukazatele_a_jidlem_2026_10_06():
    src = open(rh.__file__, encoding="utf-8").read()
    assert "uk\\xe1zatele" not in src and "ukázatele" not in src
    assert "párovatelným jídle." not in src and "každý jídle" not in src


# ═════════════════════════════════════════════════════════════════════════════
# (6) N-8 — „✓" jen při > 0 dnech do cíle
# ═════════════════════════════════════════════════════════════════════════════

def _ew(last: float) -> dict:
    return {"user_profile": {"eating_window_end": 19.0},
            "eating_window": {"days_with_data": 6, "avg_first_meal_hour": 8.0,
                              "avg_last_meal_hour": last, "avg_window_hours": 10.0,
                              "daily_data": [{"date": f"2026-09-2{d}", "first_meal_hour": 8.0,
                                              "last_meal_hour": last} for d in range(6)]}}


@pytest.mark.parametrize("locale,veta", [
    # 🟡 R2-d (7. 10. 2026, T-35): report vyká („do vaseho nastaveneho cile")
    ("cs", "Poslední jídlo do vašeho nastaveného cíle 19:00: <b>0</b> z 6 dní."),
    ("en", "Last meal by your set target 19:00: <b>0</b> of 6 days."),
])
def test_n8_nula_dni_bez_fajfky_2026_10_06(locale, veta):
    h = _render(_ew(21.0), locale)
    assert veta in h
    assert "&#10003; " + veta not in h


def test_n8_vic_nez_nula_beze_zmeny_2026_10_06():
    h = _render(_ew(18.0))
    # 🟡 R2-d (7. 10. 2026, T-35): vykání
    assert "&#10003; Poslední jídlo do vašeho nastaveného cíle 19:00: <b>6</b> z 6 dní." in h
    assert "tveho nastaveného" not in h
    assert "background:#E8F5E9;border-left:4px solid #2E7D32" in h  # barvy beze změny (O-1)


# ═════════════════════════════════════════════════════════════════════════════
# (7) N-9 — popisek trendu TK; N-10 — „Zobrazeno N z M"
# ═════════════════════════════════════════════════════════════════════════════

def _tk(n: int) -> dict:
    return {"blood_pressure": {
        "available": True, "count": n, "avg_systolic": 128.0, "avg_diastolic": 80.0,
        "trend": "stable", "readings": [{"date": f"2026-09-{(i % 28) + 1:02d}T07:00:00",
                                         "systolic": 128, "diastolic": 80, "pulse": 60}
                                        for i in range(n)]}}


@pytest.mark.parametrize("locale,ocekavane", [
    ("cs", "(trend = systolický tlak, rozdíl průměru první a druhé poloviny měření &gt; 5 mmHg)"),
    ("en", "(trend = systolic pressure, difference between the means of the first and second "
           "half of the readings &gt; 5 mmHg)"),
])
def test_n9_tk_trend_definice_2026_10_06(locale, ocekavane):
    h = _render(_tk(6), locale)
    assert ocekavane in h
    assert '<div class="ms">systolický tlak: rozdíl' not in h


@pytest.mark.parametrize("locale,ocekavane", [
    ("cs", "Zobrazeno 20 z 25 (nejnovější)."), ("en", "Shown 20 of 25 (most recent)."),
])
def test_n10_hypo_tabulka_nejnovejsich_20_2026_10_06(locale, ocekavane):
    ev = _hypo(9) + [{**e, "start": f"2026-10-{i + 10:02d}T03:00:00+00:00",
                      "start_date_local": f"{i + 10:02d}.10"} for i, e in enumerate(_hypo(9))]
    ev += [{**e, "start": f"2026-10-{i + 19:02d}T03:00:00+00:00",
            "start_date_local": f"{i + 19:02d}.10"} for i, e in enumerate(_hypo(7))]
    assert len(ev) == 25
    h = _render({"hypo_events": ev, "hypo_count": 25}, locale)
    assert ocekavane in h
    # nejnovějších 20 (vzestupné pořadí zachováno): první 5 v tabulce není
    tab = h[h.index("Hypoglykemické příhody (25 celkem)") if locale == "cs"
            else h.index("(25 total)"):]
    tab = tab[:tab.index("</table>")]
    assert ">01.10</td>" not in tab and ">25.10</td>" in tab


def test_n10_bez_orezu_bez_poznamky_2026_10_06():
    h = _render({"hypo_events": _hypo(5), "hypo_count": 5})
    assert "Zobrazeno" not in h
    assert rh.oriznuto_r17(20, 20) == "" and rh.oriznuto_r17(20, 21) != ""
    assert rh.nejnovejsi_r17([1, 2, 3], 2) == [2, 3]
    assert rh.nejnovejsi_r17(None, 2) == []


def test_n10_hba1c_hmotnost_poznamka_2026_10_06():
    rd = [{"date": f"2026-0{1 + i // 28}-{(i % 28) + 1:02d}", "value": 80.0 + i / 10}
          for i in range(25)]
    h = _render({"weight_trend": {"available": True, "count": 25, "latest": 82.4,
                                  "trend": "stable", "readings": rd}})
    assert "Hmotnost: Zobrazeno 20 z 25 (nejnovější)." in h
    assert "HbA1c: Zobrazeno" not in h


def test_n10_zdroj_bez_prvnich_n_2026_10_06():
    import inspect
    src = inspect.getsource(rh._build_html)
    for stare in ("hypo_events[:20]", "tar_episodes[:20]", "tar_episodes_cil[:20]",
                  "_rs_events[:15]", "Zobrazeno prvních 15"):
        assert stare not in src, stare
    # aktivity: prvních 20 s pravdivou poznámkou zůstávají (blok se v testu
    # aktivit spouští samostatně, bez helperů modulu)
    assert "Zobrazeno prvních 20 z {_ag_n} aktivit." in src


# ═════════════════════════════════════════════════════════════════════════════
# (8) N-12 — noční TBR karty bazálu s 1 desetinným místem
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("locale,ocekavane", [
    # 🟡 R2-d (7. 10. 2026, T-35): report vyká („jste pod")
    ("cs", "jste pod 3,9 mmol/L 4,5 % času — cíl &lt;4 %"),
    ("en", "for 4.5% of the night (00:00–06:00) — target &lt;4"),
])
def test_n12_bazal_tbr_desetinne_misto_2026_10_06(locale, ocekavane):
    h = san._render("standard", locale)
    assert ocekavane in h
    assert "jste pod 3,9 mmol/L 4 % času" not in h and "for 4% of the night" not in h
    assert "jsi pod" not in h  # 🟡 R2-d


def test_n12_helper_jen_presny_tvar_2026_10_06():
    # export píše f"{4.5:.0f}" = „4" (zaokrouhlení na sudou) ⇒ „4 % času"
    t = "V noci (00–06 h) jsi pod 3,9 mmol/L 4 % času — cíl &lt;4 %."
    assert rh.tbr_bazal_text_r17(t, 4.5) == t.replace(" 4 % času", " 4,5 % času")
    assert rh.tbr_bazal_text_r17("jiný text 5 % času", 4.5) == "jiný text 5 % času"
    assert rh.tbr_bazal_text_r17(t, None) == t
    assert rh.tbr_bazal_text_r17("for 5% of the night", 4.6) == "for 4,6% of the night"
    assert rh.tbr_bazal_text_r17(t, 5.4) == t  # jiné číslo než v textu ⇒ beze změny


# ═════════════════════════════════════════════════════════════════════════════
# (9) Katalog — nové klíče cs ⇔ en, EN bez češtiny
# ═════════════════════════════════════════════════════════════════════════════

def _r17_klice() -> list[str]:
    src = open(cs.__file__, encoding="utf-8").read()
    blok = src[src.index("# ⭐ R-1.7 (6. 10. 2026, N-4 / DO-16"):]
    return re.findall(r'"(report\.r1\.[a-z0-9_]+)":', blok)


def test_nove_klice_cs_en_2026_10_06():
    klice = _r17_klice()
    assert len(klice) >= 40
    for k in klice:
        assert k in cs.REPORT_TEXTS and k in en.REPORT_TEXTS, k
        assert cs.REPORT_TEXTS[k] != en.REPORT_TEXTS[k], k
        assert _czech_hits(en.REPORT_TEXTS[k]) == [], k
        for z in ("Používejte", "Logujte", "Noste", "Zadejte", "Skenujte", "Pojmenujte",
                  "Use the", "Log meals", "Wear the", "Enter the", "Scan the"):
            assert z not in cs.REPORT_TEXTS[k] and z not in en.REPORT_TEXTS[k], (k, z)
    assert "nespačrované" not in cs.REPORT_TEXTS["report.r1.rapid_k_jidlu_r17"]

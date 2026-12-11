"""⭐ D8-5 (6. 10. 2026) — kauzální a hodnoticí věty, imperativy, obecné výklady.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-D7-D8-REPORT-2026-10-06.md``
oddíl „#### D8-5", ``OTAZKY-D7-D8.md`` T-20 až T-27, T-29 a rozhodnutí 8
(obecné výklady a rady bez zdroje ⇒ smazat; box „Co zlepšit" jen ukáže
nejslabší složky skóre):

* smazat: S5-32, S5-39, S5-43, S5-46, S5-66, S5-77, S5-95, S5-100, S5-101,
  S5-110, S5-126, S5-49 (Ref + hypotéza), rady boxu „Co zlepšit" (S5-70, S5-71)
  + věci odložené z D7-3 / D7-4 / D7-5 / D7-6 / D8-3 / D8-4 (hypotéza BVI, úvod
  heatmapy, úvod Bolus timing, „špatných dní", „Sledujte…");
* popis dat: S5-21, S5-104 (⛔ „Sledujte"), S5-23, S5-82, S5-83, S5-97,
  S5-55, S5-85, S5-123, S5-124;
* ponechat: S5-96, S5-111, S5-128, S5-121 (+ štítek „pravidlo GlucoBite");
* věty jmenující dávkování (zbytek D6-4a) → „probrat s lékařem".

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from routers import export_report as er
import routers.report_html as rh
from tests import test_d6_4a_rady_k_davce_sablona_2026_10_05 as d64a
from tests import test_d6_8_doporuceni_bez_zdroje_2026_10_05 as d68
from tests import test_d7_3_hypo_lecba_2026_10_06 as d73
from tests import test_d7_4_jidla_bolusy_2026_10_06 as d74
from tests import test_d7_6_interni_skore_nositelna_2026_10_06 as d76
from tests import test_d8_4_jidla_inzulin_2026_10_06 as d84
from tests.test_d6_9_grep_tistene_texty_2026_10_05 import _tistene_retezce
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

NEUTRALNI = rh.NEUTRALNI_TEXT_D73

#: Fráze, které D8-5 z tištěných řetězců šablony odstraňuje (kromě komentářů
#: a docstringů). Dnes (před D8-5) je v šabloně každá.
ZAKAZANE_SABLONA = (
    "Vynechání bolusu způsobuje",            # S5-32
    "replenishment glykogenu",               # S5-39
    "vyčerpaný organismus",                  # S5-43
    "Hypotéza:</strong>",                    # S5-43
    "Další možné příčiny hyperglykemie",     # S5-46
    "Klesající HbA1c",                       # S5-66
    "běžný provoz, ne porucha",              # S5-77
    "nese rychlost nástupu",                 # S5-95
    "PERSONA-INSULIN",                       # S5-100
    "Dynamický prahování",                   # S5-101
    "glykemická kontrola je nejdůležitější", # S5-110
    "Zaharieva", "Rinaldi",                  # S5-49
    "prodlouženým lačněním",                 # S5-49
    "spánková hygiena", "Regeneraci podpoří",  # S5-70 / S5-71
    "často známka vyššího stresu", "Zvažte snížení zátěže",
    "Co zlepšit",
    "Sledujte vzorec", "Sledujte korelaci",  # S5-21, S5-104
    "Sledujte režim", "Sledujte, zda",       # víkend, „Co zlepšit"
    "pravděpodobně způsobeno chybějícími",   # S5-23
    "významně zpřesní",
    "Zlepšení logování na &gt;80% dní",
    "vedla k hypoglykemii",                  # S5-97
    "hodnocena jako neúspěšná",
    "Úspěšnost korekcí (CGM v cíli",         # S5-123
    "&#8594; hypo ",                         # S5-55 (denní karta)
    "Odhaluje opakující se vzorce",          # D7-5 odloženo
    "začne působit dříve",                   # D8-4 odloženo
    "Rozptyl dávek může být dán",            # D7-4 odloženo
    "Bezpečnostní priorita",                 # D8-3 odloženo (jmenuje dávkování)
    "(dávkování a načasování inzulinu)",     # zbytek D6-4a
    "Večerní dávkování probrat",
    "Režim IF a dávkování",
    "večerního dávkování",
)

#: Klíče katalogu, které D8-5 přidává (cs i en).
NOVE_KLICE_REPORT = (
    "report.d8.pravidlo_gb", "report.d8.nejvetsi_vaha", "report.d8.nejslabsi_slozky",
    "report.d8.nejslabsi_podle", "report.d8.hba1c_prehled", "report.d8.cgm_dva_definice",
    "report.d8.orientacni_konzultujte", "report.d8.nezjistena_muze_souviset",
    "report.d8.dni_se_zaznamem", "report.d8.x_pod_3_0", "report.d8.insight_vzorec",
    "report.d8.oproti_pracovnim_dnum", "report.d8.korekce_uspesnost_karta",
    "report.d8.mmol_okno", "report.d8.h_po_korekci", "report.d8.hypo_nasledovalo_po",
    "report.d8.korekcich_tecka", "report.d8.vynechane_data_pero", "report.d8.hm_uvod",
    "report.d8.iob_filtr_max", "report.d8.vecerni_bolus_hypo", "report.d8.if_rezim_probrat",
    "report.d8.noci_nasledovala_hyper", "report.d8.casovani_vecere_probrat",
    "report.d8.pozdni_jidlo_probrat", "report.d8.standardni_vzorec",
    "report.d8.souvislost_ne_pricina_zavorka", "report.d8.korelace_sila_definice",
    "report.d8.korelace_kladna_zaporna", "report.d8.wl_pro_lekare", "report.d8.bb_graf",
)
NOVE_KLICE_MESSAGES = (
    "report.d8.korekce_uspesnost", "report.d8.male_korekce_text",
    "report.d8.nocni_hypo_titulek", "report.d8.bazal_cas_kolisa",
    "report.d8.bazal_hypo_text", "report.d8.hypo_hodiny_text", "report.d8.hm_mimo_pasmo",
)


# ── šablona (tištěné řetězce) ────────────────────────────────────────────────

@pytest.mark.parametrize("fraze", ZAKAZANE_SABLONA)
def test_fraze_neni_v_tistenych_textech_sablony_2026_10_06(fraze):
    nalezy = [r[:80] for r in _tistene_retezce() if fraze in r]
    assert nalezy == [], (fraze, nalezy)


def test_nove_klice_cs_en_2026_10_06():
    from locales import cs, en
    for k in NOVE_KLICE_REPORT:
        assert k in cs.REPORT_TEXTS and k in en.REPORT_TEXTS, k
    for k in NOVE_KLICE_MESSAGES:
        assert k in cs.MESSAGES and k in en.MESSAGES, k
    # staré klíče zůstávají (úklid po 31. 10.)
    for k in ("report.pattern.small_corrections.text", "report.pattern.basal_variable",
              "report.pattern.night_hypo.title", "report.hm_pattern.out_of_range",
              "report.v10.severe_hypo", "report.p3b.hypothesis"):
        assert k in cs.MESSAGES or k in cs.REPORT_TEXTS, k


# ── Wellness: box „Co zlepšit" → nejslabší složky (S5-70, S5-71, S5-110) ──────

@pytest.fixture(scope="module")
def wellness_cs() -> str:
    return d68._render()


def test_nejslabsi_slozky_bez_rad_2026_10_06(wellness_cs):
    i = wellness_cs.index("Nejslabší složky skóre")
    box = wellness_cs[i:wellness_cs.index("</ul>", i)]
    assert "Podle podílu dosažených bodů z maxima složky; bez doporučení." in box
    # model d68: TIR 28/30, Bez hypo 18/20, Spánek 6/15 ⇒ jen spánek pod 85 %
    assert "<li style=\"margin:4px 0\"><b>Spánek</b></li>" in box
    for rada in ("hygiena", "pomuze", "Pomůže", "probrat", "Zvažte", "Sledujte", "je nízký"):
        assert rada not in box, rada
    assert "Co zlepšit" not in wellness_cs


def test_popis_vah_bez_nejdulezitejsi_2026_10_06(wellness_cs):
    assert "<b>TIR 30</b> = největší váha; <b>Bez hypo 20</b>" in wellness_cs
    assert "nejdulezitejsi" not in wellness_cs


def test_hba1c_bez_hodnoceni_trendu_2026_10_06(wellness_cs):
    assert ("BMI je dopocitano z hmotnosti a výšky z profilu pacienta.</div>"
            in wellness_cs)
    assert "Klesající HbA1c" not in wellness_cs


def test_wellness_hba1c_anglicky_2026_10_06():
    html = d68._render("en")
    assert _czech_hits(html) == [], _czech_hits(html)
    for en_txt in ("Weakest score components",
                   "By the share of points achieved out of the component maximum; no recommendations.",
                   "= the greatest weight;",
                   "BMI is calculated from weight and height in the patient profile.</div>"):
        assert en_txt in html, en_txt
    for stare in ("Decreasing HbA1c", "glycaemic control is the most important",
                  "Sleep hygiene", "What to improve"):
        assert stare not in html, stare


# ── korekce, vynechané bolusy, BVI, asistent (S5-32, S5-97, S5-123, S5-100) ──

@pytest.fixture(scope="module")
def bolusy_cs() -> str:
    adv = d74._adv()
    adv["basal_bolus"] = dict(adv["basal_bolus"], correction_overshoot_count=2)
    return _render_adv(d74, adv, "cs")


def _render_adv(modul, adv: dict, locale: str) -> str:
    """Render přes `_render` daného testu s nahrazeným `advanced`."""
    puvodni = modul._adv
    try:
        modul._adv = lambda **_: adv
        return modul._render(locale)
    finally:
        modul._adv = puvodni


def test_korekce_definice_uspesnosti_2026_10_06(bolusy_cs):
    assert ("Úspěšnost korekcí (konec v 3,9&#8211;10,0 mmol/L; okno 30 min &#8211; 3 "
            "h po korekci)") in bolusy_cs
    assert "CGM v cíli za 2-3h" not in bolusy_cs


def test_korekce_po_ktere_hypo_popis_dat_neutralne_2026_10_06(bolusy_cs):
    veta = "&#9432; Hypo následovalo po 2 korekcích.</div>"
    assert veta in bolusy_cs
    i = bolusy_cs.index(veta)
    assert f'color:{NEUTRALNI};font-style:italic' in bolusy_cs[i - 120:i]
    assert "vedla k hypoglykemii" not in bolusy_cs
    assert "neuspesna" not in bolusy_cs


def test_korekce_definice_z_konstant_2026_10_06(monkeypatch):
    monkeypatch.setattr(er, "KOREKCE_OKNO_OD", timedelta(minutes=45))
    monkeypatch.setattr(er, "KOREKCE_OKNO_DO", timedelta(hours=4))
    html = d74._render()
    assert "okno 45 min &#8211; 4 h po korekci)" in html


def test_vynechane_bolusy_bez_kauzality_2026_10_06(bolusy_cs):
    assert "Data z NovoPen 6 NFC — párování jídlo +-30 min od dávky." in bolusy_cs
    assert "způsobuje postprandiální" not in bolusy_cs


def test_bvi_bez_hypotezy_a_asistent_bez_persona_2026_10_06(bolusy_cs):
    assert "Rozptyl dávek u stejného názvu jídla: 65 %" in bolusy_cs
    assert "Rozptyl dávek může být dán" not in bolusy_cs
    assert "Orientační — konzultujte s lékařem." in bolusy_cs
    assert "PERSONA" not in bolusy_cs


def test_bolusy_anglicky_2026_10_06():
    adv = d74._adv()
    adv["basal_bolus"] = dict(adv["basal_bolus"], correction_overshoot_count=2)
    html = _render_adv(d74, adv, "en")
    assert _czech_hits(html) == [], _czech_hits(html)
    for en_txt in ("Hypoglycaemia followed 2 corrections.",
                   "Correction success rate (end value within",
                   "mmol/L; window 30 min &#8211; 3 h after the correction)",
                   "Data from NovoPen 6 NFC — meal pairing within +-30 min of the dose.",
                   "Indicative — consult the clinician."):
        assert en_txt in html, en_txt
    for stare in ("led to hypoglycaemia", "unsuccessful", "causes postprandial",
                  "PERSONA", "may be due to portion size"):
        assert stare not in html, stare


# ── aktivity, léčba hypa, hyperglykémie, heatmapa (S5-39, S5-95, S5-46, D7-5) ──

@pytest.fixture(scope="module")
def hypo_cs() -> str:
    return d73._render()


def test_post_cviceni_bez_hypotezy_2026_10_06(hypo_cs):
    assert "TAR po fyzické aktivitě" in hypo_cs
    assert "Režim po aktivitě (jídlo, korekce) probrat s lékařem." in hypo_cs
    assert "Možná příčina" not in hypo_cs and "replenishment" not in hypo_cs


def test_lecba_hypa_bez_vykladu_typu_cukru_2026_10_06(hypo_cs):
    assert "<b>Rebound</b> = glykemie" in hypo_cs
    assert "nese rychlost nástupu" not in hypo_cs


def test_hyper_epizody_bez_vyctu_pricin_2026_10_06(hypo_cs):
    assert "Souvislosti jsou popis dat" in hypo_cs  # sekce se vykreslila
    assert "Další možné příčiny" not in hypo_cs
    assert "menstruační cyklus" not in hypo_cs


def test_heatmapa_uvod_bez_hypotezy_2026_10_06(hypo_cs):
    assert "Průměrná glykemie / variabilita (SD) podle dne týdne a hodiny." in hypo_cs
    assert "Odhaluje opakující" not in hypo_cs
    assert "pátek večer" not in hypo_cs


def test_hypo_aktivity_anglicky_2026_10_06():
    html = d73._render("en")
    assert _czech_hits(html) == [], _czech_hits(html)
    assert "Mean glucose / variability (SD) by day of week and hour." in html
    for stare in ("glycogen replenishment", "Possible cause", "Reveals recurring", "Other possible causes",
                  "speed of onset"):
        assert stare not in html, stare


# ── Body Battery, označené dny, dva CGM, Pro lékaře, korelace (S5-43, S5-21,
#    S5-77, S5-121, „špatných dní") ──────────────────────────────────────────

def _adv_d76_plus() -> dict:
    adv = d76._adv()
    adv["oura"] = dict(adv["oura"], correlations=[
        {"r": 0.42, "n": 10, "icon": "&#128154;", "label": "HRV &#215; TIR"}])
    adv["hypo_level2"] = 2
    adv["weekday_weekend"] = {
        "weekday_stats": {"day_count": 5, "tir_percent": 80.0},
        "weekend_stats": {"day_count": 2, "tir_percent": 60.0},
        "weekday_weekend_diff": {"tir_diff": -20.0, "cgm_diff": 1.0}}
    return adv


@pytest.fixture(scope="module")
def nositelna_cs() -> str:
    return _render_adv(d76, _adv_d76_plus(), "cs")


def test_body_battery_bez_hypotezy_2026_10_06(nositelna_cs):
    assert ("slouží jako podpůrný signál.<br><br>Graf zobrazuje průběh BB"
            in nositelna_cs)
    assert "Hypotéza" not in nositelna_cs
    assert "glykogenové zásoby" not in nositelna_cs


def test_oznacene_dny_a_vikend_bez_sledujte_2026_10_06(nositelna_cs):
    assert ("<strong>Označené dny (interní ukazatel):</strong> 4 (2026-09-01, 2026-09-02, "
            "2026-09-03, 2026-09-04).") in nositelna_cs
    # ⭐ R-2 (17. 11. 2026, R-1.3): rozdíl TIR v p. b. (dřív „20%“).
    assert "TIR o víkendu horší o 20 p. b. oproti pracovním dnům." in nositelna_cs
    assert "20% oproti pracovním dnům." not in nositelna_cs
    assert "Sledujte vzorec" not in nositelna_cs
    assert "Sledujte režim" not in nositelna_cs


def test_zavazne_hypo_bez_jmenovani_davkovani_2026_10_06(nositelna_cs):
    assert ("<strong>Závažné hypoglykemie:</strong> 2x pod 3,0 mmol/L. Probrat s lékařem."
            in nositelna_cs)
    assert "Bezpečnostní priorita" not in nositelna_cs
    assert "dávkování a načasování" not in nositelna_cs


def test_dva_cgm_bez_uklidneni_2026_10_06(nositelna_cs):
    assert ("stejná definice, jakou používá aplikace pro upozornění v reálném čase. "
            "Počítáno jen ze senzorových hodnot") in nositelna_cs
    assert "běžný provoz" not in nositelna_cs


def test_wellness_pro_lekare_bez_spatnych_dni_2026_10_06(nositelna_cs):
    # 🟡 R-1.7 (6. 10. 2026, N-5): překlep „ukázatele" → „ukazatele".
    assert "Nenahrazuje standardní klinické ukazatele (TIR, GMI, TBR).</div>" in nositelna_cs
    assert "ukázatele" not in nositelna_cs
    assert "špatných dní" not in nositelna_cs
    assert "sledovat trend" not in nositelna_cs


def test_korelace_sila_se_stitkem_pravidlo_gb_2026_10_06(nositelna_cs):
    assert "silná od 0,7 (pravidlo GlucoBite). kladná = obě hodnoty" in nositelna_cs


def test_nositelna_anglicky_2026_10_06():
    html = _render_adv(d76, _adv_d76_plus(), "en")
    assert _czech_hits(html) == [], _czech_hits(html)
    for en_txt in ("strong from 0.7 (GlucoBite rule). positive = both values",
                   "x below 3.0 mmol/L. Discuss with the clinician.",
                   "20 pp compared with weekdays.",
                   "It does not replace standard clinical indicators (TIR, GMI, TBR).</div>",
                   "the same definition the app uses for real-time alerts. Calculated only"):
        assert en_txt in html, en_txt
    for stare in ("Monitor the pattern", "Monitor the weekend", "Hypothesis", "Safety priority", "normal operation",
                  "bad days", "insulin dosing and timing"):
        assert stare not in html, stare


# ── stravovací okno a IF karta (S5-49, S5-104, zbytek D6-4a) ──────────────────

def test_if_karta_bez_reference_a_hypotezy_2026_10_06():
    html = d64a._render(d64a._adv_vse(if_okno=True))
    assert "Detekován vzorec přerušovaného půstu" in html
    assert "&#9888; Režim IF probrat s endokrinologem. Průměrný začátek stravování:" in html
    for stare in ("Zaharieva", "Rinaldi", "prodlouženým lačněním", "a dávkování probrat"):
        assert stare not in html, stare
    # 🟡 R-1.3 (6. 10. 2026, DO-6): věta jen při nálezu (box D8-6 / souvislost);
    # model nemá korelaci ani `late_meal_night_hyper_pct_d86` ⇒ dřív „in" → „not in".
    assert "Pozdní jídlo a noční hyperglykemii probrat s lékařem." not in html


def test_standardni_okno_popis_dat_2026_10_06():
    html = d64a._render(d64a._adv_vse(if_okno=False))
    assert "— standardní vzorec. Ranní TBR (blok 06–12h):" in html
    assert "Sledujte korelaci" not in html


@pytest.mark.parametrize("if_okno", [True, False])
def test_stravovaci_okno_anglicky_2026_10_06(if_okno):
    html = d64a._render(d64a._adv_vse(if_okno=if_okno), locale="en")
    assert _czech_hits(html) == [], _czech_hits(html)
    assert "Zaharieva" not in html and "Monitor the correlation" not in html
    # 🟡 R-1.3 (6. 10. 2026, DO-6): bez nálezu se věta netiskne (dřív „in").
    assert "Discuss late meals and overnight hyperglycaemia with the clinician." not in html


# ── Bolus timing, nalačno IOB filtr, denní karta (D8-4 odloženo, S5-101, S5-55) ─

def test_bolus_timing_uvod_bez_vykladu_2026_10_06():
    html = d84._render()
    assert "Kladné = inzulin po jídle.<br>Data z párování NovoPen 6 NFC" in html
    assert "začne působit dříve" not in html


def test_denni_karta_bez_sipky_2026_10_06(bolusy_cs):
    assert ("${d.m249_warning.bolus_time}; hypo ${d.m249_warning.hypo_time} "
            "(souvislost, ne příčina)</div>") in bolusy_cs
    assert "&#8594; hypo ${d.m249_warning" not in bolusy_cs


def test_nalacno_iob_filtr_bez_tvrzeni_2026_10_06():
    # 🟡 R-1.6 (6. 10. 2026, N-7): vzorec „IOB filtr: … (max(0,5; TDD×3%))"
    # → lidská věta „Bez mereni, kdy byl aktivni inzulin ≥ X U (prah = 3 % …)"
    # ⇒ kotva řádku nový text, vzorec už v tištěných řetězcích není; „bias" dál ne.
    assert not [r for r in _tistene_retezce() if "max(0,5; TDD&times;3%)" in r]
    src = [r for r in _tistene_retezce() if "práh = 3 % průměrné denní dávky inzulinu" in r]
    assert src and all("bias" not in r for r in src)


# ── karty vzorců z dat (export_report._detect_patterns, heatmapa) ─────────────

def _vzorce(adv: dict, locale: str = "cs") -> list[dict]:
    token = er._report_locale_var.set(locale)
    try:
        return er._detect_patterns(adv)
    finally:
        er._report_locale_var.reset(token)


ADV_VZORCE = {
    "basal_bolus": {"correction_ratio": 50.0, "correction_avg_u": 1.5,
                    "correction_bolus_count": 20, "correction_success_rate": 60.0},
    "hypo_count": 5, "hypo_nocturnal": 3,
    "basal_nocturnal": {"has_basal": True, "noc_tbr": 6.0, "med_hour": 21,
                        "units_per_day": 14, "spread_h": 4},
    "hypo_hours": [(1, 20.0), (12, 15.0)],
}


def _karta(vzorce, zacatek: str) -> dict:
    return next(p for p in vzorce if p["title"].startswith(zacatek))


def test_male_korekce_bez_tvrzeni_o_datech_s_definici_2026_10_06():
    k = _karta(_vzorce(ADV_VZORCE), "Časté malé korekce")
    assert "ne o chybu v datech" not in k["text"]
    assert "nezaznamenaná jídla" not in k["text"]
    assert k["text"].endswith(" Úspěšnost korekcí je 60 % (konec v 3,9–10,0 mmol/L "
                              "za 30 min – 3 h po korekci).")


def test_nocni_hypo_bez_hlavne_2026_10_06():
    k = _karta(_vzorce(ADV_VZORCE), "Hypoglykémie v noci")
    assert k["title"] == "Hypoglykémie v noci: 3 z 5"
    assert "hlavně" not in k["title"] + k["text"]


def test_bazal_cas_kolisa_a_bez_davky_2026_10_06():
    k = _karta(_vzorce(ADV_VZORCE), "Bazál a noční")
    assert "Čas aplikace bazálu kolísá ±4 h." in k["text"]
    assert "zvyšuje riziko" not in k["text"]
    assert k["text"].endswith("<b>Noční hypoglykémie probrat s lékařem.</b>")
    assert "dávka bazálu" not in k["text"] and "neupravuj" not in k["text"]


def test_hypo_hodiny_bez_typicky_2026_10_06():
    k = _karta(_vzorce(ADV_VZORCE), "Ostrá hypo okna")
    assert "typicky" not in k["text"]
    assert "1:00 (20%), 12:00 (15%)" in k["text"]


def test_vzorce_anglicky_2026_10_06():
    v = _vzorce(ADV_VZORCE, "en")
    texty = " ".join(p["title"] + " " + p["text"] for p in v)
    assert _czech_hits(texty) == [], _czech_hits(texty)
    for en_txt in ("Overnight hypoglycaemia: 3 of 5",
                   "(end value within 3.9–10.0 mmol/L 30 min – 3 h after the correction)",
                   "Basal administration time varies by ±4 h.",
                   "Discuss overnight hypoglycaemia with the clinician."):
        assert en_txt in texty, en_txt
    for stare in ("mainly overnight", "not a data error", "increase overnight variability",
                  "typically night", "adjust the dose"):
        assert stare not in texty, stare


def _heatmapa_mimo() -> dict:
    grid = [{"weekday": wd, "hour": h, "avg_cgm": 12.0 if h == 14 else 7.0,
             "sd_cgm": 1.0, "count": 10} for wd in range(7) for h in range(24)]
    return {"grid": grid}


@pytest.mark.parametrize("locale, ocekavane", [
    # RUN5-NAL-4 (3. 11. 2026): české texty `report.*` desetinnou čárkou.
    ("cs", "Průměr hodiny mimo 3,9–10,0 mmol/L: 14h (12,0 mmol/L, vysoká)"),
    ("en", "Hourly mean outside 3.9–10.0 mmol/L: 14h (12.0 mmol/L, high)"),
])
def test_heatmapa_mimo_pasmo_popis_2026_10_06(locale, ocekavane):
    token = er._report_locale_var.set(locale)
    try:
        vz = er._calc_heatmap_patterns(_heatmapa_mimo())
    finally:
        er._report_locale_var.reset(token)
    p = next(p for p in vz if p["type"] == "out_of_range")
    assert p["description"] == ocekavane
    assert "Stabilně" not in p["description"] and "Consistently" not in p["description"]
    assert p["severity"] == "medium"  # výběr a závažnost beze změny

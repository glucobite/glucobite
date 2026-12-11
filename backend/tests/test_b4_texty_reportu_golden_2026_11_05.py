"""⭐ RUN8 B4 a (5. 11. 2026) — poslední drobné texty zprávy pro lékaře + GOLDEN.

Rozhodnutí majitele 5. 11. 2026: *B4 a* — texty podle doporučení auditora
(``docs/audit-overeni-2026-10-02/KONTROLA-R-1.md`` oddíl 5, ``OPRAVY-R-1.md``):

* **R-1.3 (a)** stravovací okno: při boxu D8-6 dvě podobné věty
  („Casovani vecere probrat s lekarem." v boxu + „Pozdni jidlo a nocni
  hyperglykemii probrat s lekarem." pod ním) ⇒ jen JEDNA (ta obecná pod boxem);
* **R-1.3 (b)** záchranné sacharidy S DATY: „Postup lecby hypa probrat
  s lekarem." 2× (popis grafu i pod grafem) ⇒ jen jednou (pod grafem, s L1-19);
* **R-1.4** korelace stravovacího okna: k „Souvislost (r)" 95% interval a síla
  podle TÉHOŽ pravidla jako spánek / kroky (``korelace_z_r_n_r14``); interval
  prochází nulou ⇒ „zatím nejisté", ⛔ věta o směru ani „probrat"; jinak síla
  ve větě o směru podle intervalu (legenda reportu to tak říká), ne podle |r|;
* **R-1.5** box „Podle typu zátěže": obecná věta „aerobní sráží, anaerobní
  naopak zvedá" s L4-27 (zdroj ověřen jen abstraktem, stejná slabina jako
  smazaný box DO-10) ⇒ pryč; zůstává poctivé „Zařazení je hrubé
  zjednodušení …" (+ chybějící mezera „oboji.Slouzi").

⛔ ČÍSLA ANI VÝPOČTY SE NEMĚNÍ. Důkaz = GOLDEN: pevná syntetická data (model
sanity testu R-1.T + úpravy níž) se vyrenderovala PŘED opravou do
``tests/golden_b4_2026_11_05/*.html`` (cs + en). Test vezme render PO opravě a
ukáže, že po nahrazení PŘESNĚ vyjmenovaných textových úseků (``ZMENY``) je HTML
bajt po bajtu stejné ⇒ jinde se nezměnilo nic (čísla, barvy, grafy, pořadí
citací). Jediná nová čísla jsou meze 95% intervalu (R-1.4) — počítá je už
existující ``export_report.interval_korelace``.

⭐ 20. 11. 2026 (backend 1.56.3): zpráva česky s diakritikou ⇒ golden převeden
na diakritiku (jen písmena: kde golden = render, převzat nový render; úseky,
které B4 smazala, převedeny týmž slovníkem jako šablona) a očekávané texty
výš taky. Čísla v golden beze změny.

Bez DB.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import routers.report_html as rh
from tests import test_r1_sanity_renderu_2026_10_06 as s

GOLDEN = Path(__file__).resolve().parent / "golden_b4_2026_11_05"
LOCALES = ("cs", "en")


def _rescue(adv: dict) -> None:
    scatter = [{"amount": a, "unit_type": "kostky", "grams": None,
                "recovery_from_rescue_min": r, "nadir": 3.2}
               for a, r in ((1.0, 20), (2.0, 45), (3.0, 75))]
    adv["rescue_efficacy"] = {
        "scatter": scatter, "count": 3, "has_sufficient_data": True, "x_unit": "ks",
        "excluded_after_recovery": 0, "recovery_basis": "rescue_to_recovery",
        "slope": 10.0, "intercept": 12.0,
        "bucket_avgs": {"1 ks": 20, "2 ks": 45}}


def _zatez(adv: dict) -> None:
    adv["activity_glucose"] = {
        "available": True, "count": 3, "post_min": 360, "late_from_min": 240,
        "late_min": 720, "hypo_threshold": 3.9, "low_confidence_count": 0,
        "hypo_during_count": 0, "hypo_after_count": 0, "hypo_late_count": 1,
        "hypo_late_nocturnal_count": 1, "late_evaluable_count": 3,
        "during_evaluable_count": 3,
        "by_load": {"aerobic": {"label": "aerobni", "n": 2, "hypo_during": 0,
                                "hypo_after": 0, "hypo_late": 1},
                    "anaerobic": {"label": "anaerobni", "n": 1, "hypo_during": 0,
                                  "hypo_after": 0, "hypo_late": 0}},
        "activities": [],
    }


def _box_d86(adv: dict) -> None:
    adv["eating_window"].update(late_eating_days=4, late_meal_night_hyper_pct_d86=75.0)


def _ew_r(r: float, n: int = 14):
    def _u(adv: dict) -> None:
        adv["eating_window"].update(night_cgm_correlation_r=r, night_cgm_correlation_n=n)
    return _u


#: scénář → úpravy modelu sanity testu (nastavení „standard")
SCENARE = {
    # box D8-6 + nejistá korelace (r 0,55 při 14 dnech ⇒ interval přes nulu)
    "box_d86_r055": (_box_d86, _ew_r(0.55), _rescue, _zatez),
    # bez boxu, korelace mimo nulu (r 0,85 / 14 dní) ⇒ věta o směru zůstává
    "r085": (_ew_r(0.85),),
    # záporná zřetelná souvislost (r −0,8 / 20 dní)
    "r_minus080": (_ew_r(-0.80, 20), _rescue),
    # výchozí model (r 0,05) — „bez souvislosti"
    "vychozi": (),
}


#: pevné „teď" (razítko „Vygenerovano" a „Dnes … neni zahrnuto") ⇒ golden nezávisí na dni běhu
_TED = datetime(2026, 10, 6, 9, 30, tzinfo=ZoneInfo("Europe/Prague"))
#: pevná verze v patičce (golden vyrenderován pod backendem 1.54.0) ⇒ golden nezávisí na bumpu verze
_VERZE_GOLDEN = "1.54.0"


_CACHE: dict = {}


def render(scenar: str, locale: str) -> str:
    if (scenar, locale) not in _CACHE:
        _CACHE[(scenar, locale)] = _render(scenar, locale)
    return _CACHE[(scenar, locale)]


def _render(scenar: str, locale: str) -> str:
    data =s._model("standard", locale).model_copy(deep=True)
    for u in SCENARE[scenar]:
        u(data.advanced)
    puvodni = rh._report_now_local
    puvodni_verze = rh.BACKEND_VERSION
    rh._report_now_local = lambda: _TED
    # Verzovací commit 1.54.2 (5. 11. 2026): golden vznikl s „verze serveru 1.54.0“ v patičce;
    # bez pevné verze by každý bump backendu shodil golden (a G5 při nasazení), ač se text nezměnil.
    rh.BACKEND_VERSION = _VERZE_GOLDEN
    try:
        return rh._build_html(data, [], expires_str="e", remaining_str="r", snapshots=[],
                              locale=locale)
    finally:
        rh._report_now_local = puvodni
        rh.BACKEND_VERSION = puvodni_verze


def _golden(scenar: str, locale: str) -> str:
    # R8-D3 (majitel 6. 11. 2026 "Rozbalit na .html"): golden jako cisty .html (drive .html.gz,
    # verejny export ho zastavil T21) - tytez bajty, tripwire cte obsah.
    return (GOLDEN / f"{scenar}_{locale}.html").read_bytes().decode("utf-8")


# ═════════════════════════════════════════════════════════════════════════════
# Očekávané změny (jediné, které smí render PO opravě proti golden PŘED mít)
# ═════════════════════════════════════════════════════════════════════════════

_SUP = r'<sup class="cit" style="font-size:8px;color:#5C6BC0;font-weight:600">\[\d+\]</sup>'

#: (regulární výraz v golden, náhrada, jazyk) — každý se musí použít, kde má
ZMENY_TEXT = {
    "cs": [
        # R-1.3 (a) box D8-6: věta v boxu pryč (pod boxem zůstává obecná)
        ("box", re.escape(" mmol/L). Časování večeře probrat s lékařem."), " mmol/L)."),
        # R-1.3 (b) záchranné sacharidy s daty: „probrat" v popisu grafu pryč
        ("rescue", re.escape("Trendová linie ukazuje obecný vztah. Postup léčby hypa probrat s lékařem.")
         + _SUP + "</div>", "Trendová linie ukazuje obecný vztah.</div>"),
        # R-1.5 box „Podle typu zátěže": obecná věta + L4-27 pryč, mezera
        ("zatez", re.escape("Aerobní zátěž glykemii typicky <b>sráží</b> (a pokles může přijít i "
                            "hodiny po skončení), anaerobní ji naopak <b>zvedá</b>")
         + _SUP + re.escape(". &#9888; Zařazení je"), "&#9888; Zařazení je"),
        ("zatez", re.escape("může být obojí.Slouží k řazení dat."), "může být obojí. Slouží k řazení dat."),
    ],
    "en": [
        ("box", re.escape(" mmol/L). Discuss dinner timing with the clinician."), " mmol/L)."),
        ("rescue", re.escape("The trend line shows the general relationship. Discuss the "
                             "hypoglycaemia treatment approach with the clinician.")
         + _SUP + "</div>", "The trend line shows the general relationship.</div>"),
        ("zatez", re.escape("Aerobic exercise typically <b>lowers</b> glucose (and the fall may come "
                            "even hours after the end), anaerobic exercise, on the contrary, "
                            "<b>raises it</b>")
         + _SUP + re.escape(". &#9888; The classification is"), "&#9888; The classification is"),
    ],
}

_NEJISTE = {
    "cs": "Zatím nejisté &#8212; 95% interval prochází nulou nebo je blíž nule než 0,3.",
    "en": "Still uncertain &#8212; the 95% interval crosses zero or is closer to zero than 0.3.",
}
_SMER = {
    "cs": r"(?:(?:Kladná|Záporná) souvislost \([^)]*\): ve dnech s pozdějším posledním jídlem "
          r"byla noční glykemie v průměru (?:vyšší|nižší)\.|Bez zřetelné souvislosti v tomto období\.)",
    "en": r"(?:(?:Positive|Negative) association \([^)]*\): on days with a later last meal, "
          r"overnight glucose was (?:higher|lower) on average\.|No clear association in this period\.)",
}
_DNI = {"cs": "dní s daty", "en": "days with data"}


def _ma(scenar: str, co: str) -> bool:
    fn = {"box": _box_d86, "rescue": _rescue, "zatez": _zatez}[co]
    return fn in SCENARE[scenar]


def ocekavany_render(scenar: str, locale: str) -> str:
    """Golden PŘED + přesně vyjmenované textové změny ⇒ musí dát render PO."""
    from routers import export_report as er

    out = _golden(scenar, locale)
    for co, vzor, nahrada in ZMENY_TEXT[locale]:
        out, pocet = re.subn(vzor, lambda _m, n=nahrada: n, out)
        assert pocet == (1 if _ma(scenar, co) else 0), (scenar, locale, co, pocet)
    # R-1.4: interval TOUŽ funkcí jako spánek / kroky (⛔ nový výpočet)
    ew = s._model("standard", locale).model_copy(deep=True)
    for u in SCENARE[scenar]:
        u(ew.advanced)
    r = float(ew.advanced["eating_window"]["night_cgm_correlation_r"])
    n = int(ew.advanced["eating_window"]["night_cgm_correlation_n"])
    lo, hi = er.interval_korelace(r, n)
    fmt = (lambda x: f"{x:+.2f}".replace(".", ",")) if locale == "cs" else (lambda x: f"{x:+.2f}")
    stary = f"({n} {_DNI[locale]})<br>"
    assert out.count(stary) == 1, (scenar, locale)
    out = out.replace(stary, f"({n} {_DNI[locale]}) &#8212; 95% interval {fmt(lo)}; {fmt(hi)}<br>")
    sila = er.sila_korelace(lo, hi)
    if sila == "zatim_nejiste":
        out, pocet = re.subn(_SMER[locale], lambda _m: _NEJISTE[locale], out)
        assert pocet == 1, (scenar, locale, "věta o směru")
    else:
        # síla ve větě o směru jen podle intervalu (dřív podle |r|)
        nova = _SILA[locale][sila]
        out, pocet = re.subn(
            r"((?:Kladná|Záporná) souvislost|(?:Positive|Negative) association) \([^\W\d_]+\)",
            lambda m: f"{m.group(1)} ({nova})", out)
        assert pocet == 1, (scenar, locale, "síla")
    return out


_SILA = {"cs": {"slaba": "slabá", "stredni": "střední", "silna": "silná"},
         "en": {"slaba": "weak", "stredni": "moderate", "silna": "strong"}}


@pytest.mark.parametrize("locale", LOCALES)
@pytest.mark.parametrize("scenar", list(SCENARE))
def test_b4_golden_lisi_se_jen_dotcene_texty_2026_11_05(scenar, locale):
    """⭐ Hlavní důkaz B4: render PO = golden PŘED + jen vyjmenované texty
    (dnes spadne — render je ještě beze změny ⇒ ≠ očekávanému)."""
    po = render(scenar, locale)
    ocekavano = ocekavany_render(scenar, locale)
    if po != ocekavano:
        i = next(k for k, (a, b) in enumerate(zip(po, ocekavano)) if a != b)
        raise AssertionError(f"rozdíl na znaku {i}:\nPO:  {po[i-120:i+200]!r}\nMĚLO:{ocekavano[i-120:i+200]!r}")


def _cisla(markup: str) -> list[str]:
    return re.findall(r"\d+(?:[.,]\d+)?", s._txt(markup))


@pytest.mark.parametrize("locale", LOCALES)
@pytest.mark.parametrize("scenar", list(SCENARE))
def test_b4_cisla_beze_zmeny_krome_intervalu_2026_11_05(scenar, locale):
    """Druhý pohled: všechna čísla viditelného textu jsou stejná; navíc jen
    „95" a dvě meze intervalu (R-1.4), méně jen čísla zrušených citací."""
    pred, po = _cisla(_golden(scenar, locale)), _cisla(render(scenar, locale))
    from collections import Counter

    navic = Counter(po) - Counter(pred)
    chybi = Counter(pred) - Counter(po)
    # interval: „95" + dvě meze (+ u „zatím nejisté" věta s „95" a „0,3")
    assert sum(navic.values()) in (3, 5), navic
    # zrušené jen čísla citací [n] (L1-19 v popisu grafu, L4-27 v boxu zátěže)
    zruseno_cit = sum(1 for co in ("rescue", "zatez") if _ma(scenar, co))
    assert sum(chybi.values()) <= zruseno_cit + 3, chybi  # + „0,3"/„70" věty „bez souvislosti" nic nemá


@pytest.mark.parametrize("locale", LOCALES)
def test_b4_stravovaci_okno_jedna_veta_probrat_pri_boxu_2026_11_05(locale):
    usek = s._fold(s._txt(s._podsekce(render("box_d86_r055", locale), 'id="ewChart"')))
    vzor = r"probrat s lekarem|discuss[^.]{0,80}clinician"
    assert len(re.findall(vzor, usek, re.I)) == 1, usek


@pytest.mark.parametrize("locale", LOCALES)
def test_b4_zachranne_sacharidy_probrat_jednou_2026_11_05(locale):
    t = s._fold(s._txt(render("r_minus080", locale)))
    vzor = ("Postup lecby hypa probrat s lekarem" if locale == "cs"
            else "Discuss the hypoglycaemia treatment approach with the clinician")
    assert t.count(vzor) == 1, t.count(vzor)


@pytest.mark.parametrize("locale", LOCALES)
def test_b4_box_typ_zateze_bez_obecne_vety_2026_11_05(locale):
    html = render("box_d86_r055", locale)
    assert "anaerobní ji naopak" not in html and "on the contrary" not in html
    assert ("Zařazení je <b>hrubé zjednodušení</b>" in html if locale == "cs"
            else "The classification is" in html)
    assert "obojí.Slouží" not in html

"""⭐ B19.7 (2. 10. 2026, nový požadavek majitele): číslované zdroje v reportu.

Majitel (kolo 20): „Na konci reportu může být ‚Zdroje' — studie, o které se
report opírá a podle kterých metriky počítá, aby to bylo dohledatelné i tehdy,
když má někdo jen report. A v reportu malá čísla jako citace v knížkách."

Jak to funguje
--------------
* :data:`ZDROJE` — JEDINÝ registr citací v kódu: klíč → úplná citace.
  ⛔ Položky jsou VÝHRADNĚ z ``docs/audit-medicinsky-2026-10/ZDROJE.md``
  (ověřené v auditu; test ``test_report_zdroje_b19_2026_10_02.py`` hlídá, že
  každý klíč v ZDROJE.md existuje). Nic se nedoplňuje z hlavy — co tam není,
  se necituje (např. CONGA / McDonnell 2005 ⇒ bez citace).
* Šablona volá :func:`cit` (``cit("L4-01")`` nebo ``cit("L4-01", "L4-20")``)
  ⇒ vrátí ZNAČKU. Čísla se přidělí až nad hotovým dokumentem
  (:func:`ocisluj`) — v pořadí PRVNÍHO VÝSKYTU v dokumentu, ne v pořadí,
  v jakém šablona proměnné počítá (report se skládá z předpočítaných kusů).
* :func:`ocisluj` nahradí značky horními indexy ``[n]`` a značku oddílu
  :data:`ODDIL_ZNACKA` oddílem „Zdroje" se SEZNAMEM JEN CITOVANÝCH položek
  ve stejném pořadí. Žádná citace ⇒ oddíl se nevypíše.
* Citace jsou anglicky (originální názvy článků) ⇒ stejné pro cs i en report;
  nadpis oddílu se překládá přes ``locales`` (``report.b19.*``).
* Vlastní metriky GlucoBite (Wellness Score…) nemají citaci, ale štítek
  :data:`INTERNI_STITEK` („interní ukazatel GlucoBite — bez literární opory").

⛔ Modul nic nepočítá — jen text. Výpočet dávky, IOB ani alarmy se ho netýkají.
"""
from __future__ import annotations

import html as _html
import re

#: Klíč → úplná citace (autoři, název, časopis, rok;ročník(číslo):strany, DOI
#: nebo URL). Text převzat 1:1 z ZDROJE.md (jen bez Markdownu).
ZDROJE: dict[str, str] = {
    # ⭐ D6-6 (5. 10. 2026, rozhodnutí majitele 2): ADA 2026 sekce 9 — celková
    # denní dávka 0,4–1,0 U/kg/den a bazál 30–50 % TDD. Text podle zadání D6-6
    # (sekce 9 z položky L1-18 v ZDROJE.md). Sekce 6 téhož dokumentu = L4-20.
    "L1-18": (
        "American Diabetes Association Professional Practice Committee. Standards of "
        "Care in Diabetes—2026. Section 9, Pharmacologic Approaches. Diabetes Care. "
        "2026;49(Suppl 1):S183-S215. doi:10.2337/dc26-S009"
    ),
    # ⭐ D6-6: konsenzus ADA/EASD (Holt 2021) — pravidlo 15-15 (15 g, kontrola
    # a opakování po 15 min). V ZDROJE.md je tentýž článek i jako L2-45 ⇒ v
    # registru JEN L1-19 (oddíl „Zdroje" ho tak vypíše jednou).
    "L1-19": (
        "Holt RIG, DeVries JH, Hess-Fischl A, et al. The management of type 1 diabetes "
        "in adults. A consensus report by the American Diabetes Association (ADA) and "
        "the European Association for the Study of Diabetes (EASD). Diabetologia. "
        "2021;64(12):2609-2652. doi:10.1007/s00125-021-05568-3"
    ),
    "L4-01": (
        "Battelino T, Danne T, Bergenstal RM, et al. Clinical Targets for Continuous "
        "Glucose Monitoring Data Interpretation: Recommendations From the International "
        "Consensus on Time in Range. Diabetes Care. 2019;42(8):1593-1603. "
        "doi:10.2337/dci19-0028"
    ),
    "L4-02": (
        "Danne T, Nimri R, Battelino T, et al. International Consensus on Use of "
        "Continuous Glucose Monitoring. Diabetes Care. 2017;40(12):1631-1640. "
        "doi:10.2337/dc17-1600"
    ),
    "L4-03": (
        "Battelino T, Alexander CM, Amiel SA, et al. Continuous glucose monitoring and "
        "metrics for clinical trials: an international consensus statement. Lancet "
        "Diabetes Endocrinol. 2023;11(1):42-57. doi:10.1016/S2213-8587(22)00319-9"
    ),
    "L4-04": (
        "Bergenstal RM, Beck RW, Close KL, et al. Glucose Management Indicator (GMI): "
        "A New Term for Estimating A1C From Continuous Glucose Monitoring. Diabetes Care. "
        "2018;41(11):2275-2280. doi:10.2337/dc18-1581"
    ),
    "L4-06": (
        "Klonoff DC, Wang J, Rodbard D, et al. A Glycemia Risk Index (GRI) of "
        "Hypoglycemia and Hyperglycemia for Continuous Glucose Monitoring Validated by "
        "Clinician Ratings. J Diabetes Sci Technol. 2023;17(5):1226-1242. "
        "doi:10.1177/19322968221085273"
    ),
    "L4-08": (
        "Monnier L, Colette C, Wojtusciszyn A, et al. Toward Defining the Threshold "
        "Between Low and High Glucose Variability in Diabetes. Diabetes Care. "
        "2017;40(7):832-838. doi:10.2337/dc16-1769"
    ),
    "L4-09": (
        "Kovatchev BP, Cox DJ, Gonder-Frederick LA, Clarke W. Symmetrization of the "
        "blood glucose measurement scale and its applications. Diabetes Care. "
        "1997;20(11):1655-1658. doi:10.2337/diacare.20.11.1655"
    ),
    "L4-10": (
        "Kovatchev BP, Cox DJ, Gonder-Frederick LA, et al. Assessment of risk for severe "
        "hypoglycemia among adults with IDDM: validation of the low blood glucose index. "
        "Diabetes Care. 1998;21(11):1870-1875. doi:10.2337/diacare.21.11.1870"
    ),
    "L4-11": (
        "Kovatchev BP, Otto E, Cox D, Gonder-Frederick L, Clarke W. Evaluation of a new "
        "measure of blood glucose variability in diabetes. Diabetes Care. "
        "2006;29(11):2433-2438. doi:10.2337/dc06-1085"
    ),
    "L4-14": (
        "Molnar GD, Taylor WF, Ho MM. Day-to-day variation of continuously monitored "
        "glycaemia: a further measure of diabetic instability. Diabetologia. "
        "1972;8(5):342-348. doi:10.1007/BF01218495"
    ),
    "L4-15": (
        "Wojcicki JM. \"J\"-index. A new proposition of the assessment of current glucose "
        "control in diabetic patients. Horm Metab Res. 1995;27(1):41-42. "
        "doi:10.1055/s-2007-979906"
    ),
    "L4-16": (
        "Bergenstal RM, Ahmann AJ, Bailey T, et al. Recommendations for standardizing "
        "glucose reporting and analysis to optimize clinical decision making in "
        "diabetes: the Ambulatory Glucose Profile. J Diabetes Sci Technol. "
        "2013;7(2):562-578. doi:10.1177/193229681300700234"
    ),
    "L4-17": (
        "Johnson ML, Martens TW, Criego AB, et al. Utilizing the Ambulatory Glucose "
        "Profile to Standardize and Implement Continuous Glucose Monitoring in Clinical "
        "Practice. Diabetes Technol Ther. 2019;21(S2):S217-S225. doi:10.1089/dia.2019.0034"
    ),
    "L4-19": (
        "Riddlesworth TD, Beck RW, Gal RL, et al. Optimal Sampling Duration for "
        "Continuous Glucose Monitoring to Determine Long-Term Glycemic Control. Diabetes "
        "Technol Ther. 2018;20(4):314-316. doi:10.1089/dia.2017.0455"
    ),
    "L4-20": (
        "American Diabetes Association Professional Practice Committee. 6. Glycemic "
        "Goals, Hypoglycemia, and Hyperglycemic Crises: Standards of Care in "
        "Diabetes-2026. Diabetes Care. 2026;49(Suppl 1):S132-S149. doi:10.2337/dc26-S006"
    ),
    "L4-21": (
        "American Diabetes Association Professional Practice Committee. 13. Older "
        "Adults: Standards of Care in Diabetes-2026. Diabetes Care. "
        "2026;49(Suppl 1):S277-S296. doi:10.2337/dc26-S013"
    ),
    "L4-23": (
        "International Hypoglycaemia Study Group. Glucose Concentrations of Less Than "
        "3.0 mmol/L (54 mg/dL) Should Be Reported in Clinical Trials: A Joint Position "
        "Statement of the American Diabetes Association and the European Association "
        "for the Study of Diabetes. Diabetes Care. 2017;40(1):155-157. "
        "doi:10.2337/dc16-2215"
    ),
    # ⭐ D3-2 (4. 10. 2026): konsenzus k pohybu u T1D — 1:1 ze `ZDROJE.md`.
    # ⛔ Konkrétní čísla z plného textu (24–72 h, „exercise window") NEOVĚŘENA
    # (paywall) ⇒ report jen obecnou větou o literatuře.
    "L4-27": (
        "Riddell MC, Gallen IW, Smart CE, et al. Exercise management in type 1 "
        "diabetes: a consensus statement. Lancet Diabetes Endocrinol. "
        "2017;5(5):377-390. doi:10.1016/S2213-8587(17)30014-1"
    ),
    # ⭐ D2-4 (3. 10. 2026): přehled ke spánku a citlivosti na inzulin — 1:1 ze
    # `ZDROJE.md` (ověřil auditor 3. 10.; strany neověřeny ⇒ neuvedeny).
    "L4-42": (
        "Spiegel K, Knutson K, Leproult R, Tasali E, Van Cauter E. Sleep loss: a novel "
        "risk factor for insulin resistance and Type 2 diabetes. J Appl Physiol. "
        "2005;99(5). doi:10.1152/japplphysiol.00660.2005"
    ),
    "LX3-04": (
        "Camerlingo N, Vettoretti M, Sparacino G, Facchinetti A, Mader JK, Choudhary P, "
        "Del Favero S. Design of clinical trials to assess diabetes treatment: Minimum "
        "duration of CGM data to estimate time-in-ranges with the desired precision. "
        "Diabetes Obes Metab. 2021;23(11):2446-2454. doi:10.1111/dom.14483"
    ),
    # ⭐ NOC-REP-09 (noc 3. 10. 2026): `ZDROJE.md` má název zkrácený („…") —
    # přebírá se PŘESNĚ (⛔ nedomýšlet zbytek), aby nevypadal jako úplný.
    "LX3-05": (
        "Camerlingo N, et al. Choosing the duration of continuous glucose monitoring "
        "for reliable assessment of time in range… Diabet Med. 2022;39(5):e14758. "
        "doi:10.1111/dme.14758"
    ),
    # ⭐ D8-1 (6. 10. 2026, T-31): zdroje pro věty reportu D8 — 1:1 ze `ZDROJE.md`
    # (jen bez Markdownu, ve stejném tvaru jako položky výše). ⛔ Nic nedomýšlet.
    # L2-23 = tentýž článek jako L6-17 (v registru jen L2-23).
    "L2-23": (
        "Walsh J, Roberts R, Heinemann L. Confusion Regarding Duration of Insulin "
        "Action: A Potential Source for Major Insulin Dose Errors by Bolus Calculators. "
        "J Diabetes Sci Technol. 2014;8(1):170-178. doi:10.1177/1932296813514319"
    ),
    # L2-35 (podle D8-4): kód GlucoBite `iob_service._iob_fraction_biexp` = vzorec
    # oref0 (ověřeno 6. 10. 2026). Bez DOI ⇒ URL; české „zdrojový kód / větev
    # master, staženo 27. 9. 2026" přeloženo (citace je stejná pro cs i en report).
    # = tentýž zdroj jako L6-28 (v registru jen L2-35).
    "L2-35": (
        "OpenAPS oref0. Source code lib/iob/calculate.js, lib/iob/total.js, "
        "lib/iob/history.js. https://github.com/openaps/oref0 (master branch, "
        "accessed 27 Sep 2026)"
    ),
    # L3-04 a L3-44 jsou v `ZDROJE.md` v tabulce ⇒ text z řádku tabulky. Název
    # L3-04 je v `ZDROJE.md` zkrácený („…") ⇒ přebírá se PŘESNĚ (vzor LX3-05).
    "L3-04": (
        "Bell KJ, Smart CE, Steil GM, Brand-Miller JC, King B, Wolpert HA. Impact of "
        "fat, protein, and glycemic index on postprandial glucose control in type 1 "
        "diabetes… Diabetes Care. 2015;38(6):1008-1015. doi:10.2337/dc15-0100"
    ),
    # L3-44 = tentýž článek jako L4-25 (v registru jen L3-44).
    "L3-44": (
        "de Bock M, Codner E, Craig ME, et al. ISPAD Clinical Practice Consensus "
        "Guidelines 2022: Glycemic targets and glucose monitoring for children, "
        "adolescents, and young people with diabetes. Pediatr Diabetes. "
        "2022;23(8):1270-1276. doi:10.1111/pedi.13455"
    ),
    # L4-07 je webová stránka bez DOI a bez data přístupu ⇒ jen URL (nic nedomýšlet).
    "L4-07": (
        "Diabetes Technology Society. Glycemia Risk Index. "
        "https://www.diabetestechnology.org/gri/"
    ),
    # L4-22b má v `ZDROJE.md` název zkrácený („ADA PPC… Well-being…") — plný
    # název téhož dokumentu je v `ZDROJE.md` u L3-46; DOI z „Identifikátory" L4-22b.
    "L4-22b": (
        "American Diabetes Association Professional Practice Committee. 5. "
        "Facilitating Positive Health Behaviors and Well-being to Improve Health "
        "Outcomes: Standards of Care in Diabetes—2026. Diabetes Care. "
        "2026;49(Suppl 1):S89-S131. doi:10.2337/dc26-S005"
    ),
    "L5-46": (
        "Graveling AJ, Frier BM. The risks of nocturnal hypoglycaemia in "
        "insulin-treated diabetes. Diabetes Res Clin Pract. 2017;133:30-39. "
        "doi:10.1016/j.diabres.2017.08.012"
    ),
    # LX5-01 až LX5-04: PŘESNĚ řádek „Citace pro registr" ze
    # `ZDROJE-DOPLNEK-D8.md` (= oddíl LX5 v `ZDROJE.md`). Webové stránky bez DOI.
    "LX5-01": (
        "American Diabetes Association. Check Your Blood Glucose. diabetes.org. "
        "https://diabetes.org/living-with-diabetes/treatment-care/checking-your-blood-sugar "
        "(accessed 6 Oct 2026)"
    ),
    "LX5-02": (
        "American Diabetes Association. Treating Hypertension in People with Diabetes "
        "(based on Standards of Care in Diabetes—2026). professional.diabetes.org, "
        "March 2026. "
        "https://professional.diabetes.org/sites/dpro/files/2026-04/treatinghypertension_hcp-march2026.pdf"
    ),
    "LX5-03": (
        "World Health Organization. Global Health Observatory: Body mass index (BMI). "
        "https://www.who.int/data/gho/data/themes/topics/topic-details/GHO/body-mass-index "
        "(accessed 6 Oct 2026)"
    ),
    "LX5-04": (
        "American Academy of Sleep Medicine. Adult Sleep Duration Health Advisory. "
        "https://aasm.org/advocacy/position-statements/adult-sleep-duration-health-advisory/ "
        "(accessed 6 Oct 2026)"
    ),
}

#: Značka citace v rozpracovaném dokumentu (⟦CIT:L4-01;L4-20⟧). Znaky ⟦ ⟧
#: v šabloně jinak nejsou ⇒ nemůžou se splést s textem; český katalog
#: překladů je neobsahuje ⇒ anglická lokalizace je nepřepíše.
_ZNACKA_RE = re.compile("⟦CIT:([A-Za-z0-9;\\-]+)⟧")
#: Místo, kam :func:`ocisluj` vloží oddíl „Zdroje" (jen jednou).
ODDIL_ZNACKA = "⟦ZDROJE⟧"

#: Štítek vlastních metrik GlucoBite (runbook B19.7, navazuje na T11).
#: cs = PŘESNÝ text v šabloně (překlad ``report.b19.interni_ukazatel``).
INTERNI_STITEK = (
    '<span style="font-size:9px;background:#ECEFF1;color:#455A64;padding:1px 6px;'
    'border-radius:10px;font-weight:600">interní ukazatel GlucoBite &#8212; '
    'bez literární opory</span>'
)


def cit(*klice: str) -> str:
    """Značka citace pro šablonu. Neznámý klíč ⇒ ``KeyError`` (hned při renderu
    i v testu — ⛔ nikdy tichá citace bez položky v oddílu „Zdroje")."""
    if not klice:
        raise ValueError("cit() potřebuje aspoň jeden klíč")
    for k in klice:
        if k not in ZDROJE:
            raise KeyError(f"Neznámý zdroj {k!r} — přidat jen z ZDROJE.md")
    return "⟦CIT:" + ";".join(klice) + "⟧"


def _sup(cisla: list[int]) -> str:
    return ('<sup class="cit" style="font-size:8px;color:#5C6BC0;font-weight:600">['
            + ",".join(str(c) for c in cisla) + "]</sup>")


def ocisluj(markup: str, *, nadpis: str, uvod: str) -> tuple[str, list[str]]:
    """Přidělí čísla citacím v pořadí prvního výskytu a vloží oddíl „Zdroje".

    ``nadpis`` / ``uvod`` = české texty oddílu (šablona je předá, ať je
    překlad v ``locales`` jako u všeho ostatního). Vrací ``(html, poradi)``,
    kde ``poradi`` je seznam klíčů v pořadí čísel 1..n (pro testy).
    Bez jediné citace ⇒ značka oddílu zmizí a oddíl se nevypíše.
    """
    poradi: list[str] = []
    cislo: dict[str, int] = {}

    def _nahrad(m: re.Match) -> str:
        cisla = []
        for k in m.group(1).split(";"):
            if k not in cislo:
                poradi.append(k)
                cislo[k] = len(poradi)
            if cislo[k] not in cisla:
                cisla.append(cislo[k])
        return _sup(sorted(cisla))

    out = _ZNACKA_RE.sub(_nahrad, markup)
    if poradi:
        polozky = "".join(
            f'<li style="margin-bottom:3px"><b>[{i}]</b> {_html.escape(ZDROJE[k], quote=False)}</li>'
            for i, k in enumerate(poradi, start=1)
        )
        oddil = (
            '<div class="sec" id="zdroje"><div class="st">&#128218; ' + nadpis + '</div>'
            '<div class="se">' + uvod + '</div>'
            '<ol style="list-style:none;padding-left:0;font-size:10px;color:#444;line-height:1.5">'
            + polozky + '</ol></div>'
        )
    else:
        oddil = ""
    out = out.replace(ODDIL_ZNACKA, oddil, 1).replace(ODDIL_ZNACKA, "")
    return out, poradi

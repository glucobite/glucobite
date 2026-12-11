"""⭐ B19 (2. 10. 2026, runbook B19, M-112–M-115, M-134–M-136): report
a Statistiky — GMI / CV / TITR / průměr bez nedoložených hodnocení, rizikové
indexy bez kategorií, cíl 65+ vysvětlený, číslované zdroje + oddíl „Zdroje".

Každý test „dnes spadne → po opravě projde" (modelové situace z runbooku):
  * B19.1 GMI 6,8 % ⇒ dřív karta zelená „Cil < 7 %", exec „Nad cilem"
    oranžově; nově jedna neutrální věta. Méně než 10 dní s ≥ 70 % dat ⇒ „—".
  * B19.2 CV jeden štítek (≤ 36 % stabilní), průměr bez „≤ 8,6" a „6–8".
  * B19.3 TITR bez „Cil ≥ 50 % dle Battelino 2023" a bez barvy.
  * B19.4 LBGI / HBGI / ADRR / MODD / CONGA bez „nízké / střední / vysoké".
  * B19.5 senior: vysvětlení „rozhodnutí provozovatele appky" [L4-21],
    u čísla „(65+)", ⛔ žádné „(ADA Standards 2025)".
  * B19.7 čísla citací souvislá od 1 v pořadí výskytu, oddíl „Zdroje" jen
    s citovanými položkami, jen klíče z ZDROJE.md.
Bez DB (čisté funkce + `_build_html`).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from locales import cs, en
from routers import export_report as er
import routers.report_html as rh
from services import glucose_stats as gs
from services import report_zdroje as rz
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

UTC = timezone.utc
_BACKEND = Path(__file__).resolve().parents[1]
_ZDROJE_MD = _BACKEND.parent / "docs" / "audit-medicinsky-2026-10" / "ZDROJE.md"


def _data(*, days_with_data=None, gmi=6.8, gmi_mmol=51.0, cv=31.0, titr=48.0,
          senior: bool = False, adv_extra: dict | None = None, tbr1: float = 3.0):
    now = datetime.now(UTC)
    up = {"target_low": 3.9, "target_high": 10.0}
    if senior:
        up["age_group"] = "senior"
    adv = {"user_profile": up, "tir_std_pct": 75.0}
    adv.update(adv_extra or {})
    return er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=75.0, tbr1_percent=tbr1, tar1_percent=22.0,
            below_target_percent=tbr1, total_readings=4032, avg_glucose=8.0,
            sd_glucose=2.5, cv_percent=cv, sensor_active_percent=95.0,
            gmi_percent=gmi, gmi_mmolmol=gmi_mmol, titr_percent=titr),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(days_with_data=days_with_data),
        advanced=adv,
    )


def _render(data, locale: str = "cs") -> str:
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _cgm_tabulka(h: str) -> str:
    i = h.index("CGM Statistiky")
    return h[i:h.index("</tbody></table>", i)]


def _exec_karta(h: str, nazev: str) -> str:
    i = h.index(f'letter-spacing:.5px">{nazev}</div>')
    return h[i:h.index("</div></div>", i)]


def _klicova_karta(h: str, nazev: str) -> str:
    i = h.index(f'<div class="ml">{nazev}</div>')
    return h[i:h.index('<div class="mc', i)]


_INDEXY = {"modd": 1.5, "lbgi": 1.2, "hbgi": 6.0, "adrr": 25.0, "adrr_n_days": 14,
           "conga": {"conga_1": 1.1, "conga_2": 1.6, "conga_4": 2.6}}


def _indexy(h: str) -> str:
    i = h.index("Pokročilé CGM metriky")
    return h[i:h.index("</tbody></table>", i)]


# ═════════════════════════════════════════════════════════════════════════════
# B19.1 — GMI bez hodnocení, až od dostatku dat, stejné zaokrouhlení
# ═════════════════════════════════════════════════════════════════════════════

def test_b19_1_gmi_bez_hodnoceni_a_barvy_2026_10_02():
    """Dnes spadne: exec „&#9888; Nad cilem" oranžově, karta „Cil: < 7.0%",
    tabulka „<= 7.0%" a „Vyborne / Dobre / Prijatelne"."""
    h = _render(_data(days_with_data=14, gmi=6.8, gmi_mmol=51.0))
    k = _exec_karta(h, "GMI")
    assert "Nad cílem" not in k and "Splňuje" not in k and "Cíl" not in k
    assert "#F57F17" not in k and "#2E7D32" not in k and "#C62828" not in k
    assert "6,8%" in k
    karta = _klicova_karta(h, "GMI (odh. HbA1c)")
    assert "Cíl: < 7.0%" not in karta and "Výborně" not in karta
    # 🟡 R2-d (7. 10. 2026, T-35): report vyká („porovnejte")
    assert ("GMI 6,8 % (51 mmol/mol) &#8212; odhad HbA1c z CGM; porovnejte s cílem "
            "HbA1c od lékaře.") in karta
    assert "porovnej s" not in h
    t = _cgm_tabulka(h)
    assert "<td>GMI (odh. HbA1c)</td><td>6,8% / 51 mmol/mol</td><td>&#8212; (bez cíle)</td>" in t
    assert "Výborně: &lt;6,5%" not in h and "&lt;= 7.0%" not in t and "<= 7.0%" not in t
    # poznámka „vyborna kompenzace" z GMI pryč
    assert "— výborná kompenzace" not in h


def test_b19_1_gmi_10_az_13_dni_orientacni_2026_10_02():
    h = _render(_data(days_with_data=12))
    assert "orientační (méně než 14 dní)" in _exec_karta(h, "GMI")
    assert "Orientační (méně než 14 dní s &#8805;70&#160;% dat)." in _cgm_tabulka(h)
    assert "6,8% / 51 mmol/mol" in _cgm_tabulka(h)


def test_b19_1_gmi_pod_10_dni_pomlcka_s_vysvetlenim_2026_10_02():
    """Dnes spadne: GMI se ukázal i z 5 dní (DK11: ⛔ tichá nula ani tiché číslo)."""
    h = _render(_data(days_with_data=5))
    k = _exec_karta(h, "GMI")
    assert "6.8%" not in k and "&#8212;" in k
    assert "nedostatek dat (méně než 10 dní)" in k
    t = _cgm_tabulka(h)
    assert "<td>GMI (odh. HbA1c)</td><td>&#8212;</td>" in t
    assert ("GMI se nepočítá: jen 5 dní s &#8805;70&#160;% dat (potřeba aspoň 10; "
            "plný odhad od 14 dní).") in t


def test_b19_1_gmi_stav_hranice_2026_10_02():
    assert gs.gmi_stav(None) == "ok"       # data bez B21.2 ⇒ beze změny
    assert gs.gmi_stav(14) == "ok"
    assert gs.gmi_stav(30) == "ok"
    assert gs.gmi_stav(13) == "orientacni"
    assert gs.gmi_stav(10) == "orientacni"
    assert gs.gmi_stav(9) == "malo_dat"
    assert gs.gmi_stav(0) == "malo_dat"


def test_b19_1_mmolmol_ze_zaokrouhleneho_gmi_2026_10_02():
    """Dnes spadne (`/cgm-stats`): mmol/mol z NEzaokrouhleného % ⇒ GMI 6,86 %
    dalo 51 mmol/mol, report (z 6,9 %) 52."""
    mean = (6.86 - 3.31) / 0.02392 / gs.MGDL_PER_MMOL
    assert round(gs.gmi_percent(mean), 2) == pytest.approx(6.86, abs=0.005)
    assert round(gs.gmi_percent_to_mmolmol(gs.gmi_percent(mean))) == 51  # dřív appka
    pct, mmol = gs.gmi_zaokrouhlene(mean)
    assert pct == 6.9
    assert mmol == 52.0 == round(gs.gmi_percent_to_mmolmol(6.9), 0)  # = report


def test_b19_1_cgm_stats_pocita_mmol_ze_zaokrouhleneho_2026_10_02():
    """Strážní test zdrojáku: `/cgm-stats` bere GMI ze `gs.gmi_zaokrouhlene`
    a posílá `titr_percent`, `days_with_data`, `gmi_stav` (přídavná pole)."""
    src = (_BACKEND / "routers" / "statistics.py").read_text(encoding="utf-8")
    assert "gs.gmi_zaokrouhlene(avg)" in src
    assert "gmi_mmol = gs.gmi_percent_to_mmolmol(gmi_pct)" not in src
    from routers.statistics import CGMStatsResponse
    pole = CGMStatsResponse.model_fields
    for k in ("titr_percent", "days_with_data", "gmi_stav"):
        assert k in pole and not pole[k].is_required()


def _ctení(od: datetime, dni: float, krok_min: int = 5):
    n = int(dni * 24 * 60 / krok_min)
    return [od + timedelta(minutes=krok_min * i) for i in range(n)]


def test_b19_1_dny_s_daty_okna_2026_10_02():
    do = datetime(2026, 10, 2, 12, 0, tzinfo=UTC)
    od = do - timedelta(days=14)
    # 14 plných dní po 5 min ⇒ 14
    assert gs.dny_s_daty_okna(_ctení(od, 14), od, do) == 14
    # jen posledních 10 dní ⇒ 10
    assert gs.dny_s_daty_okna(_ctení(do - timedelta(days=10), 10), od, do) == 10
    # 14 dní, ale každý den jen 12 h dat (50 %) ⇒ 0
    casy = []
    for d in range(14):
        casy += _ctení(od + timedelta(days=d), 0.5)
    assert gs.dny_s_daty_okna(casy, od, do) == 0
    assert gs.dny_s_daty_okna([], od, do) == 0


# ═════════════════════════════════════════════════════════════════════════════
# B19.2 — CV jeden štítek, průměr bez cíle
# ═════════════════════════════════════════════════════════════════════════════

def test_b19_2_cv_jeden_stitek_2026_10_02():
    """Dnes spadne: CV 34,5 % ⇒ exec „&#9888; Zvysena" (mez 33), karta
    „Stabilni (mez 36 %)" — dvě nálepky v jednom dokumentu."""
    h = _render(_data(days_with_data=14, cv=34.5))
    assert "Stabilní (&le;36 %)" in _exec_karta(h, "CV")
    assert "Stabilní (&le;36 %)" in _klicova_karta(h, "Variabilita (CV)")
    assert "Zvýšená" not in _exec_karta(h, "CV")
    assert "mez 33" not in h
    h2 = _render(_data(days_with_data=14, cv=40.0))
    assert "Vyšší kolísání (&gt;36 %)" in _exec_karta(h2, "CV")
    assert "Nestabilní" not in _exec_karta(h2, "CV")
    t = _cgm_tabulka(h2)
    # 🟡 D8-2 (6. 10. 2026, S5-133 / T-10): „Pod 33 % = velmi stabilni (jen
    # poznamka, bez hodnoceni)." → „Poznamka konsenzu: < 33 %" + cit L4-01;
    # poznámka (bez barvy, bez štítku) zůstává.
    assert "Pod 33 % = velmi stabilní" not in t
    assert re.search(r"Poznámka konsenzu: &lt;33&#160;%<sup class=\"cit\"[^>]*>\[\d+\]</sup>\.", t)
    assert "vyborne" not in t and "prijatelne" not in t


def test_b19_2_prumer_bez_cile_a_bez_5_min_2026_10_02():
    """Dnes spadne: „<= 8.6", „Optimum DM1/DM2: 6,0-8,0", „kazdych 5 min"."""
    h = _render(_data(days_with_data=14))
    t = _cgm_tabulka(h)
    assert "<td>Průměr</td><td>8,0 mmol/L</td><td>&#8212; (bez uznávaného cíle)</td>" in t
    assert "8.6" not in t
    karta = _klicova_karta(h, "Průměrná glykem.")
    assert "každých 5 min" not in karta and "Optimum" not in karta
    assert "bez uznávaného cíle" in karta
    assert "Optimum DM1/DM2" not in h


# ═════════════════════════════════════════════════════════════════════════════
# B19.3 — TITR bez hodnocení
# ═════════════════════════════════════════════════════════════════════════════

def test_b19_3_titr_bez_hodnoceni_2026_10_02():
    """Dnes spadne: „Cil >=50% dle Battelino 2023", exec „&#9888; Pod cilem"
    oranžově, karta „Cil: ≥ 50%"."""
    for titr in (48.0, 62.0):
        h = _render(_data(days_with_data=14, titr=titr))
        t = _cgm_tabulka(h)
        _titr_cz = f"{titr:.1f}".replace(".", ",")  # ⭐ BE-4 (29. 10. 2026): čárka v cs
        assert (f"<tr><td>Čas v úzkém pásmu 3,9-7,8 (TITR)</td><td>{_titr_cz}%</td>"
                "<td>&#8212; (bez cíle)</td></tr>") in t
        assert "Doplňková metrika; uznávaný klinický cíl zatím není." in t
        assert "Battelino 2023" not in h and ">= 50%" not in t
        k = _exec_karta(h, "TITR")
        assert "doplňková metrika" in k and "50" not in k.replace(_titr_cz, "")
        assert "#2E7D32" not in k and "#F57F17" not in k


# ═════════════════════════════════════════════════════════════════════════════
# B19.4 — rizikové indexy bez kategorií
# ═════════════════════════════════════════════════════════════════════════════

_KATEGORIE = ("Nízké riziko", "Střední riziko", "Vysoké riziko", "Nízká variabilita",
              "Střední variabilita", "Vysoká variabilita", "Stabilní mezi dny",
              "Mirna variabilita", "Vysoká denní variabilita", "Cíl: &lt;2,5",
              "Cíl: &lt;4,5", "Cíl: &lt;1,0", "Cíl: &lt;1,4", "Cíl: &lt;1,8",
              "Nízké: &lt;20", "McDonnell", "ATTD 2023")


def test_b19_4_indexy_bez_kategorii_2026_10_02():
    """Dnes spadne: „Nizke riziko hypo", „Stredni riziko", „Vysoka variabilita",
    barvy ADRR / CONGA, cíle CONGA < 1,8 a „Ref: McDonnell 2005"."""
    h = _render(_data(days_with_data=14, adv_extra=_INDEXY))
    t = _indexy(h)
    for k in _KATEGORIE:
        assert k not in t, k
    assert "<th>Co měří</th>" in t
    assert "Index rizika nízkých hodnot; vyšší = víc nízkých hodnot." in t
    assert "Index rizika vysokých hodnot; vyšší = víc vysokých hodnot." in t
    assert "<td><b>LBGI</b></td><td>1,20</td>" in t
    assert "<td><b>CONGA(4h)</b></td><td>2,60 mmol/L</td>" in t
    assert 'style="color:#' not in t.split("Post-hypo")[0]   # žádné barvy řádků
    assert "Jak číst CONGA" not in h


def test_b19_4_nespoctena_hodnota_je_pomlcka_2026_10_02():
    """DK11: MODD 0,0 (sentinel), ADRR bez dní, CONGA None ⇒ „—", ne 0.00."""
    adv = {"modd": 0.0, "lbgi": 1.2, "hbgi": 6.0, "adrr": 0.0, "adrr_n_days": 0,
           "conga": {"conga_1": None, "conga_2": None, "conga_4": None}}
    t = _indexy(_render(_data(days_with_data=14, adv_extra=adv)))
    assert t.count("nedostatek dat") == 5  # MODD, ADRR, 3× CONGA
    assert "<td><b>MODD</b></td><td>&#8212;" in t
    assert "<td><b>ADRR</b></td><td>&#8212;" in t
    assert "0.00" not in t


def test_b19_4_banner_lbgi_bez_kategorie_2026_10_02():
    h = _render(_data(days_with_data=14, tbr1=6.0, adv_extra=_INDEXY))
    assert "LBGI: <b>1,20</b></span>" in h
    assert "(nízké riziko)" not in h and "(střední riziko)" not in h


# ═════════════════════════════════════════════════════════════════════════════
# B19.5 — senioři: vysvětlit, ne tiše počítat
# ═════════════════════════════════════════════════════════════════════════════

def test_b19_5_senior_vysvetleni_a_65_plus_2026_10_02():
    """Dnes spadne: „(ADA Standards 2025)" u cíle < 1 % — ADA váže přísnější
    cíl na zdravotní stav, ne na věk [L4-21]; u čísla chybělo „(65+)"."""
    h = _render(_data(days_with_data=14, senior=True))
    t = _cgm_tabulka(h)
    assert ("Od 65 let používá GlucoBite přísnější cíl pro čas pod 3,9: &lt; 1 % místo "
            "&lt; 4 % (rozhodnutí provozovatele appky).") in t
    assert "zdravý senior má standardní cíl &lt; 4 %" in t
    assert ". Volba cíle patří lékaři." in t
    assert "<td>&lt;1% (65+)</td>" in t
    assert "ADA Standards 2025" not in t and "(ADA 2025)." not in t
    # citace L4-21 je v oddílu Zdroje
    assert "13. Older Adults: Standards of Care in Diabetes-2026" in h
    # ne-senior: žádné (65+)
    h2 = _render(_data(days_with_data=14))
    assert "(65+)" not in h2 and "Older Adults" not in h2


# ═════════════════════════════════════════════════════════════════════════════
# B19.7 — číslované zdroje
# ═════════════════════════════════════════════════════════════════════════════

def test_b19_7_klice_v_sablone_jsou_v_registru_2026_10_02():
    """Každý klíč, který šablona volá (`cit("…")`), je v registru."""
    src = (_BACKEND / "routers" / "report_html.py").read_text(encoding="utf-8")
    volane = set()
    for args in re.findall(r'\bcit\(([^)]*)\)', src):
        volane |= set(re.findall(r'"([A-Z0-9]+-[0-9A-Za-z]+)"', args))
    assert volane, "šablona nevolá cit()"
    assert volane <= set(rz.ZDROJE), volane - set(rz.ZDROJE)
    with pytest.raises(KeyError):
        rz.cit("L9-99")


@pytest.mark.skipif(not _ZDROJE_MD.exists(), reason="docs/ není v kontejneru")
def test_b19_7_registr_jen_ze_zdroje_md_2026_10_02():
    """⛔ Nic z hlavy: každý klíč registru je v ZDROJE.md a sedí rok i DOI."""
    md = _ZDROJE_MD.read_text(encoding="utf-8")
    for k, text in rz.ZDROJE.items():
        assert re.search(r"\*\*" + re.escape(k) + r"\*\*", md), k
        m = re.search(r"doi:(\S+)$", text)
        if m:
            assert m.group(1).lower() in md.lower(), (k, m.group(1))
        else:
            # 🟡 D8-1 (6. 10. 2026): webové zdroje bez DOI (L4-07, L2-35, LX5-01–04)
            # ⇒ místo DOI se hlídá URL (musí být v ZDROJE.md). Položka bez DOI
            # i bez URL neprojde (dřív by tu test spadl na AttributeError).
            url = re.search(r"https?://[^\s)]+", text)
            assert url, (k, "citace bez DOI i bez URL")
            assert url.group(0) in md, (k, url.group(0))


def _citace(h: str) -> list[list[int]]:
    return [[int(x) for x in m.split(",")]
            for m in re.findall(r'<sup class="cit"[^>]*>\[([0-9,]+)\]</sup>', h)]


@pytest.mark.parametrize("locale", ["cs", "en"])
def test_b19_7_cislovani_souvisle_a_oddil_zdroje_2026_10_02(locale):
    """Dnes spadne: report citace neměl (autor-rok v textu, bez seznamu)."""
    h = _render(_data(days_with_data=14, senior=True, adv_extra=_INDEXY), locale)
    assert "⟦" not in h and "⟧" not in h   # žádná nenahrazená značka
    i = h.index('id="zdroje"')
    text, oddil = h[:i], h[i:]
    cisla = _citace(text)
    assert cisla
    # pořadí prvního výskytu: nové číslo je vždy o 1 větší než dosud nejvyšší
    nejvyssi = 0
    for skupina in cisla:
        for c in skupina:
            assert c <= nejvyssi + 1, (c, nejvyssi)
            nejvyssi = max(nejvyssi, c)
    polozky = re.findall(r"<li[^>]*><b>\[(\d+)\]</b>", oddil)
    assert [int(x) for x in polozky] == list(range(1, nejvyssi + 1))
    # každá položka oddílu je v textu citovaná aspoň jednou
    assert {c for s in cisla for c in s} == set(range(1, nejvyssi + 1))
    nadpis = "Zdroje &#8212; literatura" if locale == "cs" else "Sources &#8212; literature"
    assert nadpis in oddil
    # oddíl je na konci (před disclaimerem)
    assert oddil.index('class="disc"') > 0


def test_b19_7_ocisluj_bez_citaci_bez_oddilu_2026_10_02():
    html, poradi = rz.ocisluj("<p>x</p>" + rz.ODDIL_ZNACKA, nadpis="Z", uvod="U")
    assert html == "<p>x</p>" and poradi == []
    html, poradi = rz.ocisluj(
        rz.cit("L4-04") + "a" + rz.cit("L4-01", "L4-04") + rz.ODDIL_ZNACKA,
        nadpis="Z", uvod="U")
    assert poradi == ["L4-04", "L4-01"]
    assert ">[1]</sup>a" in html and ">[1,2]</sup>" in html
    assert html.count("<li") == 2


def test_b19_7_wellness_ma_stitek_interni_2026_10_02():
    src = (_BACKEND / "routers" / "report_html.py").read_text(encoding="utf-8")
    assert "GlucoBite Wellness Score{_gw_setup_badge} {INTERNI_STITEK}" in src
    assert "interní ukazatel GlucoBite &#8212; bez literární opory" in rz.INTERNI_STITEK


def test_b19_7_autor_rok_nahrazeny_citaci_2026_10_02():
    """Dnes spadne: „(Camerlingo 2021)", „(Battelino 2023)", „(Klonoff 2022)"."""
    h = _render(_data(days_with_data=14))
    for s in ("(Camerlingo 2021)", "(Battelino 2023)", "(Klonoff 2022)",
              "Battelino 2023", "Bergenstal 2018"):
        assert s not in h.split('id="zdroje"')[0], s


# ═════════════════════════════════════════════════════════════════════════════
# Angličtina (B36) + cache (B35)
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("dny", [None, 14, 12, 5])
def test_b19_en_render_bez_cestiny_2026_10_02(dny):
    for senior in (False, True):
        h = _render(_data(days_with_data=dny, senior=senior, adv_extra=_INDEXY), "en")
        assert _czech_hits(h) == [], _czech_hits(h)


def test_b19_klice_cs_en_2026_10_02():
    k_cs = {k for k in cs.REPORT_TEXTS if k.startswith("report.b19.")}
    k_en = {k for k in en.REPORT_TEXTS if k.startswith("report.b19.")}
    assert k_cs and k_cs == k_en
    # cs text = přesný fragment šablony / registru
    src = ((_BACKEND / "routers" / "report_html.py").read_text(encoding="utf-8")
           + (_BACKEND / "services" / "report_zdroje.py").read_text(encoding="utf-8"))
    # 🟡 D8-2 (6. 10. 2026, S5-133): text klíče report.b19.cv_popis D8-2 nahradil
    # (report.d8.cv_popis + report.d8.cv_poznamka_konsenzu); klíč se nemaže do
    # úklidu po 31. 10. ⇒ v šabloně být NESMÍ, ostatní b19 klíče beze změny.
    _nahrazene_d82 = {"report.b19.cv_popis"}
    assert cs.REPORT_TEXTS["report.b19.cv_popis"] not in src
    for k in k_cs - _nahrazene_d82:
        frag = cs.REPORT_TEXTS[k]
        bez_mezer = re.sub(r"\s+", "", frag)
        assert frag in src or bez_mezer in re.sub(r"\s+|'|\"|\+", "", src), k


def test_cache_reportu_v15_2026_10_02():
    assert rh._REPORT_CACHE_SCHEMA_VERSION == "gb024-v27"  # diakritika 20. 11. 2026: v25 → v26; V3-2 / V3-5 24. 11.: v27

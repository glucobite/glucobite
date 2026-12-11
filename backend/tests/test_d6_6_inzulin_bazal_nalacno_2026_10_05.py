# VEREJNA NAHRADA (GENERALKA-1, 19. 11. 2026) - v exportu misto soukromeho originalu.
# Vypusteny jen kontroly provozniho admin-dashboard/deploy/redeploy.sh nebo soukromych docs
# (ve verejnem repu nejsou). Puvod: tools/export/nahrady-core.toml.
"""⭐ D6-6 (5. 10. 2026, rozhodnutí majitele 2; S5-16, S5-12, S5-10, S5-30,
S5-05, S5-07, S5-92) — inzulin na kg, podíl bazálu, nalačno, pravidlo 15-15.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-PREVZETI-D5-A-D6-2026-10-05.md``
oddíl „### D6-6":

a) registr zdrojů: nové klíče L1-18 (ADA 2026 sekce 9) a L1-19 (Holt 2021);
b) TDD na kg: „X,XX U/kg/den" + „ADA 2026 uvadi bezne 0,4–1,0 U/kg/den"
   + cit L1-18, bez barvy a bez „Nízká / Normální / Vysoká potřeba";
c) podíl bazálu: jedno znění „Bazalni inzulin: X % celkove denni davky
   (ADA 2026 uvadi 30–50 %)" + cit L1-18 všude, bez červené / zelené; box
   a poznámka M232 bez výkladu „muze souviset s velkymi jidelnimi bolusy",
   neutrálně; poznámka M232 podle příznaku, ne podle textu karty;
d) nalačno: jedno rozmezí 4,4–7,2 (L4-20) pro sekci, pravidlo i M232 / R20,
   sekce bez barvy, „kolisani mezi dny: CV X %", pravidlo bez „dawn fenomen"
   a „(nocni bazal)";
e) 15-15: cit L1-19 u obou vět, „(ADA Standards of Care 2025)" → cit L1-19,
   „~5 g dle ADA 15-15" pryč.

Modely: 0,8 U/kg ⇒ bez „Vysoka potreba", „0,4–1,0" + L1-18; bazál 25 % ⇒ bez
„pouze" a bez červené; bazál 20 % (práh M232 < 25 % beze změny) ⇒ poznámka M232
hned za kartou bazálu; nalačno 7,3 ⇒ pravidlo bez „dawn", 7,1 ⇒ nespustí;
Holt 2021 v oddílu Zdroje jen jednou.

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import html as _html
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from locales import cs, en
from routers import export_report as er
import routers.report_html as rh
from services import report_zdroje as rz

UTC = timezone.utc
_ZDROJE_MD = Path(__file__).resolve().parents[2] / "docs" / "audit-medicinsky-2026-10" / "ZDROJE.md"

#: Texty „dnes" (CZ šablona bez diakritiky i s ní).
DNES = (
    "Vysoká potřeba", "Vysoká potřeba", "Normální rozmezí (0,5", "Nízká potřeba",
    "Typicky 0,5", "0,5-0,7", "0,5–0,7",
    "tvoří pouze", "pouze 20%", "pouze 25%", "typické rozmezí", "Typický podíl bazálu",
    "v doporučeném rozmezí", "40:60", "poměr basal:bolus",
    "může souviset", "velkými jídelními bolusy", "Fasting glykemie",
    "dawn fenomén", "(noční bazál)", "nad 7,5", "4,5&#8211;7,0", "4,5&#8211;6,5",
    "bazální dávka / noční režim",  # Stabilni / Variabilni hlídá test sekce (CV 36 % jinde zůstává)
    "ADA Standards of Care 2025", "dle ADA 15-15", "~5&#160;g",
)


def _adv(*, basal: float = 25.0, fasting: float | None = 6.0, tdd_kg: float | None = 0.8,
         night_tir: float = 97.0, night_tbr: float | None = 0.5,
         interp: str = "vysoká", extra: dict | None = None) -> dict:
    up = {"target_low": 3.9, "target_high": 10.0, "weight_kg": 70}
    if tdd_kg is not None:
        up.update(tdd_per_kg=tdd_kg, tdd_per_kg_interp=interp)
    fs = ({"median_fasting_cgm": fasting, "days_with_fasting_data": 7, "cv_fasting": 12.5,
           "fasting_stability": "stable"} if fasting is not None else {})
    night = {"tir_percent": night_tir, "reading_count": 500, "min_cgm": 4.2,
             "fasting_stats": fs}
    if night_tbr is not None:
        night["tbr1_percent"] = night_tbr
    a = {"user_profile": up, "tir_std_pct": 80.0,
         "basal_bolus": {"basal_ratio": basal, "bolus_ratio": 100.0 - basal,
                         "status": "low" if basal < 30 else "ok" if basal <= 50 else "high",
                         "meal_bolus_count": 10, "correction_bolus_count": 2},
         "night_stats": night}
    a.update(extra or {})
    return a


def _render(adv: dict | None = None, locale: str = "cs") -> str:
    now = datetime.now(UTC)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
            below_target_percent=1.0, total_readings=4000, avg_glucose=7.0,
            sd_glucose=2.0, cv_percent=30.0, sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(isf_estimates=[], avg_tdd=56.0,
                                     avg_rapid_daily=40.0, avg_slow_daily=16.0),
        quality=er.ReportDataQuality(period_days=14),
        advanced=_adv() if adv is None else adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _cislo_zdroje(html: str, klic: str) -> str:
    """Číslo položky ``klic`` v oddílu „Zdroje"."""
    oddil = html.split('id="zdroje"')[1]
    text = _html.escape(rz.ZDROJE[klic], quote=False)
    m = re.search(r"<b>\[(\d+)\]</b> " + re.escape(text), oddil)
    assert m, klic
    return m.group(1)


def _sup(n: str) -> str:
    return rf'<sup class="cit"[^>]*>\[(?:\d+,)*{n}(?:,\d+)*\]</sup>'


def _za(html: str, kotva: str, n: str) -> bool:
    """Hned za každým výskytem ``kotva`` stojí citace číslo ``n``."""
    vyskyty = [m.end() for m in re.finditer(re.escape(kotva), html)]
    assert vyskyty, kotva
    return all(re.match(_sup(n), html[i:]) for i in vyskyty)


# ─── a) registr ──────────────────────────────────────────────────────────────

def test_registr_l1_18_a_l1_19_text_ze_zadani_2026_10_05():
    assert rz.ZDROJE["L1-18"] == (
        "American Diabetes Association Professional Practice Committee. Standards of Care "
        "in Diabetes—2026. Section 9, Pharmacologic Approaches. Diabetes Care. "
        "2026;49(Suppl 1):S183-S215. doi:10.2337/dc26-S009")
    assert rz.ZDROJE["L1-19"] == (
        "Holt RIG, DeVries JH, Hess-Fischl A, et al. The management of type 1 diabetes in "
        "adults. A consensus report by the American Diabetes Association (ADA) and the "
        "European Association for the Study of Diabetes (EASD). Diabetologia. "
        "2021;64(12):2609-2652. doi:10.1007/s00125-021-05568-3")
    # tentýž článek Holt 2021 je v ZDROJE.md i jako L2-45 ⇒ v registru jen jednou
    assert "L2-45" not in rz.ZDROJE
    assert sum("Holt RIG" in t for t in rz.ZDROJE.values()) == 1


# ─── b) TDD na kg ────────────────────────────────────────────────────────────

def test_tdd_kg_0_8_bez_verdiktu_s_rozmezim_ada_2026_10_05():
    html = _render(_adv(tdd_kg=0.8, interp="vysoká"))
    i = html.index("TDD/kg:</span>")
    radek = html[i:html.index("</div>", i)]
    assert ">0,80 U/kg/den</span>" in radek
    assert "#C62828" not in radek and "#2E7D32" not in radek and "#F57F17" not in radek
    n = _cislo_zdroje(html, "L1-18")
    veta = "ADA 2026 uvádí běžně 0,4&#8211;1,0 U/kg/den"
    assert veta in radek
    # stejná věta v profilu, v kartě TDD a v tabulce Inzulinova analyza, vždy s L1-18
    assert html.count(veta) == 3
    assert _za(html, veta, n)
    for f in ("Vysoká potřeba", "Vysoká potřeba", "Normální rozmezí", "Nízká potřeba",
              "Typicky 0,5", "0,5-0,7", "0,5–0,7"):
        assert f not in html, f


def test_tdd_kg_rozmezi_z_konstanty_2026_10_05(monkeypatch):
    monkeypatch.setattr(rh, "TDD_KG_ADA_D66", (0.3, 1.2))
    html = _render(_adv(tdd_kg=0.5, interp="norma"))
    assert "ADA 2026 uvádí běžně 0,3&#8211;1,2 U/kg/den" in html


# ─── c) podíl bazálu ─────────────────────────────────────────────────────────

def _bazal_veta(x: int) -> str:
    return f"Bazální inzulin: {x} % celkové denní dávky (ADA 2026 uvádí 30&#8211;50 %)"


def test_bazal_25_bez_pouze_a_bez_cervene_2026_10_05():
    html = _render(_adv(basal=25.0, fasting=8.0))
    n = _cislo_zdroje(html, "L1-18")
    assert "pouze" not in html.replace("POUZE ORIENTAČNÍ", "")
    # status box Inzulinova analyza: jedno znění, neutrální barva
    i = html.index("&#8505; " + _bazal_veta(25))
    box = html[html.rindex("<div", 0, i):html.index("</div>", i)]
    assert "#C62828" not in box and "#FFEBEE" not in box
    assert "#2E7D32" not in box and "#E8F5E9" not in box
    # klíčové zjištění bez ⚠ a bez „pouze"
    assert "&#8505; <strong>Bazální inzulin:</strong> 25 % celkové denní dávky" in html
    # jedno znění všude (box, tabulka, zjištění, pravidlo v plném reportu i souhrnu)
    assert html.count("25 % celkové denní dávky (ADA 2026 uvádí 30&#8211;50 %)") >= 5
    assert _za(html, "30&#8211;50 %)", n)
    for f in ("typické rozmezí", "Typický podíl bazálu", "v doporučeném rozmezí",
              "40:60", "poměr basal:bolus", "tvoří pouze"):
        assert f not in html, f


@pytest.mark.parametrize("basal,status", [(40.0, "ok"), (55.0, "high"), (65.0, "high")])
def test_bazal_jedno_zneni_bez_zelene_i_nad_50_2026_10_05(basal, status):
    adv = _adv(basal=basal)
    adv["basal_bolus"]["status"] = status
    html = _render(adv)
    i = html.index("&#8505; " + _bazal_veta(int(basal)))
    box = html[html.rindex("<div", 0, i):html.index("</div>", i)]
    assert "#E8F5E9" not in box and "#2E7D32" not in box and "#FFF3E0" not in box
    assert "&#10003;" not in box
    if basal > 60:
        # pravidlo > 60 % (práh spuštění beze změny): jedno znění + noční profil
        assert (_bazal_veta(int(basal)) in html
                and ". Noční profil: nalačno 6,0 mmol/L, noční TIR 97%. Probrat s lékařem."
                in html)
        assert "(nad 60%)" not in html and "typické rozmezí do 50%" not in html


def test_bazal_chybi_data_neni_nula_2026_10_05():
    """DK11: chybějící podíl ≠ 0 % (dřív zelené „v doporucenem rozmezi")."""
    adv = _adv()
    adv["basal_bolus"] = {}
    html = _render(adv)
    assert "Bazální inzulin: podíl v celkové denní dávce nelze spočítat (chybí data o dávkách)." in html
    assert "v doporučeném rozmezí" not in html


def _m232_karta_a_poznamka(html: str) -> tuple[str, str]:
    # 🟡 D7-1 (6. 10. 2026): kotva hledala červený štítek karty (#C62828); D7-1
    # dává kartám pravidel neutrální barvu (#37474F) ⇒ kotva podle nové barvy,
    # text štítku a karty beze změny; červený štítek už v reportu není.
    assert '<b style="color:#C62828">Vysoká priorita</b>' not in html
    i = html.index('<b style="color:#37474F">Vysoká priorita</b><br>' + _bazal_veta(20))
    konec = html.index("</span></div>", i) + len("</span></div>")
    return html[i:konec], html[konec:konec + 600]


def test_m232_poznamka_hned_za_kartou_bazalu_2026_10_05():
    """Bazál 20 % (práh M232 < 25 % beze změny), nalačno 6,0, noční TBR 0,5 %."""
    html = _render(_adv(basal=20.0, fasting=6.0, night_tir=90.0))
    _, za = _m232_karta_a_poznamka(html)
    assert za.startswith('<div style="margin-top:-4px;margin-bottom:8px;padding:6px 12px;'
                         'background:#ECEFF1;')
    poznamka = za[:za.index("</div>") + 6]
    assert ("&#9432; <b>Pozn.:</b> Ranní glykemie nalačno (medián) 6,0&nbsp;mmol/L "
            "(02&#8211;05h), noční TBR 0,5&nbsp;%, noční TIR 90&nbsp;%. "
            "Popis dat &#8212; probrat s lékařem.") in poznamka
    assert "#E8F5E9" not in poznamka and "#2E7D32" not in poznamka
    # box v plném reportu: neutrálně, bez výkladu
    i = html.index("<b>Klinický kontext:</b>")
    box = html[html.rindex("<div", 0, i):html.index("</div>", i)]
    assert "#E8F5E9" not in box and "#2E7D32" not in box and "#ECEFF1" in box
    assert ("Ranní glykemie nalačno (medián) 6,0&nbsp;mmol/L, noční TBR 0,5&nbsp;%, "
            "noční TIR 90&nbsp;%. Popis dat &#8212; probrat s lékařem.") in box
    assert "může souviset" not in html and "IF vzorec" not in box


def test_m232_podle_priznaku_ne_textu_karty_2026_10_05():
    src = Path(rh.__file__).read_text(encoding="utf-8")
    assert '"Bazální inzulin tvoří pouze" in _at' not in src
    assert "_at == _bazal_nizky_rule_txt_d66" in src


@pytest.mark.parametrize("fasting,ma_byt", [(4.3, False), (4.4, True), (7.2, True), (7.3, False)])
def test_m232_rozmezi_nalacno_4_4_az_7_2_2026_10_05(fasting, ma_byt):
    html = _render(_adv(basal=20.0, fasting=fasting, night_tir=90.0))
    assert ("<b>Pozn.:</b> Ranní glykemie nalačno (medián)" in html) is ma_byt
    assert ("<b>Klinický kontext:</b>" in html) is ma_byt


@pytest.mark.parametrize("night_tbr", [5.0, None])
def test_m232_r20_nic_pri_nocnim_tbr_nad_cilem_nebo_neznamem_2026_10_05(night_tbr):
    html = _render(_adv(basal=20.0, fasting=6.0, night_tbr=night_tbr))
    assert "<b>Pozn.:</b> Ranní glykemie nalačno" not in html
    assert "<b>Klinický kontext:</b>" not in html


# ─── d) nalačno ──────────────────────────────────────────────────────────────

def _cz1(x: float) -> str:
    """⭐ BE-4 (29. 10. 2026): český report — desetinná čárka (jen formát)."""
    return f"{x:.1f}".replace(".", ",")


def _sekce_nalacno(html: str) -> str:
    i = html.index("Ranní glykemie nalačno (02:00&#8211;05:00)</div>")
    return html[i:html.index("</div></div>", i)]


@pytest.mark.parametrize("fasting", [3.9, 6.0, 7.5])
def test_sekce_nalacno_bez_barvy_s_citaci_l4_20_2026_10_05(fasting):
    html = _render(_adv(fasting=fasting))
    sekce = _sekce_nalacno(html)
    n = _cislo_zdroje(html, "L4-20")
    # 🟡 D7-7 (6. 10. 2026, K-D6-3): „(median)" → „(02–05 h, median)" — okno v textu.
    assert "Ranní glykemie nalačno (medián):" not in sekce
    veta = (f"Ranní glykemie nalačno (02&#8211;05 h, median): {_cz1(fasting)} mmol/L. ADA 2026 uvádí cíl "
            "před jídlem 4,4&#8211;7,2 mmol/L")
    assert veta in sekce and _za(sekce, veta, n)
    for barva in ("#C62828", "#2E7D32", "#F57F17", "#E8F5E9", "#FFEBEE", "#E65100"):
        assert barva not in sekce, barva
    assert "&#10003;" not in sekce
    assert "kolísání mezi dny: CV 12,5 %" in sekce
    assert "Stabilní" not in sekce and "Variabilní" not in sekce
    assert "dawn" not in sekce and "nízká" not in sekce and "zvýšená" not in sekce


def test_sekce_nalacno_r20_nocni_tbr_veta_zustava_2026_10_05():
    ok = _sekce_nalacno(_render(_adv(fasting=6.0, night_tbr=0.5)))
    assert "Noční TBR 0,5 %. Popis dat &#8212; probrat s lékařem." in ok
    vysoke = _sekce_nalacno(_render(_adv(fasting=6.0, night_tbr=5.0)))
    assert "&#9888; noční TBR 5,0 % &#8212; noční hypoglykemie probrat s lékařem." in vysoke
    nezname = _sekce_nalacno(_render(_adv(fasting=6.0, night_tbr=None)))
    assert ("&#9888; noční TBR nelze hodnotit (chybí noční data) &#8212; noční "
            "hypoglykemie probrat s lékařem.") in nezname


def _pravidla_nalacno(html: str) -> list[str]:
    return re.findall(r"Ranní glykemie nalačno \d+[.,]\d mmol/L je [^<]*", html)  # BE-4: cs čárka


def test_pravidlo_nalacno_7_3_spusti_bez_dawn_2026_10_05():
    html = _render(_adv(basal=40.0, fasting=7.3))
    pravidla = _pravidla_nalacno(html)
    assert pravidla, "pravidlo nad 7,2 se nespustilo"
    assert all(p.startswith("Ranní glykemie nalačno 7,3 mmol/L je nad 7,2 mmol/L — probrat s lékařem.")
               for p in pravidla)
    assert _za(html, "je nad 7,2 mmol/L — probrat s lékařem.", _cislo_zdroje(html, "L4-20"))
    assert "dawn" not in html and "možné souvislosti: bazální" not in html


def test_pravidlo_nalacno_7_1_nespusti_2026_10_05():
    """Dřív se pravidlo spouštělo až nad 7,5 — 7,3 nespustilo (dnes spadne výše)."""
    assert _pravidla_nalacno(_render(_adv(basal=40.0, fasting=7.1))) == []


@pytest.mark.parametrize("fasting,spusti", [(4.3, True), (4.4, False), (4.5, False)])
def test_pravidlo_nalacno_pod_4_4_bez_nocni_bazal_2026_10_05(fasting, spusti):
    html = _render(_adv(basal=40.0, fasting=fasting))
    pravidla = _pravidla_nalacno(html)
    assert bool(pravidla) is spusti
    if spusti:
        assert all(p.startswith(f"Ranní glykemie nalačno {_cz1(fasting)} mmol/L je pod 4,4 "
                                "mmol/L — nález k diskusi s lékařem.") for p in pravidla)
    assert "(noční bazál)" not in html


def test_nalacno_jedna_konstanta_2026_10_05(monkeypatch):
    """Sekce, pravidlo i M232 berou rozmezí z NALACNO_ROZMEZI_D66."""
    monkeypatch.setattr(rh, "NALACNO_ROZMEZI_D66", (5.0, 6.0))
    html = _render(_adv(basal=20.0, fasting=6.5, night_tir=90.0))
    assert "před jídlem 5,0&#8211;6,0 mmol/L" in html
    assert "je nad 6 mmol/L" in html
    assert "<b>Pozn.:</b> Ranní glykemie nalačno" not in html


# ─── e) pravidlo 15-15 ───────────────────────────────────────────────────────

def test_pravidlo_15_15_rozlozeni_zotaveni_s_citaci_l1_19_2026_10_05():
    from tests.test_b20_6_zotaveni_2026_10_03 import _adv_s_rozlozenim, _render as _r206
    html = _r206(_adv_s_rozlozenim())
    n = _cislo_zdroje(html, "L1-19")
    # 🟡 R2-d (7. 10. 2026, T-35): report vyká („zopakujte")
    assert _za(html, "když je pořád pod 3,9, zopakujte.", n)
    assert "zopakuj." not in html
    assert "Není to cíl pro dobu zotavení." in html


def test_pravidlo_15_15_po_hypu_s_citaci_l1_19_2026_10_05():
    from tests.test_report_texty_2026_09_2x import _render as _rt, _tar_ep
    html = _rt(advanced={"tar_episodes": [_tar_ep("Po hypu", i) for i in range(4)]})
    n = _cislo_zdroje(html, "L1-19")
    assert _za(html, "opakovat při trvající nízké hodnotě", n)


@pytest.mark.parametrize("r05", [True, False])
def test_postup_lecby_hypa_bez_ada_2025_s_citaci_l1_19_2026_10_05(r05):
    from tests.test_d2_3_zotaveni_bez_hodnoceni_2026_10_03 import _render as _rz
    html = _rz(r05=r05)
    assert "ADA Standards of Care 2025" not in html
    if not r05:
        # 🟡 R-1.3 (6. 10. 2026): sekce záchranných sacharidů BEZ dat už nemá
        # pevnou větu „Graf popisuje … Postup léčby hypa probrat s lékařem."
        # (graf tam není, věta bez vazby na data). Dřív se čekala s citací
        # L1-19 i tady → teď se nesmí tisknout; větev s daty (r05=True) beze změny.
        assert "Postup léčby hypa probrat s lékařem." not in html
        assert "Graf popisuje zaznamenaná data, ne doporučenou dávku." not in html
        return
    n = _cislo_zdroje(html, "L1-19")
    assert _za(html, "Postup léčby hypa probrat s lékařem.", n)


def test_rescue_bez_5_g_dle_ada_2026_10_05():
    from tests.test_d6_4a_rady_k_davce_sablona_2026_10_05 import _adv_vse, _render as _r4a
    html = _r4a(_adv_vse())
    assert "Léčba hypoglykemie (rescue)" in html
    assert "(dopočet z pseudojednotky, nebo neověřená gramáž položky katalogu)" in html
    assert "dle ADA 15-15" not in html and "~5&#160;g" not in html


# ─── Zdroje, CZ „dnes", EN ───────────────────────────────────────────────────

def test_zdroje_holt_2021_jen_jednou_2026_10_05():
    from tests.test_d6_4a_rady_k_davce_sablona_2026_10_05 import _adv_vse
    from tests.test_report_texty_2026_09_2x import _tar_ep
    adv = _adv(basal=20.0, extra=dict(_adv_vse(basal_ratio=20.0),
                                      tar_episodes=[_tar_ep("Po hypu", i) for i in range(4)]))
    adv["basal_bolus"] = _adv(basal=20.0)["basal_bolus"]
    html = _render(adv)
    oddil = html.split('id="zdroje"')[1]
    assert oddil.count("Holt RIG") == 1
    assert oddil.count("Standards of Care in Diabetes—2026. Section 9") == 1
    assert "⟦" not in html


@pytest.mark.parametrize("kw", [
    dict(basal=25.0, fasting=8.0), dict(basal=20.0, fasting=6.0, night_tir=90.0),
    dict(basal=65.0, fasting=7.3), dict(basal=40.0, fasting=4.0)])
def test_cz_report_bez_textu_dnes_2026_10_05(kw):
    html = _render(_adv(**kw))
    nalezeno = [f for f in DNES if f in html]
    assert nalezeno == []


@pytest.mark.parametrize("kw", [
    dict(basal=25.0, fasting=8.0), dict(basal=20.0, fasting=6.0, night_tir=90.0),
    dict(basal=65.0, fasting=7.3, night_tbr=None), dict(basal=40.0, fasting=4.0, night_tbr=5.0)])
def test_anglicky_report_bez_cestiny_d6_6_2026_10_05(kw):
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render(_adv(**kw), locale="en")
    assert _czech_hits(html) == [], _czech_hits(html)
    # 🟡 D8-9 (6. 10. 2026, T-30): EN desetinná tečka (dřív „0,4–1,0").
    assert "ADA 2026 gives a usual range of 0.4&#8211;1.0 U/kg/day" in html
    assert "0,4&#8211;1,0" not in html
    basal = int(kw["basal"])
    assert f"Basal insulin: {basal} % of the total daily dose (ADA 2026 gives 30&#8211;50 %)" in html
    # 🟡 D7-7 (6. 10. 2026, K-D6-3): okno 02–05 h v textu (dřív „(median):").
    assert "Fasting morning glucose (medián):" not in html
    assert "Fasting morning glucose (02&#8211;05 h, median):" in html
    for cz in ("U/kg/den", "celkové denní dávky", "uvádí", "kolísání", "Noční profil"):
        assert cz not in html, cz


def test_anglicky_15_15_a_postup_lecby_2026_10_05():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    from tests.test_b20_6_zotaveni_2026_10_03 import _adv_s_rozlozenim, _render as _r206
    from tests.test_d2_3_zotaveni_bez_hodnoceni_2026_10_03 import _render as _rz
    from tests.test_d6_4a_rady_k_davce_sablona_2026_10_05 import _adv_vse, _render as _r4a
    h1 = _r206(_adv_s_rozlozenim(), locale="en")
    assert "if it is still below 3.9, repeat.<sup" in h1
    h2 = _rz(r05=True, locale="en")
    assert "Discuss the hypoglycaemia treatment approach with the clinician.<sup" in h2
    h3 = _r4a(_adv_vse(), locale="en")
    assert "(derived from pseudo-units, or an unverified catalogue item gram amount)" in h3
    for h in (h1, h2, h3):
        assert _czech_hits(h) == [], _czech_hits(h)


def test_klice_d6_6_v_cs_i_en_2026_10_05():
    klice = [k for k in cs.REPORT_TEXTS if k.startswith("report.d6.") and k in (
        "report.d6.bazal_celkove_davky", "report.d6.tdd_kg_ada_bezne",
        "report.d6.nalacno_ada_cil", "report.d6.pravidlo_15_15",
        "report.d6.odhad_pseudojednotky", "report.d6.nalacno_median")]
    assert len(klice) == 6
    for k in klice:
        assert k in en.REPORT_TEXTS, k

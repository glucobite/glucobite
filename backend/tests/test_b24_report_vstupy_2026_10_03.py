"""⭐ B24 (3. 10. 2026, téma T11 část 1) — report: co vstupuje do čísel.

Runbook ``docs/audit-medicinsky-2026-10/RUNBOOK-PRO-AGENTA-2026-09-29.md``
oddíl „## B24": B24.0 (výběr hodnot + strážní test), B24.1 (korekce,
příčiny hypa, korelace), B24.3 (ISF jen z ``isf_service``, bez výzvy
k dávce), B24.4 (souvislosti u hyp místo příčin), B24.5 („Inzulin ve dnech
s nižším Wellness skóre", průzkumné). ⛔ B24.2 (TDD) se v noci nedělal.

Každý test „dnes spadne → po opravě projde" (proti kódu před B24), kromě
strážního akceptačního modelu B24.0 (výběr senzoru existoval už dřív —
hlídá, že zůstane). Názvy runbooku mají datum 2026_09_30; tady 2026_10_03.

Bez DB:
    python -m pytest tests/test_b24_report_vstupy_2026_10_03.py -q --noconftest
"""
from __future__ import annotations

import ast
import asyncio
import html as _html
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from locales import cs
from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc
PRAHA = ZoneInfo("Europe/Prague")
_BACKEND = Path(__file__).resolve().parents[1]
BASE = datetime(2026, 9, 15, 0, 0, tzinfo=UTC)


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


def _ts(minutes):
    return BASE + timedelta(minutes=minutes)


def _rada(start_min: int, hodnoty: list, krok: int = 5) -> list:
    return [SimpleNamespace(timestamp=_ts(start_min + i * krok), value=v)
            for i, v in enumerate(hodnoty)]


def _render(advanced: dict, *, locale: str = "cs", isf_estimates=None) -> str:
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0},
           "tir_std_pct": 80.0}
    adv.update(advanced)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
            below_target_percent=1.0, total_readings=4000,
            avg_glucose=6.5, sensor_active_percent=95.0,
        ),
        insulin=er.ReportInsulinData(isf_estimates=isf_estimates or []),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


_CZ_MARKERS = re.compile(
    r"\b(probrat|lékařem|nedostatek|glykemie|glykemii|hypoglykemie|jídla|jídlo|"
    r"dávky|dávka|dávek|korekce|korekcí|souvislost|příčina|průzkumné|skóre|"
    r"aktivní|inzulin|nelze|zatím|spočítat|vyšší|nižší|dní)\b", re.IGNORECASE)


def _bez_tagu(markup: str) -> str:
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", markup, flags=re.S)
    return _html.unescape(re.sub(r"<[^>]+>", " ", body))


# ═════════════════════════════════════════════════════════════════════════════
# B24.0 (a) — jeden výběr hodnot všude + strážní test
# ═════════════════════════════════════════════════════════════════════════════

#: Soubory, které čte report nebo Statistiky (runbook B24.0 a).
_HLIDANE = (
    "routers/export_report.py", "routers/report_html.py", "routers/statistics.py",
    "services/activity_glucose_service.py", "services/cgm_window_stats.py",
    "services/meal_auc_service.py", "services/cgm_source_comparison.py",
    "services/isf_service.py",
)

#: Výjimky (soubor, funkce) — každá se zdůvodněním. Nový dotaz bez filtru
#: mimo tento seznam test shodí.
_VYJIMKY = {
    ("routers/export_report.py", "_load_cgm_sources"):
        "arbitráž sama — z těchto řádků se segmenty teprve staví (bez manual/mock/kalibrací/smazaných)",
    ("routers/export_report.py", "get_historical_trend"):
        "R01: jeden dotaz + Python protějšek `_cgm_rows_for_sources` (táž rozhodnutí jako SQL)",
    ("routers/export_report.py", "export_cgm_csv"):
        "surový export VŠECH měření pacienta (export dat, ne metrika)",
    ("routers/statistics.py", "_cgm_radky_pro_statistiky"):
        "protějšek pro Statistiky: arbitráž `_resolve_cgm_sources` + filtr kvality",
    ("routers/statistics.py", "calculate_risk_score"):
        "alarmová zóna (DK1/DK2, select_for_alarm) — ⛔ nesahat",
    ("routers/statistics.py", "get_night_hypo_pattern"):
        "upozornění id 22 = alarmová zóna (O93: nesmí ztišit skutečné hypo)",
    ("services/cgm_source_comparison.py", "build_cgm_source_comparison"):
        "srovnání senzorů — záměrně oba zdroje",
    ("services/isf_service.py", "calculate_isf_from_corrections"):
        "vstup výpočtu dávky (K5-1, vlastní výběr jednoho senzoru) — report jen čte",
    ("services/meal_auc_service.py", "run_daily_meal_calculations"):
        "`_podminky_realneho_cgm` (V3-8, jeden senzor per jídlo) — vstup hodnocení jídla",
}
#: Jediná výjimka, která se pozná podle filtru: denní křivka kreslí podezřelé
#: hodnoty jako mezeru (CGM GUARD 2026-08), výpočty z ní jdou přes `_dp_clean`.
_ZNACKY_VYJIMEK = ("CGM_SENSOR_WITH_SUSPECT",)


def _dotazy_na_glykemii(rel: str):
    src = (_BACKEND / rel).read_text(encoding="utf-8")
    tree = ast.parse(src)
    parents = {}
    for node in ast.walk(tree):
        for ch in ast.iter_child_nodes(node):
            parents[ch] = node

    def funkce(n):
        while n in parents:
            n = parents[n]
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return n.name
        return "<modul>"

    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "select"):
            continue
        if not any(isinstance(x, ast.Name) and x.id == "GlucoseReading"
                   for a in node.args for x in ast.walk(a)):
            continue
        top = node
        while isinstance(parents.get(top), (ast.Call, ast.Attribute)):
            top = parents[top]
        yield node.lineno, funkce(node), ast.get_source_segment(src, top) or ""


def test_report_vsechny_dotazy_na_glykemii_maji_filtr_2026_10_03():
    """Strážní test B24.0 (a). Dnes spadne: korelace stres × CGM a spánek ×
    ranní CGM měly jen filtr kvality, „CGM 2 h před hypem" a vyhodnocení
    korekcí žádný filtr, `/statistics/stress-cgm` jen „nesmazané"."""
    chybi = []
    for rel in _HLIDANE:
        for radek, fn, seg in _dotazy_na_glykemii(rel):
            if "CGM_SENSOR_ONLY" in seg:
                continue
            if (rel, fn) in _VYJIMKY or any(z in seg for z in _ZNACKY_VYJIMEK):
                continue
            chybi.append(f"{rel}:{radek} {fn}")
    assert chybi == [], "dotaz na glykémii bez CGM_SENSOR_ONLY: " + ", ".join(chybi)


def test_vyjimky_strazniho_testu_stale_existuji_2026_10_03():
    """Výjimka bez dotazu = zastaralý seznam (ať se nehromadí mrtvé položky)."""
    nalezene = {(rel, fn) for rel in _HLIDANE for _r, fn, _s in _dotazy_na_glykemii(rel)}
    assert set(_VYJIMKY) <= nalezene


def test_glukometr_vyjimka_jen_na_jednom_miste_2026_10_03():
    """Jediná povolená výjimka (glukometr do korekcí) je v kódu jednou."""
    src = (_BACKEND / "routers/export_report.py").read_text(encoding="utf-8")
    # definice + jediné volání (dotaz vyhodnocení korekcí)
    assert src.count("glukometr_pro_korekce_clause()") == 2
    assert src.count("def glukometr_pro_korekce_clause()") == 1
    for rel in ("routers/export_report.py", "routers/report_html.py", "routers/statistics.py"):
        s = (_BACKEND / rel).read_text(encoding="utf-8")
        assert 'GlucoseReading.source == "manual"' not in s, rel
    sql = str(er.glukometr_pro_korekce_clause())
    assert "source" in sql and "is_deleted" in sql


def _akceptacni_rady() -> list:
    """30 dní: 18 dní Libre (1 min) + 2 dny souběh Libre a Dexcom + 10 dní
    Dexcom (5 min) + 1 den „senzor X" (15 min)."""
    start = datetime(2026, 8, 1, tzinfo=PRAHA).astimezone(UTC)
    rows = []

    def pridej(src, od_dne, do_dne, krok):
        t = start + timedelta(days=od_dne)
        konec = start + timedelta(days=do_dne)
        while t < konec:
            rows.append(SimpleNamespace(source=src, timestamp=t, value=6.0,
                                        quality_flag=None))
            t += timedelta(minutes=krok)

    pridej("librelinkup", 0, 20, 1)
    pridej("dexcom_share", 18, 30, 5)
    pridej("senzor_x", 30, 31, 15)
    return rows


def test_akceptacni_model_jeden_senzor_na_usek_2026_10_03():
    """Akceptační model B24.0: v každém okamžiku jen jeden senzor, dny souběhu
    se nepočítají dvakrát, nový senzor (15 min) se vezme bez změny kódu."""
    rows = _akceptacni_rady()
    primary, segmenty = er._resolve_cgm_sources(rows, PRAHA, 31)
    vybrane = er._cgm_rows_for_sources(rows, primary, segmenty)
    assert {r.source for r in vybrane} == {"librelinkup", "dexcom_share", "senzor_x"}
    serazene = sorted(vybrane, key=lambda r: r.timestamp)
    prepnuti = sum(1 for a, b in zip(serazene, serazene[1:]) if a.source != b.source)
    assert prepnuti == 2  # Libre → Dexcom → senzor X, žádné prokládání
    # dny souběhu: ne součet obou senzorů
    start = datetime(2026, 8, 1, tzinfo=PRAHA).astimezone(UTC)
    soubeh = [r for r in vybrane
              if start + timedelta(days=18) <= r.timestamp < start + timedelta(days=20)]
    assert len(soubeh) < 2 * 1440 + 1
    assert len({r.source for r in soubeh}) <= 2
    # epizody a váhy pak pracují s jednou řadou ⇒ celé období 31 dní času
    vahy = er.gs.vahy_casem([r.timestamp for r in serazene])
    assert 30.5 * 1440 < sum(vahy) < 31.1 * 1440


# ═════════════════════════════════════════════════════════════════════════════
# B24.1 — korekce: stejný výběr hodnot, „do hypa" = epizoda B20.1
# ═════════════════════════════════════════════════════════════════════════════

def test_korekce_dexcom_6_5_libre_3_7_je_uspesna_2026_10_03():
    """Model: korekce 2 U ve 22:00, ve 23:30 Dexcom 6,5 a Libre 3,7.
    Dnes: bez filtru min. čtení 3,7 < 3,9 ⇒ „do hypa". Nově hlavní senzor
    (výběr `CGM_SENSOR_ONLY` = jen Dexcom) ⇒ úspěšná korekce."""
    korekce = _ts(22 * 60)
    dexcom = _rada(22 * 60 + 30, [8.0] * 12 + [6.5] * 7)  # 22:30–24:00
    out = er.vyhodnot_korekce_b241([korekce], [], dexcom, [])
    assert out == {"vyhodnocene": 1, "uspesne": 1, "vyrazene_jidlo": 0, "do_hypa": 0}


def test_korekce_do_hypa_jen_epizoda_ne_jedno_cteni_2026_10_03():
    """Jedno čtení 3,7 (šum) ⇒ ne „do hypa"; 20 min pod 3,9 ⇒ epizoda B20.1."""
    korekce = _ts(10 * 60)
    jedno = _rada(10 * 60 + 30, [7.0] * 10 + [3.7] + [6.0] * 15)
    out = er.vyhodnot_korekce_b241([korekce], [], jedno, [])
    assert out["do_hypa"] == 0 and out["uspesne"] == 1
    epizoda = _rada(10 * 60 + 30, [7.0] * 10 + [3.5] * 5 + [6.0] * 15)
    out2 = er.vyhodnot_korekce_b241([korekce], [], epizoda, [])
    assert out2["do_hypa"] == 1 and out2["uspesne"] == 0


def test_korekce_glukometr_je_platne_mereni_2026_10_03():
    """Výjimka B24.0 (a): bez CGM v okně stačí glukometr (dřív se počítal
    jen omylem — dotaz byl bez filtru)."""
    korekce = _ts(10 * 60)
    glukometr = [SimpleNamespace(timestamp=_ts(12 * 60 + 30), value=6.2)]
    out = er.vyhodnot_korekce_b241([korekce], [], [], glukometr)
    assert out["vyhodnocene"] == 1 and out["uspesne"] == 1
    # jídlo do 3 h po korekci ⇒ vyřazená (M179 beze změny)
    out2 = er.vyhodnot_korekce_b241([korekce], [_ts(11 * 60)], [], glukometr)
    assert out2["vyrazene_jidlo"] == 1 and out2["vyhodnocene"] == 0


def test_smazana_hodnota_se_do_korekci_nedostane_2026_10_03():
    """Model: smazaná chybná 2,1 ⇒ dnes „do hypa" (dotaz bez filtru).
    Nově oba zdroje dotazu filtrují smazané (senzor `CGM_SENSOR_ONLY`,
    glukometr `glukometr_pro_korekce_clause`)."""
    assert "is_deleted" in str(er.glukometr_pro_korekce_clause())
    assert any("is_deleted" in str(c) for c in er.CGM_SENSOR_ONLY)
    src = (_BACKEND / "routers/export_report.py").read_text(encoding="utf-8")
    assert "or_(and_(*CGM_SENSOR_ONLY), glukometr_pro_korekce_clause())" in src


# ═════════════════════════════════════════════════════════════════════════════
# B24.3 — ISF jen z isf_service, bez výzvy k dávce
# ═════════════════════════════════════════════════════════════════════════════

def _odhad(bloky: dict, den=(None, 0)):
    from services import isf_service as isv

    def u(isf, n, mn):
        return isv.IsfUroven(isf=isf, pocet_korekci=n, min_korekci=mn,
                             pouzitelny=isf is not None and n >= mn,
                             rozsah=(isf, isf) if isf is not None else None)
    bl = {b: u(None, 0, isv.MIN_KOREKCI_BLOK) for b in isv.BLOKY}
    for b, (isf, n) in bloky.items():
        bl[b] = u(isf, n, isv.MIN_KOREKCI_BLOK)
    return isv.IsfOdhad(bloky=bl, den=u(den[0], den[1], isv.MIN_KOREKCI_DEN),
                        k_okamziku=BASE, okno_dni=90)


def test_isf_report_bez_zalohy_ze_snimku_2026_10_03():
    """Model: `isf_service` vyhodí výjimku ⇒ dnes průměr 90 starých snímků
    + výzva. Nově „ISF se nepodařilo spočítat", bez čísel."""
    est, tl = er.isf_z_odhadu_b243(None)
    assert est == [] and tl["stav"] == "nepodarilo_se"
    assert tl["overall_avg"] is None and tl["by_block"] == []
    html = _render({"isf_timeline": tl})
    assert "ISF se nepodařilo vypočítat" in html
    assert "Průměrný ISF" not in html


def test_isf_spolehlivost_podle_poctu_korekci_2026_10_03():
    """Dnes: „high" při > 7 SNÍMCÍCH. Nově podle KOREKCÍ z `isf_service`
    (blok použitelný od 5)."""
    est, tl = er.isf_z_odhadu_b243(_odhad({"rano": (1.5, 3), "vecer": (2.0, 6)},
                                          den=(1.8, 9)))
    podle = {e["time_block"]: e for e in est}
    assert podle["rano"]["confidence"] == "low" and podle["rano"]["samples"] == 3
    assert podle["vecer"]["confidence"] == "high"
    assert tl["stav"] == "ok" and tl["overall_avg"] == 1.8 and tl["pocet_korekci"] == 9
    html = _render({"isf_timeline": tl}, isf_estimates=est)
    assert "málo korekcí &#8212; orientační" in html and "dostatek korekcí" in html


@pytest.mark.parametrize("locale", ["cs", "en"])
def test_report_bez_vyzvy_k_davce_2026_10_03(locale):
    """Dnes: „Pro aktivaci: Podavejte korekcni bolusy bez jidla ±2h". Nově
    nikde (CZ i EN, všechny tři stavy); bez dat jen popis."""
    stavy = [er.isf_z_odhadu_b243(None),
             er.isf_z_odhadu_b243(_odhad({})),
             er.isf_z_odhadu_b243(_odhad({"rano": (1.5, 6)}, den=(1.5, 6)))]
    for est, tl in stavy:
        html = _render({"isf_timeline": tl}, locale=locale, isf_estimates=est)
        for zakaz in ("Podávejte korekční", "Give correction boluses",
                      "bývá ISF nižší", "vyšší rezistence", "za 4h"):
            assert zakaz not in html, (zakaz, tl["stav"])
    html = _render({"isf_timeline": stavy[1][1]}, locale=locale)
    assert ("ISF zatím nelze odhadnout" if locale == "cs"
            else "ISF cannot be estimated yet") in html


def test_isf_text_podle_kodu_isf_service_2026_10_03():
    """Text výpočtu = konstanty `isf_service` (okno 3 h, jídlo ≥ 3 h, …).
    Katalog překladů musí sedět na vykreslený text (jinak EN ukáže češtinu)."""
    assert rh.isf_vysvetleni_b243() == cs.REPORT_TEXTS["report.b24.isf_vysvetleni"]
    assert "za 3 h po korekci" in rh.isf_vysvetleni_b243()


# ═════════════════════════════════════════════════════════════════════════════
# B24.4 — souvislosti u hyp (ne příčiny)
# ═════════════════════════════════════════════════════════════════════════════

class _Res:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)


class _Db:
    def __init__(self, results):
        self._results = list(results)

    async def execute(self, *a, **k):
        return _Res(self._results.pop(0))


def _hypo_db(meals=(), rapid=(), cgm2h=(), hr=()):
    # pořadí prefetch: jídla, rychlé dávky (čas, U, meal_event_id), CGM, tep
    return _Db([[(m,) for m in meals], list(rapid), list(cgm2h), list(hr)])


def _hypo_radek(**kw) -> dict:
    ev = {"start": _ts(3 * 60).isoformat(), "start_local": "03:00",
          "start_date_local": "15.09.", "duration_min": 25, "nadir": 3.3,
          "level": 1, "nocturnal": True, "hour": 3, "recovery_time_min": None}
    ev.update(kw)
    return ev


def test_hypo_souvislosti_bez_kauzalnich_stitku_2026_10_03():
    """Model: hypo 3:00 po odpoledním sportu, rychlý IOB 0,2 U. Dnes
    „Bazalni preucinek" („Bazal") a „Priciny:". Nově „Noc, nízký rychlý
    aktivní inzulin — příčina neurčena (bazál, pohyb, alkohol…)"."""
    ev = {"start": _ts(3 * 60).isoformat(), "nocturnal": True,
          "iob_2h_before": 0.3, "iob_pri_zacatku": 0.2}
    asyncio.run(er._add_hypo_root_cause([ev], _hypo_db(), 1, 2.0))
    assert ev["root_cause"] == "Bazalni preucinek"
    assert ev["souvislost"]["iob_pri_zacatku"] == 0.2
    assert ev["souvislost"]["noc"] is True
    html = _render({"hypo_count": 1, "hypo_events": [_hypo_radek(**ev)]})
    assert ("Noc, nízký rychlý aktivní inzulin &#8212; příčina neurčena "
            "(bazál, pohyb, alkohol&#8230;)") in html
    assert "Souvislosti u hyp (ne příčiny):" in html
    assert "Souvislost (ne příčina)" in html
    for zakaz in ("Příčiny:", "rule-based", "Klasifikace příčin", "Overcorrection",
                  ">Bazál<", "jistota:", "Hypo ze stackingu"):
        assert zakaz not in html, zakaz
    en = _render({"hypo_count": 1, "hypo_events": [_hypo_radek(**ev)]}, locale="en")
    assert "Night, low rapid active insulin" in en
    assert "Context of hypos (not causes):" in en


def test_bez_isf_pravidlo_se_nepouzije_2026_10_03():
    """Dnes: bez odhadu ISF záloha 0,85 ⇒ 2,5 × 0,85 > 4,5 − 3,9 ⇒
    „Overcorrection". Nově pravidlo bez ISF neplatí."""
    ev = {"start": _ts(12 * 60).isoformat(), "nocturnal": False, "iob_2h_before": 2.5}
    db = _hypo_db(meals=[_ts(12 * 60 - 300)], cgm2h=[(_ts(12 * 60 - 120), 4.5)])
    asyncio.run(er._add_hypo_root_cause([ev], db, 1, 2.0, isf_pro_udalost=lambda e: None))
    assert ev["root_cause"] != "Overcorrection"
    assert ev["souvislost"]["isf_pouzit"] is None
    ev2 = {"start": _ts(12 * 60).isoformat(), "nocturnal": False, "iob_2h_before": 2.5}
    db2 = _hypo_db(meals=[_ts(12 * 60 - 300)], cgm2h=[(_ts(12 * 60 - 120), 4.5)])
    asyncio.run(er._add_hypo_root_cause([ev2], db2, 1, 2.0, isf_pro_udalost=lambda e: 0.85))
    assert ev2["root_cause"] == "Overcorrection" and ev2["souvislost"]["isf_pouzit"] == 0.85


def test_iob_pri_zacatku_hypa_je_hlavni_2026_10_03():
    """Dnes rozhodoval IOB 2 h PŘED (0,2 ⇒ „nízký"). Nově aktivní inzulin
    V OKAMŽIKU začátku (1,2 U ⇒ noc s nízkým IOB to není)."""
    ev = {"start": _ts(3 * 60).isoformat(), "nocturnal": True,
          "iob_2h_before": 0.2, "iob_pri_zacatku": 1.2}
    asyncio.run(er._add_hypo_root_cause([ev], _hypo_db(), 1, 2.0))
    assert ev["root_cause"] != "Bazalni preucinek"
    # neznámý IOB při začátku ⇒ pravidlo se nepoužije (⛔ nebere se 2 h před)
    ev2 = {"start": _ts(3 * 60).isoformat(), "nocturnal": True,
           "iob_2h_before": 0.2, "iob_pri_zacatku": None}
    asyncio.run(er._add_hypo_root_cause([ev2], _hypo_db(), 1, 2.0))
    assert ev2["root_cause"] == "Nezjistena"


def test_korekce_pred_hypem_popis_z_dat_2026_10_03():
    """Text „korekce {X} U v 2 h před hypem při glykémii {Y}" (runbook)."""
    hypo = 12 * 60
    ev = {"start": _ts(hypo).isoformat(), "nocturnal": False,
          "iob_2h_before": 0.5, "iob_pri_zacatku": 0.8}
    db = _hypo_db(rapid=[(_ts(hypo - 90), 2.0, None), (_ts(hypo - 60), 1.0, 77)],
                  cgm2h=[(_ts(hypo - 90), 9.5)])
    asyncio.run(er._add_hypo_root_cause([ev], db, 1, 2.0))
    sv = ev["souvislost"]
    assert sv["korekce_2h_u"] == 2.0 and sv["davky_2h_u"] == 3.0
    assert sv["glykemie_pri_korekci"] == 9.5
    det = rh.hypo_souvislost_detail(dict(ev, m241_cgm_rise=None))
    assert "korekce bez jídla v 2 h před hypem: 2 U, glykemie při korekci 9,5 mmol/L" in det


# ═════════════════════════════════════════════════════════════════════════════
# B24.5 — „Inzulin ve dnech s nižším Wellness skóre"
# ═════════════════════════════════════════════════════════════════════════════

def test_ir_datum_v_zone_pacienta_2026_10_03():
    """Model: pozdní večeře 0:30 SELČ (= 22:30 UTC předchozího dne). Dnes
    `_me_ts.date()` ⇒ AUC k předchozímu dni. Nově ke správnému dni."""
    vecere = datetime(2026, 7, 16, 0, 30, tzinfo=PRAHA).astimezone(UTC)
    out = er.denni_auc_jidel_b245([(120.0, vecere), (None, vecere)])
    assert out == {"2026-07-16": 120.0}


def _ir(**kw) -> dict:
    d = {"ir_modifier": 18.0, "ir_method": "tdd_per_meal_auc",
         "good_days_used": 9, "bad_days_used": 6, "good_days_count": 9,
         "bad_days_count": 6, "min_dni": 5, "pruzkumne": True}
    d.update(kw)
    return d


def test_ir_text_bez_kauzality_2026_10_03():
    """Dnes: „Insulin Resistance Modifier … jste potreboval o X % vice
    inzulinu". Nově průzkumný ukazatel se štítky a „souvislost, ne příčina"."""
    html = _render({"ir_modifier_data": _ir()})
    assert "Inzulin ve dnech s nižším Wellness skóre" in html
    assert ("Ve dnech s Wellness &lt; 60 byla denní dávka na jednotku AUC jídel o 18 % "
            "vyšší než ve dnech &#8805; 60 (dní: 6 &#215; 9).") in html
    assert "<b>Souvislost, ne příčina:</b>" in html
    assert "průzkumné &#8212; souvislost, ne příčina" in html
    assert "interní ukazatel GlucoBite" in html
    for zakaz in ("potreboval", "Insulin Resistance Modifier", "Možná příčina"):
        assert zakaz not in html, zakaz
    en = _render({"ir_modifier_data": _ir()}, locale="en")
    assert "Insulin on lower-Wellness days" in en
    assert "18 % higher than on days" in en


def test_ir_malo_dat_pod_5_dni_2026_10_03():
    """Dnes číslo už od 3 dní ve skupině. Nově < 5 dní ⇒ „málo dat"."""
    html = _render({"ir_modifier_data": _ir(bad_days_used=4, bad_days_count=4)})
    assert "18 %" not in html
    assert "Málo dat &#8212; potřeba aspoň 5 dní v každé skupině" in html
    assert er.IR_MIN_DNI_B245 == 5


# ═════════════════════════════════════════════════════════════════════════════
# EN — nové texty bez češtiny
# ═════════════════════════════════════════════════════════════════════════════

def test_en_nove_texty_b24_bez_cestiny_2026_10_03():
    est, tl = er.isf_z_odhadu_b243(_odhad({"rano": (1.5, 6)}, den=(1.5, 6)))
    hypo = [_hypo_radek(root_cause=k, iob_pri_zacatku=0.4, iob_2h_before=0.6,
                        souvislost={"korekce_2h_u": 2.0, "glykemie_pri_korekci": 9.5,
                                    "jidlo_h_pred": 3.0})
            for k in rh.HYPO_SOUVISLOST_KRATCE]
    en = _render({"isf_timeline": tl, "hypo_count": len(hypo), "hypo_events": hypo,
                  "ir_modifier_data": _ir()}, locale="en", isf_estimates=est)
    texty = []
    for k in ("report.b24.isf_vysvetleni", "report.b24.hypo_noc",
              "report.b24.det_korekce", "report.b24.ir_auc"):
        assert cs.REPORT_TEXTS[k] not in en, k
    # žádný český fragment B24 v anglickém reportu
    for k, v in cs.REPORT_TEXTS.items():
        if k.startswith("report.b24.") and len(v) > 12 and v in en:
            texty.append(k)
    assert texty == []

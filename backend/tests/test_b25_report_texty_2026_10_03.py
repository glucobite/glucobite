"""⭐ B25 (3. 10. 2026, téma T11 část 2) — report: texty a výklad.

Runbook ``docs/audit-medicinsky-2026-10/RUNBOOK-PRO-AGENTA-2026-09-29.md``
oddíl „## B25":
  * B25.1 Wellness — trend HRV z průměru 3 nocí (část „dny s daty / bez hypo"
    čeká na rozhodnutí NOC-PRESKOCENO B21-2, ⛔ v noci se nedělala);
  * B25.2 korelace s pásmem nejistoty (Fisher), hlavní box jen jisté,
    🔬 „Sledujeme — zatím nejisté", stres × glykémie po dnech, Oura korelace
    z mezinárodního času v rozmezí a dnů s daty, titulky bez příčiny;
  * B25.3 ranní vzestup 3:00 → probuzení, jen dny bez jídla a hypa;
  * B25.4 rady k dávce pryč (ranní zátěž, banner recovery, bolus timing,
    „možná příčina" po snídani);
  * B25.5 diagnostické věty ⇒ popis dat (SpO₂, roky nemoci, ranní zátěž);
  * B25.6 chybné věty (MIDI, gramy, cíl posledního jídla, „systém se učí").

Každý test „dnes spadne → po opravě projde" (proti kódu před B25).
Názvy runbooku mají datum 2026_09_30; tady 2026_10_03.

Bez DB:
    python -m pytest tests/test_b25_report_texty_2026_10_03.py -q --noconftest
"""
from __future__ import annotations

import html as _html
import re
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from locales import cs, en
from routers import export_report as er
import routers.report_html as rh
from services import morning_strain_service as mss
from utils.i18n import translator

UTC = timezone.utc
PRAHA = ZoneInfo("Europe/Prague")


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


_CZ_MARKERS = re.compile(
    r"\b(probrat|lékařem|nedostatek|glykemie|glykemii|jídla|jídlo|dávky|dávka|"
    r"dávek|korekce|souvislost|příčina|průzkumné|skóre|probuzení|vzestup|"
    r"snídani|snídaně|vrcholu|nocí|prsten|zátěž|zatím|nejisté|sledujeme|"
    r"stres|denní|průměr|cíl|cíle|tvuj|tvem|nastavený|katalogu|porci|"
    r"neříká|dopadlo|bolusu|podaných|hodnocení|šedá|oranžová|okna|"
    r"spánek|hluboký|ranní|dní|počet)\b", re.IGNORECASE)


def _bez_diakritiky(text: str) -> str:
    """⭐ FIND-3420 (24. 11. 2026): záporné kontroly a značky češtiny hlídají
    text v OBOU tvarech (ASCII i s diakritikou). Po převodu 1.56.3 měly smíšené
    tvary („Tvuj nastavený cíl", „tvuj") ⇒ nehlídaly starý ani nový text."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", text)
                   if not unicodedata.combining(c))


def _visible(markup: str) -> str:
    body = re.sub(r"<style\b.*?</style>", " ", markup, flags=re.S)
    body = re.sub(r"<script\b.*?</script>", " ", body, flags=re.S)
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", body)))


def _lokal(dt_str: str) -> datetime:
    """'2026-09-15 06:15' v Praze ⇒ aware UTC."""
    return datetime.strptime(dt_str, "%Y-%m-%d %H:%M").replace(tzinfo=PRAHA).astimezone(UTC)


def _cgm(od: str, do: str, hodnota, krok: int = 5) -> list:
    """CGM řada po ``krok`` min; ``hodnota`` = číslo nebo funkce(minuta od začátku)."""
    t, konec = _lokal(od), _lokal(do)
    out, i = [], 0
    while t < konec:
        v = hodnota(i * krok) if callable(hodnota) else hodnota
        out.append(SimpleNamespace(timestamp=t, value=v))
        t += timedelta(minutes=krok)
        i += 1
    return out


PAT_IN = {
    "dawn": {"detected": True, "median": 1.8, "dni": 6, "avg_rise": 1.8},
    # r ≈ −0,22 z 16 dní (runbook B25.2) ⇒ „Sledujeme — zatím nejisté".
    "fable_corr": {"hrv_next_tbr": {"r": -0.22, "n": 16, "ci_low": -0.64, "ci_high": 0.31,
                                    "sila": "zatim_nejiste", "jiste": False}},
}

ADV = {
    "bolus_timing": {"buckets": {"very_early": 1, "early": 2, "optimal": 3, "with_meal": 4,
                                 "late": 2, "very_late": 1},
                     "avg_min": 8.0, "count": 13, "pred_jidlem_pct": 46.2},
    "po_snidani": {"dni": 8, "median_vrchol": 11.2, "median_min": 65},
    "tar_risk_blocks": [{"label": "Ráno", "hours": "06-12", "risk": "high", "tar_std_pct": 30.0,
                         "tar2_pct": 2.0, "tar1_pct": 30.0, "n": 900,
                         "porusene": [{"metrika": "nad_10_0", "hodnota": 30.0, "cil": 25}]}],
    "oura": {"available": True, "days": 20,
             "correlations": [{"label": "HRV a čas v rozmezí", "icon": "x", "r": 0.4, "n": 20,
                               "ci_low": -0.05, "ci_high": 0.72, "sila": "zatim_nejiste",
                               "jiste": False}],
             "spo2_screening": {"avg": 94.0, "classification": "low", "low_nights": 5,
                                "critical_nights": 3, "total_nights": 20, "osa_flag": True},
             "hrv_trend": {"avg_7d": 50, "cv_7d": 5, "trend": "stabilni", "latest": 48}},
    "morning_strain": {"available": True, "avg_score": 55, "high_risk_days": 3, "total_days": 10,
                       "days_with_unknown_components": 0, "daily": []},
    "dawn": {"okno": "03:00-probuzení", "dni": 6, "median": 1.8, "min": 0.2, "max": 3.1,
             "po_dnech": {}, "konec_okna": {"probuzeni": 2, "jidlo_davka": 3, "limit": 1},
             "vyrazeno": {}, "od_probuzeni": {"dni": 2, "median": 0.6},
             "detected": True, "avg_rise": 1.8, "baseline": 5.5, "dawn_avg": 7.3},
    "hypo_count": 2,
    "dawn_sleep_corr": {"has_enough_data": True, "n_pairs": 9, "r": -0.3, "ci_low": -0.8,
                        "ci_high": 0.45, "sila": "zatim_nejiste", "avg_dawn_rise": 1.1},
    "stress_cgm": {"r": 0.1, "n": 12, "ci_low": -0.5, "ci_high": 0.62, "sila": "zatim_nejiste",
                   "interpretation": "x",
                   "pairs": [{"date": f"2026-09-0{i}", "stress": 30 + i, "tir": 70 - i}
                             for i in range(1, 7)]},
    "wellness_scores": [{"date": "2026-09-20", "score": 70, "is_red_flag": False}],
    "eating_window": {"days_with_data": 10, "avg_first_meal_hour": 7.5,
                      "avg_last_meal_hour": 19.8, "avg_window_hours": 12.0,
                      "late_eating_days": 3, "early_eating_days": 2,
                      "daily_data": [{"date": "01.09", "last_meal_hour": 19.0},
                                     {"date": "02.09", "last_meal_hour": 20.5}]},
    "bolus_assistant": {"total_suggestions": 5, "confirmed": 3},
}
PROFIL = {"eating_window_end": 19.5, "dm1_years": 12, "diabetes_onset_date": "2014-01-01",
          "dm1_unawareness_risk": "zvýšené"}


def _render(locale: str = "cs", *, adv: dict | None = None, profil: dict | None = None) -> str:
    now = datetime.now(UTC)
    tok = er._report_locale_var.set(locale)
    try:
        patterns = er._detect_patterns(PAT_IN)
    finally:
        er._report_locale_var.reset(tok)
    advanced = {"user_profile": {"target_low": 3.9, "target_high": 10.0,
                                 **(PROFIL if profil is None else profil)},
                "tir_std_pct": 70.0, **(ADV if adv is None else adv), "patterns": patterns}
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(tir_percent=70.0, tbr1_percent=3.0, tar1_percent=27.0,
                             below_target_percent=3.0, total_readings=4000,
                             avg_glucose=8.5, sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(), advanced=advanced)
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


@pytest.fixture(scope="module")
def report_cs() -> str:
    return _render("cs")


@pytest.fixture(scope="module")
def report_en() -> str:
    return _render("en")


# ═════════════════════════════════════════════════════════════════════════════
# B25.1 — Wellness: trend HRV z průměru 3 nocí
# ═════════════════════════════════════════════════════════════════════════════

def test_hrv_trend_z_3_noci_2026_10_03():
    """Jedna špatná poslední noc (35 ms při průměru 50) ⇒ dřív „klesající"
    (poslední noc < 85 % průměru); nově průměr 3 nocí 45 ⇒ „stabilní"."""
    t = er.hrv_trend_3_noci([50, 50, 50, 50, 50, 50, 35])
    assert t["trend"] == "stabilni"
    assert t["avg_3_noci"] == 45.0
    assert t["latest"] == 35.0
    # tři špatné noci ⇒ klesající
    assert er.hrv_trend_3_noci([50, 50, 50, 50, 35, 35, 35])["trend"] == "klesajici"


def test_hrv_trend_malo_noci_je_malo_dat_2026_10_03():
    assert er.hrv_trend_3_noci([50, 50, 50, 50]) is None
    assert er.hrv_trend_3_noci([]) is None


def test_hrv_trend_vysvetlivka_ve_wellness_2026_10_03():
    src = (er.__file__.replace("export_report.py", "report_html.py"))
    text = open(src, encoding="utf-8").read()
    assert "průměr posledních 3 nocí proti 7dennímu průměru" in text
    assert cs.REPORT_TEXTS["report.b25.hrv_trend"].startswith("= průměr posledních 3 nocí")


# ═════════════════════════════════════════════════════════════════════════════
# B25.2 — korelace s pásmem nejistoty
# ═════════════════════════════════════════════════════════════════════════════

def test_korelace_model_r_minus_022_n16_2026_10_03():
    """Model runbooku: r −0,22, n = 16 ⇒ interval −0,64 až +0,31 ⇒ zatím nejisté."""
    lo, hi = er.interval_korelace(-0.22, 16)
    # runbook píše −0,64; přesně −0,6455 (zaokrouhlení) ⇒ tolerance setiny.
    assert -0.65 <= round(lo, 2) <= -0.64 and round(hi, 2) == 0.31
    assert er.sila_korelace(lo, hi) == "zatim_nejiste"


def test_korelace_s_nejistotou_sila_a_jistota_2026_10_03():
    xs = list(range(40))
    ys = [x + (3 if x % 2 else -3) for x in xs]          # silná kladná, n = 40
    k = er.korelace_s_nejistotou(xs, ys)
    assert k["n"] == 40 and k["r"] > 0.9
    assert k["ci_low"] > 0.7 and k["sila"] == "silna" and k["jiste"] is True
    k16 = er.korelace_s_nejistotou(xs[:16], ys[:16])     # n < 30 ⇒ nikdy hlavní box
    assert k16["jiste"] is False
    assert er.korelace_s_nejistotou([1, 2, 3], [3, 2, 1])["r"] is None   # málo párů
    assert er.korelace_s_nejistotou([1] * 10, list(range(10)))["r"] is None  # bez rozptylu


def test_korelace_hlavni_box_jen_jiste_2026_10_03(report_cs):
    """Dřív: r −0,22, n = 16 ⇒ karta „HRV předpovídá zítřejší den" v hlavním
    boxu. Nově jen v 🔬 „Sledujeme — zatím nejisté" s r, intervalem a n."""
    pat = er._detect_patterns(PAT_IN)
    hrv = [p for p in pat if p.get("korelace")]
    assert len(hrv) == 1 and hrv[0]["sledujeme"] is True
    text = _visible(report_cs)
    assert "Sledujeme — zatím nejisté" in text
    assert "r -0,22 (95% interval -0,64; +0,31), n = 16 dní — zatím nejisté" in text
    assert _bez_diakritiky("HRV předpovídá") not in _bez_diakritiky(text)
    # hlavní box tu korelaci NEMÁ (titulek je jen v seznamu Sledujeme)
    # 🟡 R2-d (7. 10. 2026, T-35): nadpis boxu vyká („Vzorce ve vašich datech")
    assert _bez_diakritiky("Vzorce v tvých datech") not in _bez_diakritiky(text)
    hlavni = text.split("Vzorce ve vašich datech")[-1].split("Sledujeme")[0] \
        if "Vzorce ve vašich datech" in text else ""
    assert _bez_diakritiky("HRV a následující den") not in _bez_diakritiky(hlavni)


def test_korelace_jista_jde_do_hlavniho_boxu_2026_10_03():
    k = {"r": -0.8, "n": 40, "ci_low": -0.89, "ci_high": -0.65, "sila": "stredni", "jiste": True}
    pat = er._detect_patterns({"fable_corr": {"hrv_next_tbr": k}})
    assert pat[0]["sledujeme"] is False
    # RUN5-NAL-4 (3. 11. 2026): české texty `report.*` desetinnou čárkou.
    assert "95% interval -0,89 až -0,65" in pat[0]["text"]
    assert "střední" in pat[0]["text"]


def test_korelace_bez_kauzalnich_slov_2026_10_03():
    zakazane = ("předpovídá", "opožděné po-výkonové", "Rozhoduje", "čekej horší",
                "Po aktivnějším dní", "Nižší regenerace =", "Kvalita spánku před",
                "predicts", "delayed post-exercise", "Expect less stable", "matters more")
    for kat in (cs.MESSAGES, en.MESSAGES):
        for k in ("hrv", "steps", "weekly", "sleep"):
            t = kat[f"report.pattern.{k}.title"] + " " + kat[f"report.pattern.{k}.text"]
            for z in zakazane:
                assert _bez_diakritiky(z) not in _bez_diakritiky(t), (k, z)
    tr = translator("cs")
    assert "souvislost, ne příčina" in tr("report.pattern.hrv.text", r=-0.4, days=40)
    assert "an association, not a cause" in translator("en")("report.pattern.steps.text",
                                                            r=0.4, days=40)


def test_stres_po_dnech_n_jsou_dny_2026_10_03():
    """Dřív páry bodů ±7,5 min (tisíce „párování"); nově denní průměr stresu ×
    denní čas v rozmezí 3,9–10 z dnů s ≥ 70 % dat, n = dny."""
    garmin, cgm_body = [], []
    for d in range(10):
        den = f"2026-09-{d + 1:02d}"
        for h in range(8, 20):
            garmin.append((_lokal(f"{den} {h:02d}:00"), 20 + 5 * d))
        # den d: čím vyšší stres, tím víc času nad 10 (aby r nebylo None)
        cgm_body += [(r.timestamp, r.value) for r in
                     _cgm(f"{den} 00:00", f"{den} 23:59", lambda m, d=d: 12.0 if m < d * 100 else 6.0)]
    # 11. den má stres, ale jen 2 h CGM ⇒ den bez dat ⇒ nepočítá se
    garmin.append((_lokal("2026-09-11 10:00"), 99))
    cgm_body += [(r.timestamp, r.value) for r in _cgm("2026-09-11 08:00", "2026-09-11 10:00", 6.0)]
    out = er.stres_tir_po_dnech(garmin, cgm_body)
    assert out["n"] == 10
    assert len(out["pairs"]) == 10 and out["jednotka"] == "dni"
    assert out["r"] is not None and out["r"] < 0
    assert out["ci_low"] is not None and out["sila"] in (
        "zatim_nejiste", "slaba", "stredni", "silna")


def test_oura_korelace_mezinarodni_tir_a_dny_s_daty_2026_10_03():
    """Dřív TIR za cílem pacienta, dny s jediným čtením a jen |r| > 0,25.
    Nově `tir_std_percent` jen ze dnů s ≥ 70 % dat a všechny korelace."""
    noci, tir = [], []
    for d in range(12):
        den = date(2026, 9, 1) + timedelta(days=d)
        noci.append(SimpleNamespace(date=den, score=60 + d, temperature_deviation=0.0,
                                    average_heart_rate=55.0 + (d % 3), average_hrv=40.0 + d))
        tir.append({"date": str(den), "tir_percent": 10.0, "tir_std_percent": 50.0 + d,
                    "coverage_pct": 95.0 if d < 10 else 20.0})
    out = er.oura_korelace(noci, tir, [])
    hrv = [k for k in out if k["label"] == "HRV a čas v rozmezí"][0]
    assert hrv["n"] == 10                     # dny 11 a 12 bez dat (pokrytí 20 %)
    assert hrv["r"] == 1.0                    # z mezinárodního TIR (50+d), ne z 10 %
    assert all("→" not in k["label"] for k in out)
    tep = [k for k in out if k["label"] == "Klidový tep a čas v rozmezí"][0]
    assert abs(tep["r"]) < 0.25               # slabá korelace se ukáže (nic nezmizí)


def test_oura_korelace_v_reportu_s_intervalem_2026_10_03(report_cs):
    text = _visible(report_cs)
    assert "(kladná, zatím nejisté; 95% interval -0,05; +0,72)" in text
    assert _bez_diakritiky("zobrazeny pouze korelace") not in _bez_diakritiky(text)


def test_stres_v_reportu_po_dnech_2026_10_03(report_cs):
    text = _visible(report_cs)
    assert "12 dní" in text
    assert _bez_diakritiky("párování") not in _bez_diakritiky(text.split("Stres a čas v rozmezí")[1][:600])
    assert _bez_diakritiky("změnit lékaři") not in _bez_diakritiky(text)
    assert _bez_diakritiky("klinicky relevantní |") not in _bez_diakritiky(text)


# ═════════════════════════════════════════════════════════════════════════════
# B25.3 — ranní vzestup 3:00 → probuzení, jen dny bez jídla
# ═════════════════════════════════════════════════════════════════════════════

def test_cas_probuzeni_oura_health_connect_zadny_2026_10_03():
    den = date(2026, 9, 19)
    noc = (_lokal("2026-09-18 23:10"), _lokal("2026-09-19 08:40"), "oura")
    zdrimnuti = (_lokal("2026-09-19 06:00"), _lokal("2026-09-19 07:00"), "jiný")
    # víc zdrojů ⇒ ten, který pokrývá 03:00 (a je delší)
    assert er.vyber_cas_probuzeni([zdrimnuti, noc], den, PRAHA) == noc[1]
    # žádný zdroj (Health Connect dnes konec spánku neukládá) ⇒ None
    assert er.vyber_cas_probuzeni([], den, PRAHA) is None
    # spánek, který skončil včera, k dnešku nepatří
    assert er.vyber_cas_probuzeni([noc], date(2026, 9, 20), PRAHA) is None


def test_ranni_vzestup_snidane_se_nepocita_2026_10_03():
    """Model 1: noc rovně 5,5, snídaně 6:15 a vrchol 9,5 ⇒ dřív „Dawn fenomén
    detekován" (okno 04–08 obsahovalo snídani); nově okno končí jídlem ⇒
    vzestup ~0 a nic „detekováno". Se známým probuzením 7:00 (po snídani)
    se den nepočítá vůbec (jídlo v okně)."""
    def krivka(m):  # od 00:00: rovně 5,5 do 6:15, pak k 9,5
        return 5.5 if m < 375 else min(9.5, 5.5 + (m - 375) / 10 * 4.0)
    cgm = _cgm("2026-09-15 00:00", "2026-09-15 10:00", krivka)
    snidane = [_lokal("2026-09-15 06:15")]
    stare = er.detect_dawn_phenomenon(cgm)
    assert stare["detected"] is True              # dnešní (chybné) chování
    nove = er.ranni_vzestup(cgm, snidane)
    assert nove["dni"] == 1 and abs(nove["median"]) < 0.05
    assert nove["detected"] is False
    assert nove["konec_okna"]["jidlo_davka"] == 1
    s_probuzenim = er.ranni_vzestup(cgm, snidane, {date(2026, 9, 15): _lokal("2026-09-15 07:00")})
    assert s_probuzenim["dni"] == 0 and s_probuzenim["vyrazeno"]["jidlo_v_okne"] == 1


def test_ranni_vzestup_sobota_probuzeni_oura_2026_10_03():
    """Model 2: sobota, probuzení 8:40 (Oura), snídaně 9:30 ⇒ okno 3:00 → 8:40
    (dřív končilo v 8:00 / 7:00) + zvlášť 8:40 → 9:30."""
    def krivka(m):  # 03:00 = 180 min: 5,0, lineárně +1,0 mmol/l za hodinu do 8:40
        return 5.0 + max(0, min(m, 520) - 180) / 60.0
    cgm = _cgm("2026-09-19 00:00", "2026-09-19 11:00", krivka)
    out = er.ranni_vzestup(cgm, [_lokal("2026-09-19 09:30")],
                           {date(2026, 9, 19): _lokal("2026-09-19 08:40")})
    assert out["dni"] == 1 and out["konec_okna"]["probuzeni"] == 1
    # 3:00 → 8:40 = 5 h 40 min ⇒ vzestup ~ +5,4 (krajní 15min průměry)
    assert 5.0 < out["median"] < 5.7
    assert out["od_probuzeni"]["dni"] == 1


def test_ranni_vzestup_bez_jidla_a_hypa_2026_10_03():
    cgm = _cgm("2026-09-16 00:00", "2026-09-16 08:00", 5.0)
    # noční hypo v 1:00 ⇒ den se nepočítá (odraz po hypu)
    out = er.ranni_vzestup(cgm, [], hypo_zacatky=[_lokal("2026-09-16 01:00")])
    assert out["dni"] == 0 and out["vyrazeno"]["nocni_hypo"] == 1
    # rychlá dávka ve 4:00 ⇒ okno 3:00–4:00 < 2 h ⇒ nepočítá se
    out2 = er.ranni_vzestup(cgm, [_lokal("2026-09-16 04:00")])
    assert out2["dni"] == 0 and out2["vyrazeno"]["kratke_okno"] == 1
    # bez událostí ⇒ okno do 7:00
    out3 = er.ranni_vzestup(cgm, [])
    assert out3["dni"] == 1 and out3["konec_okna"]["limit"] == 1


def test_ranni_vzestup_v_reportu_popisne_2026_10_03(report_cs):
    text = _visible(report_cs)
    assert "Ranní vzestup (3:00 → probuzení): medián +1,8 mmol/L, dní bez jídla: 6" in text
    assert "Od probuzení do prvního jídla: medián +0,6" in text
    assert _bez_diakritiky("Dawn phenomenon detekován") not in _bez_diakritiky(text)
    assert _bez_diakritiky("nejčistší ukazatel") not in _bez_diakritiky(text) and "basal insulin titration" not in text
    assert "Baseline 02-04h" not in text


# ═════════════════════════════════════════════════════════════════════════════
# B25.4 — rady k dávce pryč
# ═════════════════════════════════════════════════════════════════════════════

_RADY = ("Konzervativní dávkování", "Konzervativni dávkování", "opatrnější bolus",
         "opatrnejsi bolus", "opatrnejsi dávkování", "nemocensky režim", "optimum",
         "ideálních", "idealnich", "nedostatečný/zpožděný bolus",
         "nedostatecny/zpozdeny", "opatrnější korekc")


def test_ranni_zatez_bez_davkovani_2026_10_03():
    """Model: ranní zátěž „high" ⇒ dřív „Konzervativní dávkování"; nově
    „Náročnější den — častěji se koukni na glykémii"."""
    assert mss.RISK_TIPS["high"].startswith("Náročnější den — častěji se koukni na glykémii")
    texty = " ".join(list(mss.RISK_TIPS.values()) + [lbl for _t, _l, lbl in mss.RISK_LEVELS])
    for z in _RADY:
        assert _bez_diakritiky(z.lower()) not in _bez_diakritiky(texty.lower()), z
    assert "davk" not in _bez_diakritiky(texty.lower())


def test_banner_recovery_bez_rady_k_davce_2026_10_03():
    for kat in (cs.MESSAGES, en.MESSAGES):
        t = kat["alert.recovery_low.v1"].lower()
        assert "korekc" not in t and "correction" not in t and "opatrn" not in t
        assert "cautious" not in t


def test_po_snidani_popis_2026_10_03():
    jidla = [(_lokal("2026-09-15 07:00"), 11.0, 60), (_lokal("2026-09-15 10:30"), 14.0, 90),
             (_lokal("2026-09-16 06:30"), 12.0, 70), (_lokal("2026-09-16 13:00"), 15.0, 40),
             (_lokal("2026-09-17 08:00"), None, None)]
    out = er.po_snidani_popis(jidla)
    assert out == {"dni": 2, "median_vrchol": 11.5, "median_min": 65}
    assert er.po_snidani_popis([]) == {"dni": 0, "median_vrchol": None, "median_min": None}


def test_report_bez_rad_k_davce_cz_en_2026_10_03(report_cs, report_en):
    """Strážní test „text tam není" (CZ i EN)."""
    for markup in (report_cs, report_en):
        text = _visible(markup)
        for z in _RADY + ("Optimalne nacasovanych", "Optimally timed", "% ideál",
                          "Možná příčina: Dawn", "insufficient/delayed"):
            assert _bez_diakritiky(z.lower()) not in _bez_diakritiky(text.lower()), z
    t = _visible(report_cs)
    assert "Po snídani bývá vysoko — medián vrcholu: 11,2 mmol/L" in t
    assert "Bolusů podaných před jídlem (popis, ne hodnocení)" in t
    assert "After breakfast glucose tends to be high" in _visible(report_en)


# ═════════════════════════════════════════════════════════════════════════════
# B25.5 — diagnostické věty ⇒ popis dat
# ═════════════════════════════════════════════════════════════════════════════

def test_diagnosticke_vety_pryc_2026_10_03(report_cs, report_en):
    """Model: posunutý prsten, 3 noci SpO₂ < 93 % ⇒ dřív „může souviset se
    spánkovou apnoe… Neléčená OSA zhoršuje…"; nově popis + „není určen
    k diagnostice". Strážní test: „OSA zhoršuje", „unawareness", „gastropar",
    „predikovaná kvalita"."""
    for markup in (report_cs, report_en):
        text = _visible(markup).lower()
        for z in ("osa zhoršuje", "osa zhorsuje", "unawareness", "gastropar",
                  "predikovaná kvalita", "predikovana kvalita", "⚠ osa",
                  "predicted quality", "untreated osa"):
            assert _bez_diakritiky(z) not in _bez_diakritiky(text), z
    t = _visible(report_cs)
    assert "SpO2 pod 93 %: 3 z 20 nocí (Oura)" in t
    assert "interní ukazatel GlucoBite (zátěž podle teploty" in t
    assert "Trvání DM1" in t


def test_diagnosticke_klice_z_katalogu_pryc_2026_10_03():
    for kat in (cs.REPORT_TEXTS, en.REPORT_TEXTS):
        vse = " ".join(kat.values()).lower()
        for z in ("gastropar", "unawareness", "osa zhoršuje", "predikovana kvalita",
                  "untreated osa"):
            assert _bez_diakritiky(z) not in _bez_diakritiky(vse), z


# ═════════════════════════════════════════════════════════════════════════════
# B25.6 — chybné věty
# ═════════════════════════════════════════════════════════════════════════════

def test_chybne_vety_pryc_cz_en_2026_10_03(report_cs, report_en):
    """Model: jídlo A 4 U/30 g (90 % v cíli), jídlo B 2 U/30 g (vrchol 14) ⇒
    dřív B „lepší kompenzace" (nižší MIDI). Nově MIDI bez hodnocení."""
    for markup in (report_cs, report_en):
        text = _visible(markup).lower()
        for z in ("nižší = lepší kompenzace", "lower = better compensation",
                  "nezaznamenava gramy", "does not record grams",
                  "17:00 (výchozí", "riziko 21:00", "risk 21:00", "cíl 20:00",
                  "target 20:00", "systém se učí z výsledku", "learns from outcomes",
                  "zlepsuje s kazdym jídlem"):
            assert _bez_diakritiky(z) not in _bez_diakritiky(text), z
    t = _visible(report_cs)
    assert "MIDI = dávka na porci jídla (relativní, interní ukazatel GlucoBite)" in t
    assert "Jídla mohou mít v katalogu gramy sacharidů na porci" in t
    # 🟡 R2-d (7. 10. 2026, T-35): report vyká („Vas nastaveny cil", „vasich jidel")
    assert "Váš nastavený cíl posledního jídla (konec stravovacího okna v profilu): 19:30." in t
    assert "Návrh vychází z historie vašich jídel." in t
    assert _bez_diakritiky("Tvůj nastavený cíl") not in _bez_diakritiky(t) and _bez_diakritiky("tvých jídel") not in _bez_diakritiky(t)


def test_cil_posledniho_jidla_bez_profilu_neni_2026_10_03():
    t = _visible(_render("cs", profil={}))
    assert "Konec stravovacího okna není v profilu nastavený" in t
    # 🟡 R2-d (7. 10. 2026, T-35): vykání — hlídá obě znění
    assert _bez_diakritiky("Tvůj nastavený cíl") not in _bez_diakritiky(t) and _bez_diakritiky("Váš nastavený cíl") not in _bez_diakritiky(t)


# ═════════════════════════════════════════════════════════════════════════════
# Anglický report bez nových českých fragmentů
# ═════════════════════════════════════════════════════════════════════════════

def test_en_report_b25_bez_cestiny_2026_10_03(report_en):
    text = _visible(report_en)
    # FIND-3420: značky bez diakritiky proti textu bez diakritiky (oba tvary)
    vzor = re.compile(_bez_diakritiky(_CZ_MARKERS.pattern), re.IGNORECASE)
    hits = sorted({m.group(0) for m in vzor.finditer(_bez_diakritiky(text))})
    assert hits == []


def test_b25_klice_cs_en_2026_10_03():
    b25 = [k for k in cs.REPORT_TEXTS if k.startswith("report.b25.")]
    assert len(b25) >= 40
    assert set(b25) == {k for k in en.REPORT_TEXTS if k.startswith("report.b25.")}
    for k in b25:
        assert cs.REPORT_TEXTS[k] != en.REPORT_TEXTS[k], k

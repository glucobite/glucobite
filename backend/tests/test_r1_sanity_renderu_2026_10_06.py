"""⭐ R-1.T (6. 10. 2026) — sanity test na renderu reportu pro lékaře.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-R-1-TEXTY-REPORTU-2026-10-06.md``
oddíl „### R-1.T" + příloha A. Kontroluje INVARIANTY 1–12 (vztahy mezi čísly
a přítomnost / nepřítomnost vět), ⛔ ne konkrétní znění — test musí přežít
přeformulování textů v R-1.1 až R-1.9.

Dvě vrstvy:

1. **bez DB** — ``rh._build_html`` s bohatými syntetickými daty. CGM řada
   (14 dní po 5 min, deterministická) se prožene TÝMIŽ čistými funkcemi
   ``export_report`` jako v produkci (bloky dne, hypo / TAR epizody, semafory),
   ostatní sekce ``advanced`` jsou ručně podle zadání. 3 nastavení cíle
   (vlastní 3,6–9,0 / vlastní 4,4–8,0 / standard 3,9–10,0) × CZ + EN.
2. **s DB** (``@pytest.mark.db``) — celá cesta ``rh._build_report_artifact``
   se seedem z přílohy A (data i z dneška). Lokálně se nepustí (bez DB),
   pustí ji auditor v sandboxu. Invarianty 2 a 3 jsou jen tady.

Invarianty, které dnes (HEAD = R-1.0) padají, mají
``pytest.mark.xfail(strict=True, reason="R-1.x")`` — x = bod, který je opraví.
⭐ Každý bod R-1.x ve svém commitu odstraní xfail svého invariantu (strict ⇒
jinak XPASS = chyba). ⛔ Report popisuje data — test nic nepočítá jinak než
produkce a nesahá na výpočet dávky, IOB ani alarmy.
"""
from __future__ import annotations

import html as _html
import math
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from routers import export_report as er
import routers.report_html as rh
from services import denni_okna
from services import glucose_stats as gs

UTC = timezone.utc

# ═════════════════════════════════════════════════════════════════════════════
# Modelová data (bez DB)
# ═════════════════════════════════════════════════════════════════════════════

#: Konec období (pevné datum ⇒ deterministický render). 14 dní před ním.
_KONEC = datetime(2026, 10, 5, 22, 0, tzinfo=UTC)          # 6. 10. 00:00 Praha
_DNI = 14

#: (název, dolní mez, horní mez)
NASTAVENI = [
    ("vlastni_3_6", 3.6, 9.0),
    ("vlastni_4_4", 4.4, 8.0),
    ("standard", 3.9, 10.0),
]
LOCALES = ["cs", "en"]


def _hodnota(t_local: datetime) -> float:
    """Deterministická glykémie podle lokálního času (vzor přílohy A)."""
    hour = t_local.hour + t_local.minute / 60
    v = 7.6 + 2.6 * math.sin((hour - 6) / 24 * 2 * math.pi)
    d = t_local.day
    if 2 <= hour < 3:                       # noc: mezi 3,6 a 3,9 (pod 3,9, ne pod 3,6)
        v = 3.75
    if d % 3 == 0 and 3.0 <= hour < 3.5:    # noc: pod 3,0 (L2)
        v = 2.8
    if d % 2 == 0 and 23.0 <= hour < 23.5:  # pozdní večer: 3,7
        v = 3.7
    if d % 2 == 1 and 22.0 <= hour < 22.75:  # pozdní večer: nad cílem
        v = 11.2
    if d % 4 == 0 and 10.0 <= hour < 10.5:  # den: 3,7
        v = 3.7
    if d % 7 == 0 and 16.0 <= hour < 16.5:  # den: pod 3,6
        v = 3.3
    if 13.0 <= hour < 14.0:                 # den: TAR2 epizoda každý den
        v = 14.6
    if 18.5 <= hour < 19.25:                # den: TAR1 epizoda každý den
        v = 11.5
    return round(v + 0.05 * math.sin(t_local.minute), 2)


def _cgm_rows() -> list:
    od = _KONEC - timedelta(days=_DNI)
    rows, t = [], od
    while t < _KONEC:
        rows.append(SimpleNamespace(timestamp=t, value=_hodnota(er.to_local(t))))
        t += timedelta(minutes=5)
    return rows


def _mesic(label: str, tir: float) -> dict:
    return {"has_data": True, "month_label": label, "tir": tir, "gmi": 7.0, "cv": 33.0,
            "avg_glucose": 8.0, "tdd": 50.0, "hypo_count": 2, "low_coverage": False,
            "coverage_pct": 95.0}


def _data(lo: float, hi: float, locale: str = "cs") -> er.ReportDataResponse:
    rows = _cgm_rows()
    values = [r.value for r in rows]
    vahy = gs.vahy_casem([r.timestamp for r in rows])
    pasma = gs.glucose_band_percentages(values, tir_low=lo, tir_high=hi, vahy=vahy)
    std = gs.glucose_band_percentages(values, tir_low=3.9, tir_high=10.0, vahy=vahy)
    avg, sd, cv = gs.mean_sd_cv(values, vahy=vahy)
    tir_std = round(std["tir"], 1)

    night = er._calc_block_stats(rows, *denni_okna.NOC, tir_low=lo, tir_high=hi, vahy=vahy)
    late = er._calc_block_stats(rows, *denni_okna.POZDNI_VECER, tir_low=lo, tir_high=hi,
                                vahy=vahy)
    day = er._calc_block_stats(rows, *denni_okna.DEN_BEZ_POZDNIHO_VECERA, tir_low=lo,
                               tir_high=hi, vahy=vahy)
    hypo_ev = er.detect_hypo_events(rows)
    l2 = er.detect_hypo_events_uroven2(rows)
    night.update(er._calc_night_safety(rows, [], denni_okna.NOC, hypo_ev, l2))
    late.update(er._calc_night_safety(rows, [], denni_okna.POZDNI_VECER, hypo_ev, l2))
    tar_ep, tar_ep_cil = er.hyper_epizody_dve_meritka(rows, hi)

    adv: dict = {
        "user_profile": {"target_low": lo, "target_high": hi, "weight_kg": 84.0,
                         "height_cm": 180.0, "age_group": "dospeli",
                         "eating_window_start": 8.0, "eating_window_end": 19.0},
        "tir_std_pct": tir_std,
        "night_stats": night, "day_stats": day, "late_evening_stats": late,
        "hypo_events": hypo_ev, "hypo_count": len(hypo_ev),
        "hypo_nocturnal": sum(1 for e in hypo_ev if e["nocturnal"]),
        "hypo_events_l2": l2, "hypo_level2": len(l2),
        "hypo_stats": er.hypo_frekvence_za_tyden_mereni(len(hypo_ev), len(l2), _DNI, 100.0),
        "hypo_risk_blocks": er._calc_hypo_risk_blocks(rows, _DNI),
        "tar_risk_blocks": er._calc_tar_risk_blocks(rows, tir_high=hi, days=_DNI),
        "tar_episodes": tar_ep,
        "tar_episodes_cil": tar_ep_cil,
        "tar_episodes_cil_hranice": hi if tar_ep_cil is not None else None,
        # předchozí kalendářní měsíc se STEJNÝM mezinárodním TIR jako období
        "trend": {"has_historical": True, "tir_scale": {"low": 3.9, "high": 10.0},
                  "monthly": [_mesic("2026-08", tir_std), _mesic("2026-09", tir_std),
                              _mesic("2026-10", tir_std)]},
        # stravovací okno: korelace „bez souvislosti", bez noční hyperglykémie
        "eating_window": {
            "days_with_data": 14, "avg_first_meal_hour": 7.5, "avg_last_meal_hour": 18.2,
            "avg_window_hours": 10.7, "late_eating_days": 0,
            "late_meal_night_hyper_pct": 0.0, "late_meal_night_hyper_pct_d86": 0.0,
            "workday_last_meal_hour": 18.0, "weekend_last_meal_hour": 18.5,
            "night_cgm_correlation_r": 0.05, "night_cgm_correlation_n": 14,
            "night_cgm_early_avg": 7.4, "night_cgm_late_avg": 7.5,
            "night_correction_count": 0, "excluded_days_first": 0,
            "daily_data": [{"date": f"2026-09-{d:02d}", "first_meal_hour": 7.5,
                            "last_meal_hour": 18.0 + (d % 3) * 0.2} for d in range(22, 30)],
        },
        # pracovní dny × víkend: rozdíl TIR 0,0 a glykémie 0,1
        "weekday_weekend": {
            "weekday_stats": {"day_count": 10, "tir_percent": tir_std, "avg_cgm": 8.0,
                              "cv_percent": 30.0, "avg_tdd": 50.0},
            "weekend_stats": {"day_count": 4, "tir_percent": tir_std, "avg_cgm": 8.1,
                              "cv_percent": 31.0, "avg_tdd": 50.0},
            "weekday_weekend_diff": {"tir_diff": 0.0, "cgm_diff": 0.1},
        },
        # kroky > 1 000
        "exercise_tar": {
            "available": True, "exercise_tar_count": 3, "exercise_day_count": 9,
            "exercise_evaluable_days": 9, "exercise_tar_pct": 33.3,
            "step_days_pct": 100.0, "steps_threshold": 7500, "tir_high": hi,
            "hr_active_days": 2, "avg_steps_30d": 7836, "relative_threshold": 10186,
            "delayed_tar_count": 1, "tar_details": [],
        },
        # spánek × ranní glykémie r = −0,45, n = 15
        "sleep_cgm": {"available": True, "r": -0.45, "n": 15, "nights_with_data": 15,
                      "avg_sleep": 7.1,
                      "interpretation": rh.translator(locale)("report.sleep.delsi_nizsi_d6"),
                      "pairs": [{"date": f"2026-09-{d:02d}", "sleep_hours": 6.0 + d % 3,
                                 "morning_cgm": 7.0 + d % 2} for d in range(15, 30)]},
        "activity_cgm": {"available": True, "r": 0.12, "n": 14, "avg_steps": 7836,
                         "interpretation": rh.translator(locale)("report.correlation.none"),
                         "pairs": [{"date": f"2026-09-{d:02d}", "steps": 6000 + 300 * d,
                                    "tir": 60.0 + d % 5} for d in range(16, 30)]},
        # HbA1c v záznamech, ale ne v profilu (``gmi_hba1c_delta`` = z profilu ⇒ chybí)
        "hba1c_trend": {"available": True, "count": 1, "latest": 7.1, "trend": "stable",
                        "readings": [{"date": "2026-09-30", "value": 7.1}]},
        "gmi_lab_hba1c": {"lab_hba1c_pct": 7.1, "lab_date": "2026-09-30", "gmi_pct": 7.0,
                          "gmi_mmolmol": 53.0, "delta_pct": -0.1},
        # noční TBR 4,5 % ≥ cíl 4 % ⇒ karta „Bazál a noční hypoglykémie" (N-12)
        "basal_nocturnal": {"has_basal": True, "noc_tbr": 4.5, "med_hour": 21,
                            "units_per_day": 18.0, "spread_h": 0.5},
        # rychlé dávky bez známého IOB ⇒ sekce „Dávka na dávku" s „málo dat"
        "stacking_stats": {"has_data": False, "doses_unknown_iob": 40, "doses_with_iob": 0},
        "bolus_assistant": {"total_suggestions": 12, "confirmed": 8, "meals_evaluated": 10,
                            "meals_successful": 6, "meal_success_rate_pct": 60.0,
                            "pizza_meal_count": 0, "confidence_breakdown": {"high": 8}},
        "nutrition_sources": {"total_meals": 42, "with_carbs": 30, "without_carbs": 12,
                              "carbs_pct": 71.4},
        "meal_auc_ranking": [
            {"meal_name": "Pizza", "auc_value": 420.0, "peak_value": 13.2, "peak_time_min": 95,
             "bolus_timing_min": 5, "bolus_u": 8.0, "doses_text": "8.0U", "effective_icr": 1.1,
             "timestamp": "2026-10-03"},
            {"meal_name": "Ovesna kase", "auc_value": 180.0, "peak_value": 9.4,
             "peak_time_min": 50, "bolus_timing_min": -10, "bolus_u": 5.0, "doses_text": "5.0U",
             "effective_icr": 0.9, "timestamp": "2026-10-04"}],
        "meal_dose_by_category": [{"category": "Obed", "meal_count": 14, "avg_dose": 6.5,
                                   "min_dose": 4.0, "max_dose": 9.0, "total_insulin": 91.0}],
    }
    # texty z dat (vzorce heatmapy, „k diskusi") v jazyce reportu — jako
    # produkce: build běží v kontextu jazyka (`export_report._report_locale_var`)
    _tok = er._report_locale_var.set(locale)
    try:
        heatmap = er._calc_heatmap(rows, tir_high=hi)
        heatmap.update(window_days=_DNI, window_from="22.9.2026", window_to="5.10.2026")
        adv["heatmap_data"] = heatmap
        adv["heatmap_patterns"] = er._calc_heatmap_patterns(heatmap)
        adv["tar_clusters"] = er._detect_tar_clusters(heatmap, tir_high=hi)
        adv["patterns"] = er._detect_patterns(adv, age_group="dospeli")
    finally:
        er._report_locale_var.reset(_tok)
    return er.ReportDataResponse(
        period_days=_DNI,
        period_from=(_KONEC - timedelta(days=_DNI)).isoformat(),
        period_to=_KONEC.isoformat(),
        generated_at=_KONEC.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=round(pasma["tir"], 1), tbr1_percent=round(pasma["tbr1"], 1),
            tbr2_percent=round(pasma["tbr2"], 1), tar1_percent=round(pasma["tar1"], 1),
            below_target_percent=round(pasma["below_target"], 1),
            tar_std_percent=round(std["tar1"], 1),
            total_readings=len(rows), avg_glucose=round(avg, 2), sd_glucose=round(sd, 2),
            cv_percent=round(cv, 1), sensor_active_percent=100.0,
            gmi_percent=7.0, gmi_mmolmol=53.0),
        insulin=er.ReportInsulinData(isf_estimates=[], avg_tdd=50.0,
                                     avg_rapid_daily=32.0, avg_slow_daily=18.0),
        quality=er.ReportDataQuality(period_days=_DNI, days_with_data=_DNI, valid_days=_DNI),
        advanced=adv,
    )


_DATA: dict = {}
_HTML: dict = {}


def _model(nastaveni: str, locale: str) -> er.ReportDataResponse:
    key = (nastaveni, locale)
    if key not in _DATA:
        _, lo, hi = next(n for n in NASTAVENI if n[0] == nastaveni)
        _DATA[key] = _data(lo, hi, locale)
    return _DATA[key]


def _render(nastaveni: str, locale: str) -> str:
    key = (nastaveni, locale)
    if key not in _HTML:
        _HTML[key] = rh._build_html(_model(nastaveni, locale), [], expires_str="e",
                                    remaining_str="r", snapshots=[], locale=locale)
    return _HTML[key]


# ═════════════════════════════════════════════════════════════════════════════
# Pomocníci (čtení renderu — vztahy, ne znění)
# ═════════════════════════════════════════════════════════════════════════════

_CISLO = r"(\d+(?:[.,]\d+)?)"


def _txt(markup: str) -> str:
    """Viditelný text: bez <script>/<style>, tagy → mezera, entity rozbalené,
    seznamy citací „[1,4]" → „[]" (⛔ falešná desetinná čárka / tisíce)."""
    t = re.sub(r"<script\b.*?</script>", " ", markup, flags=re.S)
    t = re.sub(r"<style\b.*?</style>", " ", t, flags=re.S)
    t = _html.unescape(re.sub(r"<[^>]+>", " ", t))
    t = re.sub(r"\[\d+(?:\s*[,–-]\s*\d+)*\]", "[]", t)
    return re.sub(r"\s+", " ", t)


def _fold(s: str) -> str:
    """Bez diakritiky (šablona píše ASCII češtinou, katalog s diakritikou)."""
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def _f(s: str) -> float:
    return float(s.replace(",", "."))


def _sekce(markup: str, kotva: str) -> str:
    """Blok ``<div class="sec">`` obsahující ``kotva``."""
    i = markup.index(kotva)
    a = markup.rfind('<div class="sec"', 0, i)
    b = markup.find('<div class="sec"', i)
    return markup[a:b if b != -1 else len(markup)]


def _podsekce(markup: str, kotva: str) -> str:
    """Úsek od nadpisu ``<div class="st"`` před ``kotva`` po další nadpis / sekci."""
    i = markup.index(kotva)
    a = markup.rfind('<div class="st"', 0, i)
    konce = [x for x in (markup.find('<div class="st"', i), markup.find('<div class="sec"', i))
             if x != -1]
    return markup[a:min(konce) if konce else len(markup)]


def _p(nastaveni: str, locale: str, pada: str | None = None):
    """Parametr (nastavení, jazyk); ``pada`` = bod R-1.x ⇒ xfail(strict)."""
    marks = [pytest.mark.xfail(strict=True, reason=pada)] if pada else []
    return pytest.param(nastaveni, locale, id=f"{nastaveni}-{locale}", marks=marks)


def _vsechna(pada_kdyz=lambda n, loc: None, locales=LOCALES):
    return [_p(n, loc, pada_kdyz(n, loc)) for n, _, _ in NASTAVENI for loc in locales]


# ═════════════════════════════════════════════════════════════════════════════
# Invariant 1 — „A % · z toho … pod 3,9 … B %" ⇒ B ≤ A          (bod R-1.1)
# ═════════════════════════════════════════════════════════════════════════════
# Celek A = nejbližší předchozí „Pod cílem (<x) A %" / „Below target A %".
# Jen dvojice, kde část za „z toho" mluví o 3,9 (⛔ „z toho 3,0–3,8",
# „z toho uroven 2 (pod 3,0)", „z toho N na zaklade udaje pacienta" — ty jsou
# podmnožinou svého celku vždy a s DO-1 nesouvisí).

_Z_TOHO = re.compile(r"\b(?:z toho|of which)\b([^%]{0,60}?)" + _CISLO + r"\s*%")
_CELEK = re.compile(r"\b(?:Pod cilem|Pod cílem|Below target)\b(?:\s*\(\s*<\s*[\d.,]+\s*\))?\s*"
                    + _CISLO + r"\s*%")


def _dvojice_z_toho(markup: str) -> list[tuple[float, float, str]]:
    t = _txt(markup)
    out = []
    for m in _Z_TOHO.finditer(t):
        if not re.search(r"(?<![\d.,])3[.,]9(?!\d)", m.group(1)):  # ⛔ „10,1–13,9"
            continue
        celky = list(_CELEK.finditer(t, max(0, m.start() - 400), m.start()))
        assert celky, ("z toho … 3,9 bez celku pod cílem", t[max(0, m.start() - 120):m.end()])
        out.append((_f(celky[-1].group(1)), _f(m.group(2)), t[celky[-1].start():m.end()]))
    return out


# 🟡 R-1.1 (6. 10. 2026): xfail u vlastni_3_6 odstraněn — „z toho … 3,9" se při
# dolní mezi < 3,9 už netiskne (samostatný údaj), dvojice B > A nevzniká.
@pytest.mark.parametrize("nastaveni,locale", _vsechna())
def test_inv01_z_toho_neni_vetsi_nez_celek_2026_10_06(nastaveni, locale):
    dvojice = _dvojice_z_toho(_render(nastaveni, locale))
    if nastaveni != "vlastni_3_6":
        # dolní mez ≥ 3,9 ⇒ „z toho" zůstává (pozdní večer, noc, den; pruh jen u vlastního cíle)
        assert len(dvojice) >= 3, dvojice
    spatne = [d for d in dvojice if d[1] > d[0] + 1e-9]
    assert spatne == [], spatne


# ═════════════════════════════════════════════════════════════════════════════
# Invariant 4 — vlastní cíl + předchozí měsíc se STEJNÝM mezinárodním TIR
# ⇒ žádná šipka TIR s rozdílem ≥ 0,5                               (bod R-1.2)
# ═════════════════════════════════════════════════════════════════════════════

_KARTA_TIR = re.compile(r'<div class="mc [^"]*"><div class="ml">[^<]*\(TIR\)</div>')
_SIPKA = re.compile(r"[↑↓]\s*([+\-−]?\s*\d+(?:[.,]\d+)?)")


# 🟡 R-1.2 (6. 10. 2026): xfail u vlastních cílů odstraněn — šipka TIR srovnává
# mezinárodní TIR období s mezinárodním TIR předchozího kalendářního měsíce.
@pytest.mark.parametrize("nastaveni,locale", _vsechna())
def test_inv04_sipka_tir_stejne_meritko_2026_10_06(nastaveni, locale):
    html = _render(nastaveni, locale)
    adv = _model(nastaveni, locale).advanced
    assert all(m["tir"] == adv["tir_std_pct"] for m in adv["trend"]["monthly"])  # model
    m = _KARTA_TIR.search(html)
    assert m, "karta TIR nenalezena"
    konec = html.find('<div class="mc ', m.end())
    karta = _txt(html[m.start():konec if konec != -1 else m.end() + 3000])
    velke = [s for s in _SIPKA.findall(karta)
             if abs(_f(s.replace("−", "-").replace(" ", ""))) >= 0.5]
    assert velke == [], karta


# ═════════════════════════════════════════════════════════════════════════════
# Invariant 5 — CZ: žádné „7,836" (tisíce čárkou) a žádné „o 0.0" u rozdílu
#                                                       (body R-1.8 a R-1.3)
# ═════════════════════════════════════════════════════════════════════════════
# ⛔ falešné nálezy: citace „[1,4]" (pryč v `_txt`), `rgba(0,0,0,.08)` a JS
# (jen viditelný text), časy „07:30", data „06.10.2026" (bez čárky).

# 1423 (28. 10. 2026): korelace r má českou desetinnou čárku se 3 místy („r = -0,450“) —
# to NENÍ tisíc čárkou ⇒ tisíce začínají nenulovou číslicí a nepředchází jim minus.
_TISICE_CARKOU = re.compile(r"(?<![\d.,\-−])[1-9]\d{0,2},\d{3}(?![\d,])")
_O_NULA = re.compile(r"\bo\s+[+\-−]?0[.,]0(?!\d)")


# 🟡 R-1.8 (7. 10. 2026, DO-3): xfail odstraněn — kroky (práh 7 500, relativní
# práh, průměr 30 d, průměr za den) v CZ s mezerou přes `rh._tisice_r18`.
@pytest.mark.parametrize("nastaveni,locale", _vsechna(locales=["cs"]))
def test_inv05_cz_tisice_bez_carky_2026_10_06(nastaveni, locale):
    t = _txt(_render(nastaveni, locale))
    nalezy = [t[max(0, m.start() - 40):m.end() + 10] for m in _TISICE_CARKOU.finditer(t)]
    assert nalezy == [], nalezy


# 🟡 R-1.3 (6. 10. 2026): xfail odstraněn — rozdíl víkend × pracovní dny < 0,05
# se tiskne „beze zmeny", ne „o 0.0".
@pytest.mark.parametrize("nastaveni,locale", _vsechna(locales=["cs"]))
def test_inv05_cz_zadne_o_0_0_u_rozdilu_2026_10_06(nastaveni, locale):
    t = _txt(_render(nastaveni, locale))
    nalezy = [t[max(0, m.start() - 40):m.end() + 20] for m in _O_NULA.finditer(t)]
    assert nalezy == [], nalezy


# ═════════════════════════════════════════════════════════════════════════════
# Invariant 6 — věty jen při nálezu                                (bod R-1.3)
# ═════════════════════════════════════════════════════════════════════════════
# Model: korelace pozdního jídla „bez souvislosti" (r 0,05), žádná noc
# s hyperglykémií po pozdním jídle, rozdíl víkend × pracovní dny 0,0 / 0,1.

_PROBRAT = re.compile(r"probrat s lekarem|s lekarem probrat|discuss[^.]{0,80}clinician", re.I)
_HYPOTEZA = re.compile(r"naznac|naznač|indicat|suggest", re.I)


# 🟡 R-1.3 (6. 10. 2026): xfail odstraněn — věta „probrat s lekarem" ve stravovacím
# okně jen při boxu D8-6 nebo souvislosti; hypotéza o víkendu pryč.
@pytest.mark.parametrize("nastaveni,locale", _vsechna())
def test_inv06_stravovaci_okno_bez_probrat_2026_10_06(nastaveni, locale):
    ew = _model(nastaveni, locale).advanced["eating_window"]
    assert abs(ew["night_cgm_correlation_r"]) < 0.1 and ew["late_meal_night_hyper_pct_d86"] == 0
    usek = _fold(_txt(_podsekce(_render(nastaveni, locale), 'id="ewChart"')))
    assert not _PROBRAT.search(usek), usek


@pytest.mark.parametrize("nastaveni,locale", _vsechna())
def test_inv06_vikend_hypoteza_jen_nad_prahem_2026_10_06(nastaveni, locale):
    usek = _fold(_txt(_podsekce(_render(nastaveni, locale), "&#128188;")))
    assert not _HYPOTEZA.search(usek), usek


# ═════════════════════════════════════════════════════════════════════════════
# Invariant 7 — zakázané řetězce v HTML                     (body R-1.5–R-1.7)
# ═════════════════════════════════════════════════════════════════════════════
# Hledá se v CELÉM HTML (i atributy title), entity rozbalené, bez diakritiky.
# (id, CZ, EN, bod). EN = anglický překlad téhož fragmentu z `locales/en.py`.

ZAKAZANE = [
    ("sprint_10", r"Sprint 10", r"Sprint 10", "R-1.6"),
    ("faze_1", r"Faze 1", r"Phase 1", "R-1.6"),
    ("iob_timeline", r"iob_timeline", r"iob_timeline", "R-1.6"),
    ("confidence", r"Confidence:", r"Confidence:", "R-1.6"),
    ("app_v1_0", r"App v1\.0", r"App v1\.0", "R-1.6"),
    ("report_v2_0", r"Report v2\.0", r"Report v2\.0", "R-1.6"),
    ("libreview", r"LibreView", r"LibreView", "R-1.6"),
    ("dexcom_clarity", r"Dexcom Clarity", r"Dexcom Clarity", "R-1.6"),
    ("dlazdice_doporuceni", r">Doporuceni</div>", r">Recommendation</div>", "R-1.5"),
    # N-4 — rozkazovací tvary pro pacienta
    ("n4_pouzivejte_tlacitko", r"Pouzivejte tlacitko", r"\bUse the\b[^.<]{0,40}\bbutton", "R-1.7"),
    ("n4_zapisujte_lecbu", r"Zapisujte lecbu", r"Record treatment with", "R-1.7"),
    ("n4_logujte_jidla", r"\blogujte (?:jidla|kazde jidlo)", r"\bLog (?:meals|every meal)\b",
     "R-1.7"),
    ("n4_skenujte_pero", r"Skenujte pero", r"Scan the NFC pen", "R-1.7"),
    ("n4_noste_garmin", r"Noste Garmin", r"Wear the Garmin", "R-1.7"),
    ("n4_naskenujte_pero", r"Naskenujte pero", r"Scan the insulin pen", "R-1.7"),
    ("n4_nastavte_typ_inzulinu", r"Nastavte typ inzulinu", r"Set the insulin type", "R-1.7"),
    ("n4_zadejte_hba1c", r"Zadejte posledni HbA1c", r"Enter the latest HbA1c", "R-1.7"),
    ("n4_pojmenujte_jidla", r"Pojmenujte jidla", r"Name meals consistently", "R-1.7"),
    ("n4_doplnte_skenovanim", r"doplnte pres skenovani", r"add them by barcode scanning",
     "R-1.7"),
    # ⭐ R-1.7 (6. 10. 2026): další pokyny pacientovi mimo seznam N-4 (nálezy R-1.T)
    # — opraveny v R-1.7 ⇒ hlídané rovnou bez xfail.
    ("n4_noste_cgm", r"Noste CGM senzor", r"Wear the CGM sensor", "R-1.7"),
    ("n4_pokracujte_v_noseni", r"Pokracujte v noseni senzoru", r"Keep wearing the sensor",
     "R-1.7"),
    ("n4_zadejte_datum_narozeni", r"Zadejte datum narozeni", r"Enter the date of birth",
     "R-1.7"),
    ("n4_zaznamenavejte_lecbu", r"Zaznamenavejte lecbu", r"Record the hypo treatment",
     "R-1.7"),
    ("n4_povolte_sync", r"Povolte sync", r"Enable (?:sleep|step) sync", "R-1.7"),
    ("n4_naskenujte_pero_warn", r"Naskenujte pero", r"Scan the insulin pen", "R-1.7"),
    ("n4_aktualizujte_v_profilu", r"aktualizujte v Profilu", r"update it in the Profile",
     "R-1.7"),
]

#: Které zakázané řetězce dnes (R-1.0) v modelovém renderu SKUTEČNĚ jsou —
#: (id, jazyk). Ostatní dnes procházejí (v modelu se nevykreslí) — test je
#: hlídá do budoucna.
_DNES_V_RENDERU_7 = {
    # ⭐ R-1.6 (6. 10. 2026, DO-11 / DO-12 / N-6): „Sprint 10", „Faze 1" /
    # „Phase 1", „iob_timeline", „Confidence:", „App v1.0", „Report v2.0",
    # „LibreView", „Dexcom Clarity" z renderu pryč ⇒ xfail (cs / en) odstraněn.
    # ⭐ R-1.5 (6. 10. 2026, DO-13): dlaždice „Doporuceni" → „Navrhy kalkulacky"
    # ⇒ xfail ("dlazdice_doporuceni", cs / en) odstraněn.
    # ⭐ R-1.7 (6. 10. 2026, N-4): 10 rozkazovacích tvarů pro pacienta →
    # „chybí data" ⇒ xfail (cs / en, 60 parametrů) odstraněn. Množina je
    # prázdná — všechny zakázané řetězce se hlídají bez xfail.
}


def _params_7():
    out = []
    for zid, cz, en_, bod in ZAKAZANE:
        for n, _, _ in NASTAVENI:
            for loc in LOCALES:
                marks = ([pytest.mark.xfail(strict=True, reason=bod)]
                         if (zid, loc) in _DNES_V_RENDERU_7 else [])
                out.append(pytest.param(zid, cz if loc == "cs" else en_, n, loc,
                                        id=f"{zid}-{n}-{loc}", marks=marks))
    return out


@pytest.mark.parametrize("zid,vzor,nastaveni,locale", _params_7())
def test_inv07_zakazane_retezce_2026_10_06(zid, vzor, nastaveni, locale):
    html = _fold(_html.unescape(_render(nastaveni, locale)))
    nalezy = [html[max(0, m.start() - 60):m.end() + 40] for m in re.finditer(vzor, html, re.I)]
    assert nalezy == [], (zid, nalezy[:3])


# ═════════════════════════════════════════════════════════════════════════════
# Invariant 8 — stejné číslo všude (regrese)
# ═════════════════════════════════════════════════════════════════════════════

def _soucet(vzor: str, t: str) -> tuple[int, int]:
    """(součet, počet výskytů)."""
    hodnoty = [int(x) for x in re.findall(vzor, t)]
    return sum(hodnoty), len(hodnoty)


@pytest.mark.parametrize("nastaveni,locale", _vsechna())
def test_inv08_pocet_hyp_shrnuti_tabulka_bloky_2026_10_06(nastaveni, locale):
    t = _txt(_render(nastaveni, locale))
    n = _model(nastaveni, locale).advanced["hypo_count"]
    assert n > 20  # model: tabulka hyp se ořezává
    celkem = [int(next(g for g in tup if g)) for tup in re.findall(
        r"(?:celkem|total)\s+(\d+)\s+hypo"           # primární nález
        r"|\((\d+)\s+(?:celkem|total)\)"             # nadpis tabulky příhod
        r"|(?:Celkem|Total):\s*(\d+)", t)]           # pata tabulky
    assert len(celkem) >= 3 and set(celkem) == {n}, celkem
    # bloky dne: karty semaforu („14× hypo …") a lékařský souhrn („Hypo úseky 14x")
    for vzor in (r"(\d+)\s*×\s*hypo\b", r"Hypo (?:úseky|useky|segments)\s+(\d+)x"):
        soucet, kolik = _soucet(vzor, t)
        assert kolik == 5 and soucet == n, (vzor, soucet, kolik)


@pytest.mark.parametrize("nastaveni,locale", _vsechna())
def test_inv08_tbr_shrnuti_rovna_se_tabulce_2026_10_06(nastaveni, locale):
    t = _txt(_render(nastaveni, locale))
    tbr = f"{_model(nastaveni, locale).cgm.tbr1_percent:.1f}"
    # „TBR 6.4%" / „TBR1 6.4%" celého období — ⛔ bloky dne (za nimi „Hypo
    # úseky") a „nocni TBR 19.0% / denni …" (noc / den zvlášť)
    shrnuti = [m.group(1) for m in re.finditer(r"\bTBR1?:?\s+(\d+[.,]\d)\s*%(?!\s*Hypo)", t)
               if not re.search(r"(?:noc\w*|night\w*|overnight|den\w*|day\w*)\s*$",
                                _fold(t[max(0, m.start() - 12):m.start()]), re.I)]
    tabulka = re.findall(r"(?:Pod 3,9 celkem|Below 3\.9 total)\s*\([^)]*\)\s*(\d+[.,]\d)\s*%", t)
    assert len(shrnuti) >= 3 and len(tabulka) == 1, (shrnuti, tabulka)
    assert {s.replace(",", ".") for s in shrnuti + tabulka} == {tbr}, (shrnuti, tabulka, tbr)


@pytest.mark.parametrize("nastaveni,locale", _vsechna())
def test_inv08_tar_epizody_celkem_rovna_se_bloky_2026_10_06(nastaveni, locale):
    t = _txt(_render(nastaveni, locale))
    n = len(_model(nastaveni, locale).advanced["tar_episodes"])
    celkem = [int(x) for x in re.findall(r"(\d+)\s+(?:epizod celkem|episodes in total)", t)]
    assert celkem == [n], celkem
    for vzor in (r"(\d+)\s*×\s*hyper\b", r"\bHyper\s+(\d+)x"):
        soucet, kolik = _soucet(vzor, t)
        assert kolik == 5 and soucet == n, (vzor, soucet, kolik)


@pytest.mark.parametrize("nastaveni,locale", _vsechna())
def test_inv08_tdd_rovna_se_rychly_plus_bazal_2026_10_06(nastaveni, locale):
    t = _txt(_render(nastaveni, locale))
    trojice = re.findall(r"(\d+[.,]\d)\s*U\b[^\d+]{0,30}?(?:R|Rapid)\s*(\d+[.,]\d)\s*\+\s*"
                         r"(?:B|Bazal|Basal)\s*(\d+[.,]\d)", t)
    assert len(trojice) >= 2, trojice
    for tdd, r, b in trojice:
        assert abs(_f(tdd) - (_f(r) + _f(b))) <= 0.1 + 1e-9, (tdd, r, b)


# ═════════════════════════════════════════════════════════════════════════════
# Invariant 9 — EN: 0 češtiny, 0 desetinných čárek (regrese)
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("nastaveni,locale", _vsechna(locales=["en"]))
def test_inv09_en_bez_cestiny_2026_10_06(nastaveni, locale):
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    hits = _czech_hits(_render(nastaveni, locale))
    assert hits == [], hits


@pytest.mark.parametrize("nastaveni,locale", _vsechna(locales=["en"]))
def test_inv09_en_bez_desetinne_carky_2026_10_06(nastaveni, locale):
    from tests.test_d8_9_en_tecka_cache_2026_10_06 import _carky
    carky = _carky(_render(nastaveni, locale))
    assert carky == [], carky


# ═════════════════════════════════════════════════════════════════════════════
# Invariant 10 — tabulka oříznutá na 20 řádků nese „zobrazeno 20 z N" (R-1.7)
# ═════════════════════════════════════════════════════════════════════════════

_SEZNAMY_20 = [("tar_mezinarodni", "tar_episodes"), ("tar_nad_cilem", "tar_episodes_cil"),
               ("hypo_prihody", "hypo_events")]


@pytest.mark.parametrize("seznam,klic", [pytest.param(s, k, id=s) for s, k in _SEZNAMY_20])
# 🟡 R-1.7 (6. 10. 2026, N-10): xfail odstraněn — pod oříznutou tabulkou
# „Zobrazeno 20 z N (nejnovejsi)." (EN „Shown 20 of N (most recent).").
@pytest.mark.parametrize("nastaveni,locale", _vsechna())
def test_inv10_oriznuta_tabulka_rika_20_z_n_2026_10_06(seznam, klic, nastaveni, locale):
    polozky = _model(nastaveni, locale).advanced.get(klic)
    if polozky is None or len(polozky) <= 20:
        pytest.skip("v tomto nastavení se tabulka neořezává (standardní cíl / ≤ 20 řádků)")
    t = _fold(_txt(_render(nastaveni, locale)))
    assert re.search(rf"\b20\s+(?:z|of|/)\s+{len(polozky)}\b", t), (seznam, len(polozky))


# ═════════════════════════════════════════════════════════════════════════════
# Invariant 11 — věta se SMĚREM („bývá … nižší / vyšší") jen když 95% interval
# neprochází nulou                                                 (bod R-1.4)
# ═════════════════════════════════════════════════════════════════════════════

_SMER = re.compile(r"\b(?:nizsi|vyssi|lower|higher)\b", re.I)
_GLYK = re.compile(r"glykemi|glucose", re.I)
_NE_NALEZ = re.compile(r"\bnebo\b|\bor\b|citliv|sensitiv|\bjina\b|differ", re.I)

_KORELACE = [
    # (id, klíč v advanced, pole r, pole n, kotva sekce, podsekce?)
    ("spanek", "sleep_cgm", "r", "n", 'id="sleepChart"', False),
    ("kroky", "activity_cgm", "r", "n", 'id="activityChart"', False),
    ("pozdni_jidlo", "eating_window", "night_cgm_correlation_r", "night_cgm_correlation_n",
     'id="ewChart"', True),
]


def _vety_se_smerem(usek: str) -> list[str]:
    vety = re.split(r"(?<=[.!?])\s+", _fold(_txt(usek)))
    return [v for v in vety if _SMER.search(v) and _GLYK.search(v) and not _NE_NALEZ.search(v)]


# 🟡 R-1.4 (6. 10. 2026): xfail u „spanek" odstraněn — věta o směru spánek ×
# ranní glykémie se tiskne jen mimo nulu 95% intervalu (dřív podle znaménka r).
def _params_11():
    out = []
    for kid, *_ in _KORELACE:
        for n, _, _ in NASTAVENI:
            for loc in LOCALES:
                out.append(pytest.param(kid, n, loc, id=f"{kid}-{n}-{loc}"))
    return out


@pytest.mark.parametrize("kid,nastaveni,locale", _params_11())
def test_inv11_korelace_smer_jen_mimo_nulu_2026_10_06(kid, nastaveni, locale):
    _, klic, pr, pn, kotva, pod = next(k for k in _KORELACE if k[0] == kid)
    d = _model(nastaveni, locale).advanced[klic]
    lo, hi = er.interval_korelace(float(d[pr]), int(d[pn]))
    assert lo <= 0.0 <= hi, (lo, hi)  # model: interval přes nulu ⇒ „zatím nejisté"
    html = _render(nastaveni, locale)
    usek = (_podsekce if pod else _sekce)(html, kotva)
    vety = _vety_se_smerem(usek)
    assert vety == [], vety


# ═════════════════════════════════════════════════════════════════════════════
# Invariant 12 — „X % … — cíl < Y %": X ≥ Y se nesmí vytisknout tak, že
# vypadá jako X < Y nebo „na hranici" (zaokrouhlení)          (bod R-1.7, N-12)
# ═════════════════════════════════════════════════════════════════════════════
# Z textu skutečnou hodnotu neznáme ⇒ pravidlo: celé číslo X rovné cíli Y je
# ztráta přesnosti (model: noční TBR 4,5 % ⇒ dnes „4 % … — cíl <4 %").

_X_CIL = re.compile(_CISLO + r"\s*%[^%]{0,70}?(?:cil|cíl|target|goal)\s*<\s*" + _CISLO + r"\s*%")


# 🟡 R-1.7 (6. 10. 2026, N-12): xfail odstraněn — noční TBR na kartě bazálu
# s 1 desetinným místem („4,5 % času — cíl <4 %").
@pytest.mark.parametrize("nastaveni,locale", _vsechna())
def test_inv12_procento_proti_cili_bez_zaokrouhleni_na_hranici_2026_10_06(nastaveni, locale):
    t = _txt(_render(nastaveni, locale))
    dvojice = [(m.group(1), m.group(2), m.group(0)) for m in _X_CIL.finditer(t)]
    assert dvojice
    spatne = [d for d in dvojice
              if re.fullmatch(r"\d+", d[0]) and _f(d[0]) == _f(d[1])]
    spatne += [d for d in dvojice if _f(d[0]) < _f(d[1]) and re.search(
        r"nad cilem|above target", d[2], re.I)]
    assert spatne == [], spatne


# ═════════════════════════════════════════════════════════════════════════════
# Vrstva s DB — celá cesta `_build_report_artifact`, seed z přílohy A
# (data i z dneška, dolní mez 3,6). Lokálně se nepustí; auditor v sandboxu.
# ═════════════════════════════════════════════════════════════════════════════

async def _seed_db(db, uid, *, lo: float, hi: float, days: int = 21) -> None:
    """Seed z přílohy A (PROMPT-R-1 …) — beze změny logiky."""
    import random
    import uuid
    from datetime import date

    from sqlalchemy import select

    from models.blood_pressure import BloodPressureReading
    from models.garmin_daily_data import GarminDailyData
    from models.garmin_realtime_reading import GarminRealtimeReading
    from models.glucose_reading import GlucoseReading
    from models.health_readings import Hba1cReading, WeightReading
    from models.insulin_dose import InsulinDose
    from models.meal_event import MealEvent
    from models.oura_daily_readiness import OuraDailyReadiness
    from models.oura_daily_sleep import OuraDailySleep
    from models.user_profile import UserProfile
    from services import wearable_source_registry as wsr

    prof = ((await db.execute(select(UserProfile).where(UserProfile.user_id == uid)))
            .scalar_one_or_none() or UserProfile(user_id=uid))
    db.add(prof)
    prof.weight_kg, prof.height_cm = 84.0, 180.0
    prof.birth_date, prof.diabetes_onset_date = date(1984, 5, 1), date(2025, 3, 1)
    prof.target_low, prof.target_high, prof.timezone = lo, hi, "Europe/Prague"
    prof.eating_window_start, prof.eating_window_end = 8.0, 19.0
    rng = random.Random(11)
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    start = now - timedelta(days=days + 3)
    t, rows = start, []
    while t <= now:                                  # CGM po 5 min AŽ DO TEĎ (i dnešek)
        hour = (t.hour + 2) % 24 + t.minute / 60
        base = 7.6 + 2.6 * math.sin((hour - 6) / 24 * 2 * math.pi)
        if t.day % 3 == 0 and 2 <= hour < 3.2:
            base = 3.85                              # mezi 3,8 a 3,9
        if t.day % 5 == 0 and 3 <= hour < 3.6:
            base = 2.8                               # pod 3,0
        if t.day % 4 == 0 and 13 <= hour < 16:
            base = 14.6                              # nad 13,9
        if t.day % 2 == 0 and 21 <= hour < 23:
            base = 11.2                              # pozdní večer
        rows.append(GlucoseReading(
            user_id=uid, value=round(max(2.2, min(22.0, base + rng.gauss(0, 0.6))), 1),
            timestamp=t, source="dexcom", idempotency_key=str(uuid.uuid4()),
            is_calibration=False, is_deleted=False))
        t += timedelta(minutes=5)
    db.add_all(rows)
    day = start.replace(hour=0, minute=0)
    while day <= now:                                # 3 jídla + rapid, bazál, Oura, Garmin, TK obden
        for h, name, carbs in ((5, "Ovesna kase", 45), (10, "Kureci s ryzi", 70), (17, "Pizza", 90)):
            ts = day.replace(hour=h, minute=rng.randint(0, 50))
            db.add(MealEvent(user_id=uid, meal_name_snapshot=name,
                             idempotency_key=str(uuid.uuid4()), timestamp=ts,
                             portion_value=1.0, portion_unit="porce", source="mobile",
                             estimated_carbs=float(carbs)))
            db.add(InsulinDose(user_id=uid, amount=float(rng.randint(4, 9)),
                               insulin_type="rapid", insulin_name="NovoRapid",
                               timestamp=ts - timedelta(minutes=rng.randint(-10, 20)),
                               source="nfc", idempotency_key=str(uuid.uuid4())))
        db.add(InsulinDose(user_id=uid, amount=18.0, insulin_type="long", insulin_name="Tresiba",
                           timestamp=day.replace(hour=20), source="manual",
                           idempotency_key=str(uuid.uuid4())))
        dd = day.date()
        db.add(OuraDailySleep(user_id=uid, date=dd, score=70,
                              total_sleep_seconds=int(3600 * (6.2 + rng.random() * 1.8)),
                              deep_sleep_seconds=4800, rem_sleep_seconds=5400,
                              light_sleep_seconds=13000, awake_seconds=2400,
                              average_heart_rate=58.0, lowest_heart_rate=50, average_hrv=45.0,
                              temperature_deviation=0.2))
        db.add(OuraDailyReadiness(user_id=uid, date=dd, score=72, temperature_deviation=0.2,
                                  resting_heart_rate=52.0))
        db.add(GarminDailyData(user_id=uid, date=dd, steps=4000 + rng.randint(0, 9000),
                               step_goal=7500, body_battery_high=85, body_battery_low=30,
                               avg_stress=35, max_stress=80, resting_heart_rate=55))
        for h in range(6, 22, 2):
            db.add(GarminRealtimeReading(user_id=uid, timestamp=day.replace(hour=h),
                                         heart_rate=75, body_battery=80 - 3 * (h - 6),
                                         stress=40, steps=500 * (h - 5)))
        if day.day % 2 == 0:
            db.add(BloodPressureReading(user_id=uid, timestamp=day.replace(hour=6, minute=30),
                                        systolic=130, diastolic=82, pulse=64,
                                        idempotency_key=str(uuid.uuid4())))
        day += timedelta(days=1)
    db.add(Hba1cReading(user_id=uid, measured_at=now - timedelta(days=5), value=7.1,
                        idempotency_key=str(uuid.uuid4())))
    db.add(WeightReading(user_id=uid, measured_at=now - timedelta(days=2), value=84.0,
                         idempotency_key=str(uuid.uuid4())))
    await db.flush()
    for sk in ("oura", "garmin"):
        await wsr.set_source_intent(db, uid, sk, "use", "user")
    await db.flush()


async def _render_db(db, uid, locale: str, *, lo: float = 3.6, hi: float = 9.0) -> str:
    import uuid

    from models.report_token import ReportToken

    await _seed_db(db, uid, lo=lo, hi=hi)
    rt = ReportToken(user_id=uid, period_days=_DNI, token=uuid.uuid4().hex,
                     expires_at=datetime.now(UTC) + timedelta(days=1))
    return await rh._build_report_artifact(rt, locale, db)


#: Odznaky „Kvalita vstupních dat" (`_dq_badge`): „<ikona> <popisek> NN%".
_ODZNAK = re.compile(r'<div style="display:inline-flex;align-items:center;gap:4px;'
                     r'padding:4px 10px;[^"]*">([^<]*?)(\d+)%</div>')


# 🟡 R-1.9 (7. 10. 2026, N-2 / DO-2): xfail odstraněn — odznak „Spánek (14 uzav.
# dní)" počítá jen noci s datem probuzení < dnešek (`_sleep_nights`); ostatní
# odznaky (kroky, HR, stres, jídla) měly horní mez `< period_to` už dřív.
@pytest.mark.db
@pytest.mark.parametrize("locale", LOCALES)
async def test_inv02_db_kvalita_dat_zadne_procento_nad_100_2026_10_06(db, test_user, locale):
    html = await _render_db(db, test_user.id, locale)
    odznaky = _ODZNAK.findall(html)
    assert odznaky, "odznaky kvality dat nenalezeny"
    nad = [(popis.strip(), int(p)) for popis, p in odznaky if int(p) > 100]
    assert nad == [], nad


#: ⭐ R-1.9 — počty, které jsou n ANALÝZY (korelace spánek / kroky × glykémie:
#: „souvislost (r), 15 nocí s daty", „n = 15 nocí s daty"), ne počítadla zdrojů.
#: Z textu se před kontrolou invariantu 3 vyjmou (viz docstring testu).
_N_ANALYZY_R19 = re.compile(
    r"(?:souvislost|association)\s*\(r\)[^0-9]{0,40}?\d+\s*(?:noci|dni|nights|days)"
    r"\s+(?:s daty|with data)"
    r"|\bn\s*=\s*\d+\s*(?:noci|dni|nights|days)\s+(?:s daty|with data)"
    # 🟡 R-1 F1 (7. 10. 2026, KONTROLA-R-1 B-1): „Složení spánku (15 nocí)" =
    # n analýzy fází spánku (okno do dneška), ne počítadlo zdroje.
    r"|(?i:slozeni spanku|sleep composition)\s*\(\d+\s*(?:noci|nights)\)")

#: Počítadla invariantu 3 (po `_fold(_txt(…))`): „N dní / nocí s daty" a řádky
#: „Zdroje dat" „(Nd)" / „(N nocí)" / „(N nights)".
#: 🟡 R2-b (7. 10. 2026): vytaženo z testu do konstanty (hlídá ho i
#: `test_r2_drobnosti_2026_10_07`) a ROZŠÍŘENO o jednotné číslo „(1 noc)" /
#: „(1 night)" — R2-b skloňuje noci podle čísla (dřív vždy „(14noci)").
#: „(14 nocí)" po `_fold` = „(14 noci)" ⇒ chytá se jako dřív; nic se nezúžilo.
_POCITADLA_INV03 = re.compile(
    r"\b(\d+)\s*(?:uzav\.\s*)?(?:dni|dnu|days|noci|nights)\s+(?:s daty|with data)\b"
    r"|\((\d+)\s*(?:d|noci?|nights?)\)")


# 🟡 R-1.9 (7. 10. 2026, N-2 / DO-2): xfail odstraněn + invariant ZÚŽEN (docstring).
@pytest.mark.db
@pytest.mark.parametrize("locale", LOCALES)
async def test_inv03_db_pocitadla_v_mezich_obdobi_2026_10_06(db, test_user, locale):
    """Počítadla zdrojů ≤ délka období; jídla ve „Zdrojích" = počet za období.

    🟡 R-1.9 — ZÚŽENO (hranice zadání: analýzu ⛔ neměnit):
      * hlídá řádky „Zdroje dat" („(Nd)", „(Nnoci)", jídla „(Nx)"), odznaky
        v hlavičce („Oura Ring (Nd)", „Garmin CIQ (Nd)"), řádky wearables
        a větu „Pacient používá: … (N dní s daty)", „N nocí s daty" kvality dat;
      * ⛔ NEhlídá n korelací („souvislost (r), 15 nocí s daty", „n = 15 nocí
        s daty") ani holé „N nocí" v Oura / spánkových sekcích (fáze spánku,
        SpO2, Oura × CGM) ani „Složení spánku (N nocí)" (🟡 R-1 F1,
        KONTROLA-R-1 B-1) — to jsou n ANALÝZ, jejichž okno sahá do dneška;
        změna = vstup analýzy ⇒ ❔ R-1.9 pro majitele. Dřív regex bral navíc
        holé ``\\b(\\d+)\\s+(?:noci|nights)\\b`` a korelační n.
    """
    from sqlalchemy import func, select

    from models.meal_event import MealEvent

    html = await _render_db(db, test_user.id, locale)
    t = _N_ANALYZY_R19.sub(" ", _fold(_txt(html)))
    # „N dní / nocí" (zdroje, odznaky, wearables) ≤ délka období
    dny = [int(next(g for g in tup if g)) for tup in _POCITADLA_INV03.findall(t)]
    assert dny, "počítadla dní / nocí nenalezena"
    assert max(dny) <= _DNI, sorted(set(dny))
    # počet jídel v řádku „Zdroje" (ikona 🍴, „(Nx)") = počet jídel v období
    _, _, od, do = await er._export_period_bounds(db, test_user.id, _DNI)
    pocet = (await db.execute(select(func.count(MealEvent.id)).where(
        MealEvent.user_id == test_user.id, MealEvent.deleted_at.is_(None),
        MealEvent.timestamp >= od, MealEvent.timestamp < do))).scalar()
    m = re.search(r"&#127860;[^<]*</span><span[^>]*>[^<(]*\((\d+)x\)", html)
    assert m, "řádek jídel ve Zdrojích nenalezen"
    assert int(m.group(1)) == pocet, (int(m.group(1)), pocet)


@pytest.mark.db
async def test_inv01_db_z_toho_neni_vetsi_nez_celek_2026_10_06(db, test_user):
    """Celá cesta, cíl 3,6–9,0 (DO-1 z modelu auditora: noc „3.3 % · z toho 4.5 %").

    🟡 R-1.1 (6. 10. 2026): xfail odstraněn. Dřív ``assert dvojice`` (čekalo
    „z toho" a padalo na B > A) → teď při dolní mezi < 3,9 „z toho … 3,9"
    NESMÍ být vůbec a karty nesou samostatný údaj „pod 3,9 (mezinarodne)".
    DB cesta jde přes týž ``_build_html`` jako vrstva bez DB."""
    html = await _render_db(db, test_user.id, "cs")
    dvojice = _dvojice_z_toho(html)
    spatne = [d for d in dvojice if d[1] > d[0] + 1e-9]
    assert spatne == [], spatne
    assert dvojice == [], dvojice
    assert "pod 3,9 (mezinarodne):" in _fold(_txt(html))

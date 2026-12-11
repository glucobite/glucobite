"""Balík P4 (27. 9. 2026) — Report pro lékaře v10.

⭐ Každý test tady „DNES SPADNE → PO OPRAVĚ PROJDE" (METODIKA, DK7) — ověřeno
puštěním proti kódu před P4 (záznam
``docs/audit-realizace-2026-09-25/vlny/zaznamy/PA-P4.md``).

Obsah:
* **V5-9** (+ V3-4 zbytek, grep celého reportu) — zbylé terapeutické rady
  ⇒ popis dat + „probrat s lékařem" (AUDIT-FIX 2026-06 kap. 2.5);
* **O132 → B** (rozhodnuto majitelem) — ISF pro příčinu hypa v reportu
  „blok, jinak den" (stejně jako návrh dávky);
* **O133 → „Odstranit"** (majitel 27. 9. 2026, dotazník) — `estimated_rescue_g`
  (odhad gramů na léčbu hypa) zmizí z dat i textu reportu; report dál
  ukazuje, co pacient SKUTEČNĚ snědl;
* **V3-6** (⚖️ O154: alias přežil jednu nasazenou verzi = B2) — pryč aliasy
  `engagement_stats.avg_nfc_scans_per_day` / `days_with_zero_nfc` /
  `burnout_risk` a `bolus_assistant.protocols_*` / `success_rate_pct`;
* cache reportu `gb024-v9` ⇒ **`gb024-v10`**.

⛔ Report popisuje data — žádná změna výpočtu dávky ani alarmů.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import insert

from models.bolus_suggestion import BolusSuggestion
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.meal_protocol import MealProtocol
from routers import export_report as er
import routers.report_html as rh
from utils.i18n import translator

UTC = timezone.utc
_BACKEND = Path(__file__).resolve().parents[1]


# ─── pomocníci ───────────────────────────────────────────────────────────────

def _render(*, advanced: dict | None = None, tir: float = 80.0, tbr1: float = 1.0,
            period_days: int = 14) -> str:
    """Plný render ``_build_html`` (vzor test_provoz_backend_2026_09_2x)."""
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0}, "tir_std_pct": tir}
    adv.update(advanced or {})
    data = er.ReportDataResponse(
        period_days=period_days, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=tir, tbr1_percent=tbr1, tar1_percent=max(0.0, 100 - tir - tbr1),
            below_target_percent=tbr1, total_readings=4000,
            avg_glucose=6.5, sensor_active_percent=95.0,
        ),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale="cs")


def _zdroj(nazev: str) -> str:
    return (_BACKEND / "routers" / nazev).read_text(encoding="utf-8")


# ═════════════════════════════════════════════════════════════════════════════
# (4) Cache reportu v10
# ═════════════════════════════════════════════════════════════════════════════

def test_cache_reportu_v10():
    """⭐ Dnes spadne (`gb024-v9`): P4 mění texty i data reportu ⇒ stará cache
    by až 15 min / do půlnoci servírovala staré rady a `estimated_rescue_g`.

    ⭐ N3 (28. 9. 2026): další změna textů/dat (CL-NEW-03/04, K2) ⇒ v11.

    ⭐ B31 (2. 10. 2026): trend mezi reporty, krevní tlak, zastaralé texty ⇒ v12.

    ⭐ B18 (2. 10. 2026): řádky TBR / TAR dvěma měřítky, nadpis hypo rizika
    podle konsenzu, pruhy Noc / Den, nová pole `tar_std_*` ⇒ v13.

    ⭐ B21 (2. 10. 2026): vážení časem, pokrytí časem, AGP, nejistota procent,
    bez MAGE ⇒ v14.

    ⭐ B19 (2. 10. 2026): GMI / CV / TITR bez hodnocení, indexy bez kategorií,
    65+ vysvětleně, oddíl „Zdroje" ⇒ v15."""
    assert rh._REPORT_CACHE_SCHEMA_VERSION == "gb024-v27"  # diakritika 20. 11. 2026: v25 → v26; V3-2 / V3-5 24. 11.: v27


# ═════════════════════════════════════════════════════════════════════════════
# (1) V5-9 — zbylé terapeutické rady ⇒ popis dat + „probrat s lékařem"
# ═════════════════════════════════════════════════════════════════════════════

# Doslovné věty (rady), které v šabloně reportu být nesmí. Grep celého
# `report_html.py` (i mimo seznam V5-9) — viz záznam PA-P4 „před → po".
_ZAKAZANE_RADY = [
    # V5-9 seznam
    "Zvazit dávkování k večeři nebo korekcí před spaním",
    "zkontrolovat večerní bolus a korekcí",
    "Zkontrolovat obědový bolus a časování",
    "zvazit méně agresivni dávkování",
    "Zvazit delší cekani mezi korekcemi",
    "Pravidlo 15-15 &#8212; 15g rychlých sacharidů okamzite",
    "Vhodne zdroje: dzus, glukozove tablety, cola",
    "15g sacharidů okamzite",
    "zkontrolujte dávkování a načasování inzulinu",
    # grep mimo seznam
    "Zvazit bazální dávku nebo korekcí před spaním",
    "zkontrolovat večerní bolus.",
    "Sledovat večerní bolus a čas.",
    "Zvazit pre-bolus nebo optimalizaci bazalnich dávek",
    "zkontrolovat bolus ke snídani a Dawn fenomén",
    "zkontrolovat obědový bolus a pohyb",
    "zkontrolovat načasování snídaňového bolusu",
    "sledovat načasování večerního bolusu",
    "zkontrolovat bolus a časování pro toto jídlo",
    "Zkontrolujte dávkování pro toto časové okno",
    "Zvazit dříve podání bolusu",
    "potrebujete o {ir_mod:.1f}% více inzulinu",
    "potrebujete o {ir_abs:.1f}% méně inzulinu",
    "Diskutujte s lékařem o úpravě bazální nebo bolusove dávky",
    "naznačuje moznou nedostatecnost bazálu",
    "naznačuje nedostatečný bazální inzulin",
    "Doporučení: Pravidlo 15-15",
    "Zvazit: male jídlo po aktivitě bez bolusu",
    "IF u DM1 vyžaduje upravu dávkování",
    "Optimum: podat 15-20 min před jídlem",
    "Léčba: 15g saccharidu",
    "ADA 15-15: ~15 g",
    "Zvažte s lékařem úpravě bazálu a časování",
    "Proberte s lékařem méně agresivni dávkování",
    "zvažte vyšetření na spánkovou apnoe",
    # bolus timing / bazál — „optimum" jako pokyn (P4, dokončení)
    "<strong>Optimum:</strong> 15-20 minut před jídlem",
    "Idealni: bolus -15 až -20 min před jídlem",
    "Idealni: -15 až -20 min před jídle",
    "Optimum: bazál = 40-50% z celkové TDD",
    "Ref: Doporuceny poměr basal:bolus",
    # \u-escapované varianty (šablona je místy psaná escapy)
    "15 g rychl\\xfdch sacharid\\u016f okam\\u017eit\\u011b",
    "15 g rychl\\xfdch sacharid\\u016f (\\u2248 3 kostky cukru",
]


def test_v5_9_sablona_reportu_bez_terapeutickych_rad():
    """⭐ Dnes spadne: šablona obsahuje rady „zvážit/zkontrolovat dávku",
    gramy léčby hypa a zdroje cukru (AUDIT-FIX 2.5, V5-9)."""
    src = _zdroj("report_html.py")
    nalezene = [r for r in _ZAKAZANE_RADY if r in src]
    assert not nalezene, nalezene


def _blok(label: str, **kw) -> dict:
    d = {"label": label, "hours": "x", "n": 600, "risk": "high"}
    d.update(kw)
    return d


def test_v5_9_tar_bloky_popis_a_lekar():
    html = _render(advanced={"tar_risk_blocks": [
        _blok("Noc", tar1_pct=30.0, tar2_pct=6.0, tar_episode_count=3),
        _blok("Ráno", tar1_pct=30.0, tar2_pct=6.0, tar_episode_count=3),
        _blok("Odpoledne", tar1_pct=30.0, tar2_pct=6.0, tar_episode_count=3),
        _blok("Večer", tar1_pct=30.0, tar2_pct=6.0, tar_episode_count=3),
    ]})
    for rada in ("Zvazit dávkování k večeři", "Zkontrolovat obědový bolus",
                 "Zvazit bazální dávku", "Zvazit pre-bolus"):
        assert rada not in html, rada
    # popis dat zůstává
    # 🟡 B20.7 (3. 10. 2026; změna existujícího testu k potvrzení): text bloku
    # = táž tabulka prahů jako semafor, s čísly a cíli (dřív „Vecerni
    # hyperglykemie (TAR1 30.0%)" / „Odpoledni hyperglykemie (TAR1 30.0%)").
    assert "<b>Večer: nad 13,9: 6,0 % (cíl &lt; 5 %); nad 10,0: 30,0 % (cíl &lt; 25 %)</b>" in html
    assert "<b>Odpoledne: nad 13,9: 6,0 % (cíl &lt; 5 %); nad 10,0: 30,0 % (cíl &lt; 25 %)</b>" in html
    # 🟡 D6-4 (5. 10. 2026, S5-78): bloky už nejmenují dávku („Davkovani
    # k veceri…", „Obedovy bolus…") — obecné „probrat s lékařem".
    assert "Dávkování k večeři a korekce před spaním probrat s lékařem" not in html
    assert "Obědový bolus a jeho načasování probrat s lékařem" not in html
    assert html.count("Tuto část dne probrat s lékařem.") >= 4


def test_v5_9_tar_bloky_stredni_riziko():
    html = _render(advanced={"tar_risk_blocks": [
        _blok("Noc", tar1_pct=16.0, tar2_pct=0.0, risk="medium"),
        _blok("Ráno", tar1_pct=16.0, tar2_pct=0.0, risk="medium"),
        _blok("Odpoledne", tar1_pct=16.0, tar2_pct=0.0, risk="medium"),
        _blok("Večer", tar1_pct=16.0, tar2_pct=0.0, risk="medium"),
    ]})
    for rada in ("zkontrolovat večerní bolus", "zkontrolovat obědový bolus",
                 "zkontrolovat bolus ke snídani", "Sledovat večerní bolus"):
        assert rada not in html, rada
    # 🟡 B20.7 (3. 10. 2026; změna existujícího testu k potvrzení): mezistupeň
    # „střední riziko" (15–25 %) zrušen ⇒ 16 % nad 10,0 a 0 % nad 13,9 = v cíli
    # (dřív „Vecerni hyperglykemie (TAR1 16.0%) — vecerni bolus a korekce …").
    assert "střední riziko" not in html
    assert "Večer: v cíli (nad 10,0: 16,0 %, nad 13,9: 0,0 %)" in html


def test_v5_9_tbr_bloky_rano_odpoledne_noc():
    html = _render(advanced={"hypo_risk_blocks": [
        _blok("Noc", tbr_pct=3.0, hypo_count=2, risk="medium"),
        _blok("Ráno", tbr_pct=6.0, hypo_count=2, risk="medium"),
        _blok("Odpoledne", tbr_pct=7.0, hypo_count=2),
    ]})
    assert "zkontrolovat načasování snídaňového bolusu" not in html
    assert "zkontrolovat obědový bolus a pohybovou aktivitu" not in html
    assert "sledovat načasování večerního bolusu" not in html
    # 🟡 B20.7 (3. 10. 2026; změna existujícího testu k potvrzení): text = táž
    # tabulka prahů jako semafor (dřív „Odpoledni propady (TBR 7.0%)" a
    # mezistupeň „Zvysene nocni riziko (TBR 3.0%)"). Noc 3 % bez údaje pod 3,0
    # (starý payload) ⇒ zelenou nejde potvrdit ⇒ „nelze hodnotit".
    assert "<b>Odpoledne: pod 3,9: 7,0 % (cíl &lt; 4 %)</b>" in html
    assert "<b>Ráno: pod 3,9: 6,0 % (cíl &lt; 4 %)</b>" in html
    assert "Zvýšené noční riziko" not in html
    assert "chybí údaj pod 3,0 / nad 13,9" in html


def test_v5_9_pravidla_tbr_stacking_m189():
    html = _render(tbr1=7.0, advanced={
        # 🟡 D2-2 (3. 10. 2026; změna existujícího testu): pravidlo „Časté
        # korekce" se ukáže jen při ≥ 20 dávkách se známým IOB
        # (STACKING_MIN_ZNAMYCH_DAVEK); payload bez `doses_with_iob` = „málo
        # dat" ⇒ doplněno 20 známých dávek (6 stacking), jinak beze změny.
        "stacking_stats": {"has_data": True, "stacking_pct": 30.0, "threshold_used": 1.5,
                           "total_stacking_events": 6, "doses_with_iob": 20,
                           "doses_unknown_iob": 0},
        "hypo_recovery_stats": {"avg_recovery_min": 70.0, "slow_recoveries": 6},
    })
    assert "méně agresivni dávkování" not in html
    assert "min. 2-3h" not in html
    assert "Pravidlo 15-15 &#8212;" not in html
    assert "dzus, glukozove tablety, cola" not in html
    # popis dat zůstává
    assert "Čas pod 3,9 mmol/L je 7,0%" in html
    assert "Časté korekce při vysokém IOB (30% dávek)" in html
    # 🟡 D2-2: pravidlo nese jmenovatel „k z n … (u m …)"
    assert ("s lékařem. &#8212; 6 z 20 dávek se známým aktivním inzulinem "
            "(u 0 dávek neznámý).") in html
    # 🟡 D1-1 (3. 10. 2026; změna existujícího testu): pravidlo M189 („Průměrná
    # doba zotavení … je 70 min … Postup léčby hypa probrat s lékařem") je
    # podle rozhodnutí majitele (b) PRYČ — bez hodnocení doby zotavení.
    assert "Průměrná doba zotavení z hypoglykemie je" not in html
    assert "Postup léčby hypa probrat s lékařem" not in html


def _hypo_ev(i: int) -> dict:
    ts = datetime(2026, 9, 1, 12, 0, tzinfo=UTC) + timedelta(days=i)
    return {"start": ts.isoformat(), "start_local": "14:00",
            "start_date_local": f"0{i + 1}.09.", "duration_min": 25, "nadir": 3.3,
            "level": 1, "nocturnal": False, "hour": 14, "root_cause": "Stacking"}


def test_v5_9_insight_zavazne_hypo_a_stacking():
    html = _render(advanced={
        "hypo_level2": 2,
        "hypo_events": [_hypo_ev(i) for i in range(3)],
    })
    assert "zkontrolujte dávkování a načasování inzulinu" not in html
    assert "min 2-3h" not in html
    assert "2x pod 3,0 mmol/L" in html
    # 🟡 D8-5 (6. 10. 2026, zbytek D6-4a): insight už nejmenuje dávkování —
    # dřív „Bezpecnostni priorita — davkovani a nacasovani inzulinu probrat".
    assert "2x pod 3,0 mmol/L. Probrat s lékařem." in html
    assert "dávkování a načasování inzulinu probrat s lékařem" not in html


def test_v5_9_m233_bez_gramu_lecby():
    """M233: karta „Vliv zaznamenané léčby" (hlavní report i lékařský souhrn)."""
    html = _render(advanced={
        "hypo_count": 5,
        "rescue_stats": {"total_rescue_events": 5, "paired_with_hypo": 3,
                         "avg_recovery_with_rescue_min": 20.0,
                         "avg_recovery_without_rescue_min": 50.0}})
    assert "15g sacharidů okamzite" not in html
    assert "Pravidlo 15-15" not in html
    assert "Zaznamenaná léčba: 3/5 příhod" in html


def test_v5_9_pravidlo_vysoky_bazal_a_nalacno():
    html = _render(advanced={
        "basal_bolus": {"basal_ratio": 65.0, "bolus_ratio": 35.0, "status": "high"},
        "night_stats": {"tir_percent": 70.0, "reading_count": 800, "min_cgm": 4.2,
                        "fasting_stats": {"median_fasting_cgm": 8.2}},
    })
    assert "o úpravě bazální nebo bolusove dávky" not in html
    assert "nedostatecnost bazálu" not in html
    assert "nedostatečný bazální inzulin" not in html
    # 🟡 D6-6 (5. 10. 2026, S5-12 / S5-10): jedno znění podílu bazálu + cit
    # L1-18 (dřív „Bazalni inzulin tvori 65% TDD (nad 60%)"); práh > 60 % beze změny.
    assert "Bazální inzulin: 65 % celkové denní dávky (ADA 2026 uvádí 30&#8211;50 %)" in html
    assert "(nad 60%)" not in html


def test_v5_9_wellness_insight_bez_potrebujete():
    # 🟡 B24.5 (3. 10. 2026; změna existujícího testu k potvrzení): dřív
    # `{"ir_modifier": 25.0}` bez počtu dní ⇒ „25.0%". Nově číslo jen při
    # ≥ 5 dnech v KAŽDÉ skupině (jinak „Malo dat"), česky „25 %".
    html = _render(advanced={"ir_modifier_data": {
        "ir_modifier": 25.0, "ir_method": "tdd_per_meal_auc",
        "good_days_used": 6, "bad_days_used": 5}})
    assert "potrebujete o 25.0% více inzulinu" not in html
    assert "o 25 % vyšší" in html
    html2 = _render(advanced={"ir_modifier_data": {"ir_modifier": 25.0}})
    assert "25 %" not in html2 and "Málo dat" in html2


# ── „vzorce v datech" (export → locales/cs.py) ──────────────────────────────

def _vzorce() -> list[dict]:
    adv = {
        "basal_bolus": {"correction_overshoot_count": 4},
        "hypo_count": 6, "hypo_nocturnal": 4,
        "dawn": {"detected": True, "avg_rise": 2.0},
        "hypo_hours": [(1, 20.0), (12, 15.0)],
        "fable_corr": {
            "hrv_next_tbr": {"r": -0.4, "n": 20},
            "steps_next_tbr": {"r": 0.4, "n": 20},
        },
    }
    return er._detect_patterns(adv)


def test_v5_9_vzorce_v_datech_bez_rad():
    """⭐ Dnes spadne: „Zvaž menší korekční dávky…", „zvaž menší večerní dávku
    nebo svačinu", „opatrnější korekce", „úprava ranního bazálního profilu"."""
    texty = " ".join(p["text"] for p in _vzorce())
    for rada in ("Zvaž menší korekční dávky", "menší večerní dávku nebo svačinu",
                 "opatrnější korekce", "úprava ranního bazálního profilu",
                 "cílenou úpravu", "svačina před spaním"):
        assert rada not in texty, rada
    assert texty.count("probrat s lékařem") >= 5


def test_v5_9_vzorce_en_neobsahuje_starou_radu():
    """EN katalog nesmí dál nést starou radu (překlad je P3 — zatím česky)."""
    tr = translator("en")
    # ⭐ úklid katalogu (run6, 3. 11. 2026): klíč `report.pattern.overcorrection.*`
    # se starou radou je z katalogu pryč úplně (nepoužívaný) ⇒ rada nemůže
    # vyjít ani přes překladač.
    from locales import en as _en
    assert "report.pattern.overcorrection.text" not in _en.MESSAGES
    assert not any("smaller correction doses" in v for v in _en.MESSAGES.values())
    assert "smaller evening" not in tr("report.pattern.steps.text", r=0.4, days=20)


# ═════════════════════════════════════════════════════════════════════════════
# (1b) O132 → B — ISF pro příčinu hypa: „blok, jinak den"
# ═════════════════════════════════════════════════════════════════════════════

def _odhad(den=None, den_n=0, bloky=None):
    from services import isf_service as isv

    def _u(isf, n, min_n):
        return isv.IsfUroven(isf=isf, pocet_korekci=n, min_korekci=min_n,
                             pouzitelny=isf is not None and n >= min_n)
    bl = {b: _u(None, 0, isv.MIN_KOREKCI_BLOK) for b in isv.BLOKY}
    for b, (isf, n) in (bloky or {}).items():
        bl[b] = _u(isf, n, isv.MIN_KOREKCI_BLOK)
    return isv.IsfOdhad(bloky=bl, den=_u(den, den_n, isv.MIN_KOREKCI_DEN),
                        k_okamziku=datetime.now(UTC), okno_dni=90)


def test_o132_b_isf_blok_jinak_den():
    """⭐ Dnes spadne (vrací celodenní 2,4). Modelová situace O132: 12 korekcí,
    celodenní ISF 2,4; ráno 6 korekcí s ISF 1,6 ⇒ hypo v 9:00 bere ranní 1,6."""
    from zoneinfo import ZoneInfo

    tz = ZoneInfo("Europe/Prague")
    rano = datetime(2026, 9, 10, 7, 0, tzinfo=UTC)   # 9:00 SELČ ⇒ blok „rano"
    odhad = _odhad(den=2.4, den_n=12, bloky={"rano": (1.6, 6)})
    assert er._isf_report_pro_udalost(odhad, rano, tz) == 1.6
    # blok nepoužitelný (málo korekcí) ⇒ celodenní
    assert er._isf_report_pro_udalost(
        _odhad(den=2.4, den_n=12, bloky={"rano": (1.6, 2)}), rano, tz) == 2.4
    # nic ⇒ None (volající použije zálohu)
    assert er._isf_report_pro_udalost(_odhad(den=2.4, den_n=3), rano, tz) is None


# ═════════════════════════════════════════════════════════════════════════════
# (2) O133 → „Odstranit" + (3) V3-6 aliasy — data reportu (PostgreSQL)
# ═════════════════════════════════════════════════════════════════════════════

def _today_local_midnight() -> datetime:
    return datetime.now(er.REPORT_TZ).replace(hour=0, minute=0, second=0, microsecond=0)


async def test_o133_hypo_bez_estimated_rescue_g(db, test_user):
    """⭐ Dnes spadne: každá hypo příhoda nese `estimated_rescue_g` (i jako None).
    Rozhodnutí majitele 27. 9. 2026 (O133): *„Odstranit"*."""
    konec = _today_local_midnight().astimezone(UTC) - timedelta(hours=12)
    start = konec - timedelta(hours=3)
    rows, ts, i = [], start, 0
    while ts < konec:
        # 60 min pod 3,9 uprostřed okna ⇒ jedna hypo příhoda
        v = 3.2 if start + timedelta(minutes=60) <= ts < start + timedelta(minutes=120) else 6.5
        rows.append(dict(user_id=test_user.id, value=v, timestamp=ts,
                         source="dexcom_share", is_calibration=False,
                         is_deleted=False, idempotency_key=f"p4-o133-{i}"))
        ts += timedelta(minutes=5)
        i += 1
    await db.execute(insert(GlucoseReading), rows)
    await db.flush()
    data = await er.build_report_data(test_user, 7, db)
    hypo = data.advanced.get("hypo_events") or []
    assert hypo, "test musí mít aspoň jednu hypo příhodu"
    assert all("estimated_rescue_g" not in ev for ev in hypo), hypo
    assert "isf_rescue_available" not in data.advanced


async def test_v3_6_aliasy_pryc(db, test_user):
    """⭐ Dnes spadne: data nesou aliasy z V3-A (1 verze; ⚖️ O154 — po B2 pryč)."""
    konec = _today_local_midnight().astimezone(UTC)
    y = konec - timedelta(hours=12)
    # CGM (bez něj se sekce `advanced` nepočítají) — 3 h po 5 min, 6,0 mmol/L
    await db.execute(insert(GlucoseReading), [
        dict(user_id=test_user.id, value=6.0, timestamp=y - timedelta(minutes=5 * i),
             source="dexcom_share", is_calibration=False, is_deleted=False,
             idempotency_key=f"p4-v36-cgm-{i}") for i in range(36)])
    db.add(InsulinDose(user_id=test_user.id, amount=4.0, insulin_type="rapid",
                       insulin_name="Fiasp", timestamp=y, source="novopen6",
                       idempotency_key="p4-v36-1", is_deleted=False, is_prime=False))
    db.add(BolusSuggestion(user_id=test_user.id, suggested_dose=3.0, created_at=y))
    for k, s in enumerate([True, False]):
        db.add(MealProtocol(user_id=test_user.id, outcome_evaluated=True, success=s,
                            created_at=y - timedelta(hours=k),
                            updated_at=y - timedelta(hours=k)))
    await db.flush()
    data = await er.build_report_data(test_user, 7, db)
    eng = data.advanced["engagement_stats"]
    for k in ("avg_nfc_scans_per_day", "days_with_zero_nfc", "burnout_risk"):
        assert k not in eng, k
    assert eng["days_with_recorded_pen_dose"] == 1
    ba = data.advanced["bolus_assistant"]
    for k in ("protocols_evaluated", "protocols_successful", "success_rate_pct"):
        assert k not in ba, k
    assert ba["meal_success_rate_pct"] == 50.0


def test_v3_6_renderer_necte_alias():
    """⭐ Dnes spadne: renderer bral starý alias `success_rate_pct` jako zálohu
    ⇒ po odstranění aliasu z dat se nesmí objevit číslo z cizího klíče."""
    html = _render(advanced={"bolus_assistant": {
        "total_suggestions": 2, "confirmed": 1, "success_rate_pct": 66.7,
        "protocols_evaluated": 3, "protocols_successful": 2,
        "confidence_breakdown": {}}})
    assert "67%" not in html
    assert "zatím nevyhodnoceno" in html


def test_v3_6_zdroj_bez_aliasu():
    src = _zdroj("export_report.py")
    for k in ('"avg_nfc_scans_per_day"', '"days_with_zero_nfc"', '"burnout_risk"',
              '"protocols_evaluated"', '"protocols_successful"'):
        assert k not in src, k
    # O133: odhad gramů léčby hypa se nikde nezapisuje (zmínka v komentáři OK)
    assert not re.search(r"""\[["']estimated_rescue_g["']\]\s*=""", src)
    assert not re.search(r"""["']isf_rescue_available["']\]\s*=""", src)

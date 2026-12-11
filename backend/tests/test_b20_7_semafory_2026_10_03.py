"""⭐ B20.7 (M-133) + NOC-REP-02 — semafory bloků dne: jedna tabulka prahů.

Runbook ``docs/audit-medicinsky-2026-10/RUNBOOK-PRO-AGENTA-2026-09-29.md``
oddíl „### B20.7", nález NOC-REP-02 (``docs/audit-overeni-2026-10-02/VYSLEDKY.md``).

| stav | podmínka |
|---|---|
| 🔴 hypo | pod 3,0 ≥ 1 % NEBO pod 3,9 ≥ 4 % (65+ ≥ 1 %) |
| 🔴 vysoko | nad 13,9 ≥ 5 % NEBO nad 10,0 ≥ 25 % |
| 🟢 v cíli | všechny podmínky splněné |
| ⚪ málo dat | čas se senzorem < 70 % času bloku za období |

Každý test „dnes spadne → po opravě projde" (kromě regresního NOC-REP-02,
který opravil už B20.2 — tady hlídá, že to tak zůstane). Bez DB.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from routers import export_report as er
import routers.report_html as rh
from services import denni_okna

UTC = timezone.utc
PRAHA = ZoneInfo("Europe/Prague")


def _lok(d: int, h: int, m: int = 0) -> datetime:
    """Pražský čas 2026-09-(d) h:m → UTC."""
    return datetime(2026, 9, d, h, m, tzinfo=PRAHA).astimezone(UTC)


def _rada(dny: int, hodnota=lambda ts: 6.0) -> list:
    """Souvislá 5min řada (Dexcom) přes ``dny`` celých pražských dnů od 1. 9."""
    t0 = _lok(1, 0, 0)
    out = []
    for k in range(dny * 288):
        ts = t0 + timedelta(minutes=5 * k)
        out.append(SimpleNamespace(timestamp=ts, value=hodnota(ts)))
    return out


def _render(advanced: dict, locale: str = "cs") -> str:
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
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _blok(label: str, **kw) -> dict:
    d = {"label": label, "hours": "x", "n": 600, "pokryti_pct": 95.0}
    d.update(kw)
    return d


def _hypo(label: str, tbr: float, tbr2: float, *, senior=False, pokryti=95.0) -> dict:
    return _blok(label, tbr_pct=tbr, tbr2_pct=tbr2, hypo_count=1, senior=senior,
                 pokryti_pct=pokryti,
                 **er.hypo_semafor_b207(tbr, tbr2, pokryti, senior=senior, n=600))


def _hyper(label: str, tar: float, tar2: float, *, pokryti=95.0) -> dict:
    return _blok(label, tar1_pct=tar, tar_std_pct=tar, tar2_pct=tar2,
                 tar_episode_count=1, tir_high=10.0, pokryti_pct=pokryti,
                 **er.hyper_semafor_b207(tar, tar2, pokryti, n=600))


def _adv_vse() -> dict:
    """Všechny stavy a bloky (pro cs i en render)."""
    return {
        "hypo_risk_blocks": [
            _hypo("Noc", 2.0, 2.0),          # 🔴 pod 3,0
            _hypo("Ráno", 6.0, 0.0),         # 🔴 pod 3,9
            _hypo("Odpoledne", 1.2, 0.2),    # 🟢
            _hypo("Večer", 5.0, 1.5),        # 🔴 obojí
            _hypo("Pozdní večer", 0.0, 0.0, pokryti=40.0),  # ⚪
        ],
        "tar_risk_blocks": [
            _hyper("Noc", 30.0, 6.0),
            _hyper("Ráno", 26.0, 0.0),
            _hyper("Odpoledne", 30.0, 1.0),
            _hyper("Večer", 16.0, 0.0),
            _hyper("Pozdní večer", 40.0, 6.0),
        ],
    }


# ─── jedna tabulka prahů ─────────────────────────────────────────────────────

def test_jedna_tabulka_prahu_hypo_2026_10_03():
    s = er.hypo_semafor_b207
    assert s(3.9, 0.9, 100.0)["risk"] == "low"
    assert s(4.0, 0.0, 100.0)["risk"] == "high"
    r = s(2.0, 1.0, 100.0)
    assert r["risk"] == "high" and [p["metrika"] for p in r["porusene"]] == ["pod_3_0"]
    assert s(3.0, 0.5, 69.9)["risk"] == "nodata"
    assert s(3.0, 0.5, 70.0)["risk"] == "low"


def test_jedna_tabulka_prahu_hyper_bez_mezistupne_2026_10_03():
    s = er.hyper_semafor_b207
    assert s(24.9, 4.9, 100.0)["risk"] == "low"
    assert s(25.0, 0.0, 100.0)["risk"] == "high"
    assert s(10.0, 5.0, 100.0)["risk"] == "high"
    # dřív 15–25 % = „medium" (oranžová) — nově jen dva stavy + šedá
    assert s(16.0, 0.0, 100.0)["risk"] == "low"


def test_senior_65_pod_3_9_od_1_procenta_2026_10_03():
    assert er.hypo_semafor_b207(2.0, 0.0, 100.0)["risk"] == "low"
    assert er.hypo_semafor_b207(2.0, 0.0, 100.0, senior=True)["risk"] == "high"
    html = _render({"hypo_risk_blocks": [_hypo("Ráno", 2.0, 0.0, senior=True)]})
    assert "<b>Ráno: pod 3,9: 2,0 % (cíl &lt; 1 % (65+))</b>" in html
    assert "(65+: pod 3,9 &#8805; 1 %)" in html


def test_zelena_jen_kdyz_vse_splneno_2026_10_03():
    """pod 3,9 3 % (OK), ale pod 3,0 1 % ⇒ 🔴 (dřív „medium" jen z TBR);
    chybí údaj pod 3,0 ⇒ zelenou nejde potvrdit ⇒ ⚪."""
    assert er.hypo_semafor_b207(3.0, 1.0, 100.0)["risk"] == "high"
    r = er.hypo_semafor_b207(3.0, None, 100.0)
    assert r["risk"] == "nodata" and r["duvod_nodata"] == "chybi_udaj"


# ─── výpočet bloků z času (váhy B21.1) ───────────────────────────────────────

def test_model_noc_2_procent_vse_pod_3_0_2026_10_03():
    """Model runbooku: noc pod 3,9 2 %, z toho vše pod 3,0 ⇒ dnes „✓ Nocni
    profil v norme" / „Zvysene" → nově 🔴 „pod 3,0: 2 % (cil < 1 %)"."""
    nizke = {_lok(3, 2, 0) + timedelta(minutes=5 * k) for k in range(10)}
    rows = _rada(7, lambda ts: 2.8 if ts in nizke else 6.0)
    noc = {b["label"]: b for b in er._calc_hypo_risk_blocks(rows, days=7)}["Noc"]
    assert noc["tbr_pct"] == 2.0 and noc["tbr2_pct"] == 2.0
    assert noc["pokryti_pct"] == 100.0
    assert noc["risk"] == "high"
    html = _render({"hypo_risk_blocks": er._calc_hypo_risk_blocks(rows, days=7)})
    assert "<b>Noc: pod 3,0: 2,0 % (cíl &lt; 1 %)</b>" in html
    assert "Noční profil v normě" not in html


def test_model_rano_6_procent_cervena_i_text_2026_10_03():
    """Model: ráno pod 3,9 6 % ⇒ dnes 🔴 bez textu (text až od 10 %, mezi
    5–10 % „Zvysene") → nově 🔴 + „pod 3,9: 6 % (cil < 4 %)"."""
    nizke = set()
    for d in range(1, 11):
        for k in range(4 + (1 if d <= 3 else 0)):
            nizke.add(_lok(d, 8, 0) + timedelta(minutes=5 * k))
    rows = _rada(10, lambda ts: 3.5 if ts in nizke else 6.0)
    rano = {b["label"]: b for b in er._calc_hypo_risk_blocks(rows, days=10)}["Ráno"]
    assert rano["tbr_pct"] == 6.0 and rano["risk"] == "high"
    html = _render({"hypo_risk_blocks": er._calc_hypo_risk_blocks(rows, days=10)})
    assert "<b>Ráno: pod 3,9: 6,0 % (cíl &lt; 4 %)</b>" in html
    assert "Zvýšené ranní riziko" not in html


def test_minimum_dat_blok_70_procent_casu_2026_10_03():
    """Model: Libre po 1 min, 12 čtení ve večerním bloku = 12 min ⇒ dnes
    hodnoceno (≥ 12 čtení) → nově ⚪ „málo dat" (pokrytí < 70 % času)."""
    rows = [SimpleNamespace(timestamp=_lok(1, 19, 0) + timedelta(minutes=k), value=6.0)
            for k in range(12)]
    vecer = {b["label"]: b for b in er._calc_hypo_risk_blocks(rows, days=1)}["Večer"]
    assert vecer["n"] == 12
    assert vecer["risk"] == "nodata" and vecer["duvod_nodata"] == "pokryti"
    assert vecer["pokryti_pct"] < 70
    # 70 % času bloku (4 h × 0,7 = 168 min) už stačí
    rows = [SimpleNamespace(timestamp=_lok(1, 18, 0) + timedelta(minutes=5 * k), value=6.0)
            for k in range(36)]
    vecer = {b["label"]: b for b in er._calc_hypo_risk_blocks(rows, days=1)}["Večer"]
    assert vecer["pokryti_pct"] >= 70 and vecer["risk"] == "low"
    html = _render({"hypo_risk_blocks": er._calc_hypo_risk_blocks(
        [SimpleNamespace(timestamp=_lok(1, 19, 0) + timedelta(minutes=k), value=6.0)
         for k in range(12)], days=1)})
    assert "% času bloku za období (potřeba &#8805; 70 %)" in html


def test_procenta_z_casu_ne_z_poctu_cteni_2026_10_03():
    """Libre: 1min data 0:00–1:00 vše 3,5, pak 15min historie 1:00–6:00 vše
    6,0 ⇒ podle počtu čtení ~75 % pod 3,9, podle času ~17 %."""
    rows = [SimpleNamespace(timestamp=_lok(1, 0, 0) + timedelta(minutes=k), value=3.5)
            for k in range(60)]
    rows += [SimpleNamespace(timestamp=_lok(1, 1, 0) + timedelta(minutes=15 * k), value=6.0)
             for k in range(1, 21)]
    noc = {b["label"]: b for b in er._calc_hypo_risk_blocks(rows, days=1)}["Noc"]
    assert 15.0 <= noc["tbr_pct"] <= 25.0


def test_tar_bloky_z_casu_a_bez_mezistupne_2026_10_03():
    """Ráno 16 % nad 10,0 ⇒ dnes „medium" (oranžová) → nově 🟢 s čísly."""
    vysoke = set()
    for d in range(1, 8):
        for k in range(12):
            vysoke.add(_lok(d, 7, 0) + timedelta(minutes=5 * k))
    rows = _rada(7, lambda ts: 11.0 if ts in vysoke else 6.0)
    rano = {b["label"]: b for b in er._calc_tar_risk_blocks(rows, days=7)}["Ráno"]
    assert rano["tar_std_pct"] == 16.7 and rano["risk"] == "low"
    html = _render({"tar_risk_blocks": er._calc_tar_risk_blocks(rows, days=7)})
    assert "Ráno: v cíli (nad 10,0: 16,7 %, nad 13,9: 0,0 %)" in html
    assert "střední riziko" not in html


# ─── semafor a text: stejné prahy ────────────────────────────────────────────

def test_semafor_a_text_stejne_prahy_2026_10_03():
    html = _render(_adv_vse())
    # 🔴 bloky: text s porušenými podmínkami a cíli
    assert "<b>Noc: pod 3,0: 2,0 % (cíl &lt; 1 %)</b>" in html
    assert "<b>Večer: pod 3,0: 1,5 % (cíl &lt; 1 %); pod 3,9: 5,0 % (cíl &lt; 4 %)</b>" in html
    assert "<b>Noc: nad 13,9: 6,0 % (cíl &lt; 5 %); nad 10,0: 30,0 % (cíl &lt; 25 %)</b>" in html
    # 🟢 jen s čísly
    assert "&#10003; Odpoledne: v cíli (pod 3,9: 1,2 %, pod 3,0: 0,2 %)" in html
    assert "&#10003; Večer: v cíli (nad 10,0: 16,0 %, nad 13,9: 0,0 %)" in html
    # ⚪ málo dat
    assert "senzor pokryl jen 40 % času bloku za období" in html
    # ⛔ staré texty s vlastními prahy a mezistupně
    for stary in ("Noční profil v normě", "Ranní profil přijatelný", "Zvýšené noční riziko",
                  "Zvýšené ranní riziko", "Vysoké ranní riziko", "střední riziko",
                  "Střední: TBR 2-5%", "&gt;0,5 hypo/den",
                  "Střední: TAR1 15&#8211;25% nebo TAR2 1&#8211;5%"):
        assert stary not in html, stary
    # ⚖️ nápověda: praxe, ne konsenzus
    assert "jsou praxe GlucoBite (aby si semafor a text neodporovaly), ne konsenzus" in html


def test_souhrn_tar_jen_cervene_bloky_2026_10_03():
    """Lékařský souhrn: TAR text jen u 🔴 bloku (dřív „TAR1 > 5 %" i u zeleného)."""
    html = _render({"tar_risk_blocks": [_hyper("Večer", 16.0, 0.0)]})
    assert "&#9651; TAR Večer" not in html
    html = _render({"tar_risk_blocks": [_hyper("Večer", 30.0, 0.0)]})
    assert "&#9651; TAR Večer" in html


def test_senior_z_reportu_prehodnoti_bloky_2026_10_03():
    """Starý payload bez `porusene` (cache) ⇒ přehodnotí se tabulkou B20.7."""
    html = _render({"hypo_risk_blocks": [
        {"label": "Ráno", "hours": "06-12", "tbr_pct": 6.0, "tbr2_pct": 0.0,
         "n": 600, "risk": "medium", "hypo_count": 2}]})
    assert "<b>Ráno: pod 3,9: 6,0 % (cíl &lt; 4 %)</b>" in html


# ─── NOC-REP-02: karta Noc = tabulka = semafor ───────────────────────────────

def test_noc_rep_02_karta_noc_a_tabulka_shodne_2026_10_03():
    """Model: Dexcom 01:00–01:20 a 02:05–02:25 pod 3,9, mezi tím 40 min
    v normě ⇒ tabulka 2 epizody, karta Noc 2× (dřív „1 shluk 90 min"),
    semafor bloku Noc 2 epizody. (Opraveno už v B20.2 — regrese.)"""
    nizke = ({_lok(1, 1, 0) + timedelta(minutes=5 * k) for k in range(5)}
             | {_lok(1, 2, 5) + timedelta(minutes=5 * k) for k in range(5)})
    rows = _rada(1, lambda ts: 3.5 if ts in nizke else 6.0)
    ev = er.detect_hypo_events(rows)
    assert len(ev) == 2
    noc = er._calc_night_safety(rows, [], denni_okna.NOC, ev)
    assert noc["hypo_clusters"] == 2
    assert noc["max_hypo_duration_min"] <= 30
    blok = {b["label"]: b for b in er._calc_hypo_risk_blocks(rows, days=1)}["Noc"]
    assert blok["hypo_count"] == 2


# ─── angličtina ──────────────────────────────────────────────────────────────

def test_anglicky_report_b207_2026_10_03():
    html = _render(_adv_vse(), locale="en")
    for cz in ("v cíli", "pod 3,0:", "pod 3,9:", "nad 10,0:", "nad 13,9:", "(cíl &lt;",
               "probrat s lékařem", "Možné souvislosti", "málo dat", "senzor pokryl",
               "praxe GlucoBite", "Červená =", "Zelená =", "Šedá ="):
        assert cz not in html, cz
    assert "Night: below 3.0: 2.0 % (target &lt; 1 %)" in html

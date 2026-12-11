"""⭐ D2-3 (3. 10. 2026, K-D1-3, K-D1-4, K-D1-5) — doba zotavení: zbytky
hodnocení pryč.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D1-A-D2-2026-10-03.md``
oddíl „### D2-3":

a) karty „Vliv léčby" (M233, M242, blok v sekci hyp): obě čísla stejnou
   neutrální barvou, ⛔ 🟢/🔴, ⛔ zelené / červené pozadí; texty „popis dat,
   ne důkaz účinku" a „Zaznamenaná léčba: x/y příhod" zůstávají;
b) pravidlo M193: jen výzva k zápisu léčby (aspoň 1 hypo a méně než polovina
   se záznamem), ⛔ práh 60 min, ⛔ doba zotavení a „tak dlouho" ve větě;
c) názvy: „Recovery" → „Doba zotavení", osa R05 „Doba od podání léčby (min)";
   „Recovery" v CZ reportu jen u údajů z hodinek / prstenu.

Modely: s léčbou 30 / bez 65 min ⇒ obě neutrálně; M193: 4 hypa, 1 se
záznamem, bez léčby 65 min ⇒ jen výzva „1/4".

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc
T0 = datetime(2026, 9, 20, 10, 0, tzinfo=UTC)

_ZELENA_CERVENA = ("#2E7D32", "#1B5E20", "#388E3C", "#E8F5E9", "#A5D6A7",
                   "#C62828", "#B71C1C", "#FFEBEE")


def _ev(i: int, *, zotaveni: int = 40, rescue: bool = False) -> dict:
    ts = T0 + timedelta(days=i)
    return {"start": ts.isoformat(), "start_local": "12:00",
            "start_date_local": f"{i + 1:02d}.09.", "duration_min": 20,
            "nadir": 3.2, "level": 1, "nocturnal": False, "hour": 12,
            "recovery_time_min": None, "root_cause": "Nezjistena",
            "ongoing_at_data_end": False, "konec_pozorovan": True,
            "zotaveni_min": zotaveni, "has_rescue": rescue}


def _r05() -> dict:
    def _h(zot, delta, grams):
        return {"has_rescue": True, "rescue_delta_min": delta,
                "zotaveni_min": zot, "recovery_time_min": 15,
                "nadir_offset_min": 10, "rescue_amount_raw": grams / 5,
                "rescue_unit_type": "kostky", "rescue_grams": grams,
                "rescue_carb_type": "sucrose", "nadir": 3.1}
    return er._compute_rescue_efficacy([
        _h(35, 10, 15.0), _h(40, 5, 10.0), _h(30, 20, 20.0),
        _h(45, 10, 15.0), _h(50, 15, 10.0)])


def _render(*, hypo: int = 4, paired: int = 1, s_lecbou=30.0, bez_lecby=65.0,
            r05: bool = False, locale: str = "cs") -> str:
    now = datetime.now(UTC)
    events = [_ev(i, rescue=i < paired) for i in range(hypo)]
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0},
           "tir_std_pct": 80.0, "hypo_count": hypo, "hypo_events": events,
           "hypo_recovery_stats": er.statistika_zotaveni_d1(events),
           "rescue_stats": {"total_rescue_events": paired,
                            "paired_with_hypo": paired,
                            "avg_recovery_with_rescue_min": s_lecbou,
                            "avg_recovery_without_rescue_min": bez_lecby}}
    if r05:
        adv["rescue_efficacy"] = _r05()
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


def _usek(html: str, kotva: str, za: int = 1400, pred: int = 0) -> str:
    i = html.index(kotva)
    return html[max(0, i - pred):i + za]


# ─── (a) karty „Vliv léčby" ──────────────────────────────────────────────────

def test_karty_vliv_lecby_neutralne_2026_10_03():
    html = _render()
    # 🟡 D6-3 (5. 10. 2026, S5-98): nadpisy obou karet „Vliv (zaznamenane) lecby
    # na dobu zotaveni z hypo" → „Doba zotaveni se zapsanou lecbou a bez ni";
    # karty se teď rozliší stylem před nadpisem (text je u obou stejný).
    _nadpis = "&#9889; Doba zotavení se zapsanou léčbou a bez ní"
    karty = [
        _usek(html, 'padding:8px 14px;font-size:12px;font-weight:700">' + _nadpis, pred=300),   # M233
        _usek(html, 'color:#37474F;margin-bottom:4px">' + _nadpis, za=1100, pred=120),        # M242
    ]
    for k in karty:
        assert "&#128994;" not in k and "&#128308;" not in k   # ⛔ 🟢 / 🔴
        for barva in _ZELENA_CERVENA:
            assert barva not in k, barva
        assert "S léčbou" in k and "Bez léčby" in k
    # obě čísla stejnou barvou
    m233 = re.findall(r'font-size:34px;font-weight:800;color:(#[0-9A-F]{6})">(\d+)<', karty[0])
    assert m233 == [("#37474F", "30"), ("#37474F", "65")]
    m242 = re.findall(r'font-size:20px;font-weight:800;color:(#[0-9A-F]{6})">(\d+) min<', karty[1])
    assert m242 == [("#37474F", "30"), ("#37474F", "65")]
    # texty zůstávají
    assert "popis dat, ne důkaz účinku" in karty[0]
    assert "Zaznamenaná léčba: 1/4 příhod" in karty[0]
    assert "Zaznamenaná léčba: 1/4 příhod" in karty[1]


def test_blok_sekce_hyp_neutralne_a_nazev_2026_10_03():
    html = _render()
    blok = _usek(html, "&#129657; <b>Zaznamenaná léčba:</b> 1/4 příhod", za=700, pred=200)
    assert "Průměrná doba zotavení se zaznamenanou léčbou: <b>30 min</b>" in blok
    assert "Průměrná doba zotavení bez záznamu léčby: <b>65 min</b>" in blok
    for barva in _ZELENA_CERVENA:
        assert barva not in blok, barva
    assert "Průměrná recovery" not in html


# ─── (b) M193 ────────────────────────────────────────────────────────────────

# 🟡 R-1.7 (6. 10. 2026, N-4): dřív „… (1/4). Zapisujte léčbu tlačítkem 🩹 Léčba
# hypo — popis v reportu pak bude úplnější." (pokyn pacientovi) → popis
# chybějících dat. Předmět testu (věta jen při < polovině, bez prahu 60 min) beze změny.
_M193 = ("Méně než polovina hypoglykémií má zaznamenanou léčbu (1/4). "
         "Chybí data: u ostatních příhod léčba není zapsaná &#8212; popis doby "
         "zotavení je proto neúplný.")


def test_m193_jen_vyzva_1_ze_4_2026_10_03():
    html = _render()
    assert _M193 in html
    assert "Zapisujte léčbu" not in html  # 🟡 R-1.7
    assert "tak dlouho" not in html
    assert "recovery bez" not in html


def test_m193_bez_prahu_60_min_2026_10_03():
    """Dřív jen při průměru bez léčby > 60 min — teď i při 20 min / bez čísla."""
    assert _M193 in _render(bez_lecby=20.0)
    assert _M193 in _render(bez_lecby=None, s_lecbou=None)
    # polovina a víc se záznamem ⇒ výzva není; bez hyp výzva není
    assert "Méně než polovina hypoglykémií" not in _render(paired=2)
    assert "Méně než polovina hypoglykémií" not in _render(hypo=0, paired=0)


# ─── (c) názvy ───────────────────────────────────────────────────────────────

def test_recovery_jen_u_hodinek_a_prstenu_2026_10_03():
    html = _render(r05=True)
    assert "Doba od podání léčby (min)" in html
    assert "Recovery od rescue" not in html
    assert ">Doba zotavení</th>" in html
    assert ">Recovery</th>" not in html
    assert "min od podání léčby (nadir" in html
    assert "zkraceni recovery" not in html
    # žádné „recovery" v reportu bez dat z hodinek / prstenu
    viditelny = re.sub(r"<[^>]+>", " ", re.sub(r"<script\b.*?</script>", " ", html, flags=re.S))
    assert re.findall(r"(?i)recovery", viditelny) == []


def test_lecba_0_bez_zkraceni_recovery_2026_10_03():
    html = _render(paired=0, s_lecbou=None, bez_lecby=None)
    assert "Léčba zaznamenána: 0/4 příhod." in html
    assert "zkraceni recovery" not in html
    # 🟡 R-1.7 (6. 10. 2026, N-4): dřív „Pouzivejte tlacitko … popis doby zotaveni
    # s lecbou a bez lecby pak bude uplnejsi" → popis chybějících dat.
    assert ("Chybí data: bez zapsané léčby nelze popsat dobu zotavení s léčbou "
            "a bez léčby.") in html
    assert "Používejte tlačítko" not in html


def test_regenerace_z_prstenu_nedotcena_2026_10_03():
    """⛔ Nesahat: „Recovery 20" a „Recovery (regenerace)" = Oura, ne hypo."""
    import inspect
    src = inspect.getsource(rh)
    assert "<b>Recovery 20</b>" in src
    assert "<b>Recovery (regenerace)</b>" in src


def test_anglicky_report_d2_3_2026_10_03():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    for kw in ({}, {"r05": True}, {"paired": 0, "s_lecbou": None, "bez_lecby": None}):
        html = _render(locale="en", **kw)
        assert _czech_hits(html) == [], kw
    html = _render(locale="en", r05=True)
    assert "Fewer than half of hypoglycaemic events have a recorded treatment (1/4)" in html
    assert "Time from treatment (min)" in html
    assert ">Recovery time</th>" in html
    assert "With treatment" in html and "Without treatment" in html

"""Klidový tep v reportu pro lékaře — podle PRIORITY ZDROJŮ a jejich PŘÍTOMNOSTI.

Rozhodnutí majitele 23. 9. 2026: *„když někdo nemá Oura ring, tak ať se kreslí
Garmin a podobně → podle priorit zařízení!"* (a připomínka, že priority
zdrojů + jejich fyzická přítomnost se už rozhodovaly — 27. 8. a 9. 9. 2026).

Do téhle opravy bral report tep JEN z Oury (``advanced["oura"]["avg_rhr"]``)
a kdo měl jen Garmin, neviděl nic. Co se tu hlídá:

1. ⭐ pacient BEZ Oury, S Garminem ⇒ v reportu je Garminův tep a je u něj
   NAPSÁNO, že je Garminův.
2. ⭐ pacient s Ourou I Garminem ⇒ vyhraje prioritnější (registr
   ``wearable_source_priority``: Oura → Garmin → HC; volba uživatele ho
   přesune dopředu) a řekne se který.
3. ⭐ pacient BEZ obojího ⇒ ❔ „nevíme" / „zdroj není" — ⛔ ne prázdno,
   ⛔ ne nula. Plus 🔴 „zdroj má, ale mlčí" jako třetí stav.
4. ⭐ přepnutí zdroje uprostřed období ⇒ v reportu PŘIZNANÉ; hlavní číslo
   je jen z jednoho zdroje (Oura a Garmin měří jinou veličinu).
5. ⭐ pacient JEN s Ourou ⇒ blok ``advanced["oura"]`` i sekce Oura v HTML
   jsou BYTE-IDENTICKÉ s dnešním stavem; starý JSON bez bloku = sekce se
   nekreslí (žádná tichá změna).
6. ⚠️ zlom Garminovy metody 27. 8. 2026 (MIN(HR) → 7denní průměr) je v
   reportu přiznaný, datum se bere z JEDINÉ konstanty ve službě priorit.
7. ⭐ fail-safe: resolver selže ⇒ stav ``fallback`` se ŘEKNE, report nespadne.

⚠️ Bez databáze: rozhodování se testuje falešnou session (stejný vzor jako
``test_wearable_source_priority_2026_08.py``). ``report_html`` vyžaduje
Python 3.12.

    python -m pytest tests/test_report_klidovy_tep_priorita_zdroju_2026_09_23.py -q
"""
from __future__ import annotations

import asyncio
import copy
import os
import re
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "Qx7vLmPz3RtWnKdY8sJfHb2Ge5AcVu9M")
os.environ.setdefault("ADMIN_PASSWORD", "Zk9Wm3Qx7vLmPz3RtWnKdY8sJf")

from routers import export_report as er  # noqa: E402
import routers.report_html as rh  # noqa: E402
from services import wearable_source_priority as wsp  # noqa: E402
from services import wearable_source_registry as wsr  # noqa: E402


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — bez PostgreSQL."""
    yield


def _run(coro):
    return asyncio.run(coro)


# ── falešná session: řádky v pořadí dotazů = pořadí priority ──────────────
class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _FakeDB:
    def __init__(self, *batches):
        self._batches = list(batches)
        self.calls = 0

    async def execute(self, _stmt):
        self.calls += 1
        return _FakeResult(self._batches.pop(0) if self._batches else [])


def _own(**connected):
    return {k: wsr.SourceOwnership(key=k, label=wsr.label_for(k), connected=v)
            for k, v in connected.items()}


def _overview(*, oura=None, garmin=None, hc=None, days=None):
    return wsr.build_overview(_own(oura=oura, garmin=garmin, health_connect=hc), days or {})


D_FROM = date(2026, 9, 1)
D_TO = date(2026, 9, 14)


def _days(start: date, values):
    return [(date(start.year, start.month, start.day + i), v) for i, v in enumerate(values)]


def _rhr_block(*, oura=(), garmin=(), hc=(), overview=None, prefs=None):
    """Zavolá ``_calc_resting_hr_block`` nad falešnou DB.

    Pořadí dávek musí odpovídat pořadí priority (Oura → Garmin → HC), resp.
    volbě uživatele — proto se skládá podle ``priority_for``.
    """
    by = {"oura": list(oura), "garmin": list(garmin), "health_connect": list(hc)}
    order = wsp.priority_for("resting_hr", user_prefs=prefs)
    db = _FakeDB(*(by[k] for k in order))
    return _run(er._calc_resting_hr_block(7, db, D_FROM, D_TO, prefs, overview))


def _render(advanced: dict) -> str:
    now = datetime.now(timezone.utc)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0}, "tir_std_pct": 80.0}
    adv.update(advanced)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
                             below_target_percent=1.0, total_readings=4000,
                             avg_glucose=6.5, sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(),
        quality=er.ReportDataQuality(has_garmin_data=False),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale="cs")


def _rhr_section(markup: str) -> str:
    """Vyřízne sekci „Klidový tep" (od nadpisu po další ``<div class="sec">``)."""
    m = re.search(r'<div class="sec"><div class="st">&#10084;&#65039; Klidov&#253; tep</div>.*?(?=<div class="sec">|$)',
                  markup, re.S)
    return m.group(0) if m else ""


# ═══════════════════════════════════════════════════════════════════════════
#  1. Bez Oury, s Garminem ⇒ Garminův tep + napsáno, že je Garminův
# ═══════════════════════════════════════════════════════════════════════════
def test_bez_oury_s_garminem_kresli_garmin_a_rekne_to():
    ov = _overview(oura=False, garmin=True, hc=None, days={"garmin": 10})
    blk = _rhr_block(garmin=_days(D_FROM, [52, 54, 53, 51, 55]), overview=ov)
    assert blk["state"] == "data"
    assert blk["source"] == "garmin"
    assert blk["source_label"] == wsr.label_for("garmin")
    assert blk["avg"] == 53.0
    assert blk["sources"] == {"garmin": 5}
    assert blk["mixed"] is False

    sec = _rhr_section(_render({"resting_hr": blk, "wearable_sources": ov}))
    assert sec, "sekce Klidový tep se musí vykreslit"
    assert "zdroj: <b>Garmin</b>" in sec          # ⭐ v kartě, ne jen v patičce
    assert ">53<" in sec
    assert "Oura" not in sec.split("Způsob:")[0]  # hlavní část nemluví o Ouře
    assert "Zdroj: Garmin (5 dní)" in sec
    assert "SEDMIDENN" in sec                     # způsob výpočtu je vidět


# ═══════════════════════════════════════════════════════════════════════════
#  2. Oura i Garmin ⇒ vyhraje prioritnější (registr), a řekne se který
# ═══════════════════════════════════════════════════════════════════════════
def test_oura_i_garmin_vyhraje_prioritnejsi_dle_registru():
    assert wsp.default_priority("resting_hr")[0] == "oura", "registr: Oura je první"
    ov = _overview(oura=True, garmin=True, hc=None, days={"oura": 5, "garmin": 5})
    blk = _rhr_block(oura=_days(D_FROM, [48, 49, 47, 48, 50]),
                     garmin=_days(D_FROM, [55, 56, 54, 55, 57]), overview=ov)
    assert blk["source"] == "oura"
    assert blk["avg"] == 48.4                     # ⛔ ne průměr přes oba zdroje
    assert blk["sources"] == {"oura": 5}          # Garmin nedodal ani den → nemíchá se
    assert blk["mixed"] is False
    sec = _rhr_section(_render({"resting_hr": blk, "wearable_sources": ov}))
    assert "zdroj: <b>Oura Ring</b>" in sec
    assert "se v obdob&#237; m&#283;nil" not in sec


def test_volba_uzivatele_posune_garmin_dopredu_a_rekne_to():
    """Volba „hr = garmin_ciq" (existující mechanismus registru) ⇒ Garmin vyhraje."""
    prefs = {"hr": "garmin_ciq"}
    assert wsp.priority_for("resting_hr", user_prefs=prefs)[0] == "garmin"
    ov = _overview(oura=True, garmin=True, hc=None, days={"oura": 5, "garmin": 5})
    blk = _rhr_block(oura=_days(D_FROM, [48, 49, 47]),
                     garmin=_days(D_FROM, [55, 56, 54]), overview=ov, prefs=prefs)
    assert blk["source"] == "garmin"
    assert blk["priority"][0] == "garmin"
    sec = _rhr_section(_render({"resting_hr": blk, "wearable_sources": ov}))
    assert "zdroj: <b>Garmin</b>" in sec


# ═══════════════════════════════════════════════════════════════════════════
#  3. Bez obojího ⇒ ❔ nevíme / zdroj není — ⛔ ne prázdno, ⛔ ne nula
# ═══════════════════════════════════════════════════════════════════════════
def test_bez_oboji_rekne_zdroj_neni_ne_prazdno_ne_nula():
    ov = _overview(oura=False, garmin=False, hc=None)
    blk = _rhr_block(overview=ov)
    assert blk["state"] == "not_collected"
    assert blk["avg"] is None and blk["source"] is None
    assert blk["days"] == 0
    sec = _rhr_section(_render({"resting_hr": blk, "wearable_sources": ov}))
    assert sec, "❔ sekce musí existovat i bez dat — prázdno není odpověď"
    assert "Tato data pacient nesbírá" in sec
    assert "tep&#367;/min" not in sec            # žádné číslo
    assert 'class="mv"' not in sec               # žádná karta s hodnotou (ani 0)


def test_bez_prehledu_zdroju_rekne_nevime():
    """Přehled zdrojů chybí (starší JSON / selhání detekce) ⇒ ❔ nevíme, ⛔ netvrdíme."""
    blk = _rhr_block(overview=None)
    assert blk["state"] == "unknown"
    sec = _rhr_section(_render({"resting_hr": blk}))
    assert "zdroj nelze určit" in sec
    assert "Nevíme, zda pacient zařízení má" in sec
    assert "nesbira" not in sec                  # ⛔ „nesbírá" je tvrzení, na které nemáme data


def test_zdroj_ma_ale_mlci_je_treti_stav():
    """🔴 Garmin připojený, 0 dnů klidového tepu ⇒ „data chybí", ne „nesbírá"."""
    ov = _overview(oura=False, garmin=True, hc=None, days={"garmin": 0})
    blk = _rhr_block(overview=ov)
    assert blk["state"] == "expected_no_data"
    assert blk["expected_sources"] == ["Garmin"]
    sec = _rhr_section(_render({"resting_hr": blk, "wearable_sources": ov}))
    assert "Data za toto období chybí" in sec
    assert "(Garmin)" in sec
    assert "nesbira" not in sec


# ═══════════════════════════════════════════════════════════════════════════
#  4. Přepnutí zdroje uprostřed období ⇒ PŘIZNANÉ
# ═══════════════════════════════════════════════════════════════════════════
def test_prepnuti_zdroje_uprostred_obdobi_je_priznane():
    ov = _overview(oura=True, garmin=True, hc=None, days={"oura": 6, "garmin": 4})
    oura = _days(D_FROM, [48, 49, 47, 48, 50, 49])            # 1.–6. 9.
    garmin = _days(date(2026, 9, 7), [56, 55, 57, 56])         # 7.–10. 9.
    blk = _rhr_block(oura=oura, garmin=garmin, overview=ov)
    assert blk["mixed"] is True
    assert blk["switches"] == 1
    assert [s["source"] for s in blk["segments"]] == ["oura", "garmin"]
    assert blk["segments"][0]["from"] == "2026-09-01" and blk["segments"][0]["to"] == "2026-09-06"
    assert blk["segments"][1]["from"] == "2026-09-07" and blk["segments"][1]["to"] == "2026-09-10"
    # ⭐ hlavní číslo je JEN z primárního zdroje (Oura, 6 dní) — ⛔ ne z obou
    assert blk["source"] == "oura"
    assert blk["avg"] == 48.5
    assert blk["per_source"]["garmin"]["avg"] == 56.0
    assert blk["sources"] == {"oura": 6, "garmin": 4}

    sec = _rhr_section(_render({"resting_hr": blk, "wearable_sources": ov}))
    assert "Zdroj klidov&#233;ho tepu se v obdob&#237; m&#283;nil" in sec
    assert "1&times; p&#345;epnut&#237;" in sec
    assert "Oura Ring 1.9.&#8211;6.9. (6 dní)" in sec
    assert "Garmin 7.9.&#8211;10.9. (4 dní)" in sec
    assert "Hlavn&#237; &#269;&#237;slo v&#253;&#353;e je JEN z: Oura Ring" in sec
    assert "Garmin 56/min (4 dní)" in sec
    assert "hodnoty nelze srovn&#225;vat mezi sebou" in sec
    assert "Zdroj: Garmin (4 dní) + Oura Ring (6 dní)" in sec


def test_source_segments_je_ve_sluzbe_priorit_ne_kopie_v_reportu():
    """⛔ Pravidlo „kdo měřil kdy" bydlí v ``wearable_source_priority`` — jedno místo."""
    resolved = {
        date(2026, 9, 1): wsp.ResolvedPoint(50, "oura"),
        date(2026, 9, 2): wsp.ResolvedPoint(51, "oura"),
        date(2026, 9, 4): wsp.ResolvedPoint(58, "garmin"),   # 3. 9. díra
        date(2026, 9, 5): wsp.ResolvedPoint(49, "oura"),
    }
    segs = wsp.source_segments(resolved)
    assert [(s["source"], s["days"]) for s in segs] == [("oura", 2), ("garmin", 1), ("oura", 1)]
    assert segs[0]["to"] == date(2026, 9, 2)
    src = Path(er.__file__).read_text(encoding="utf-8")
    assert "_wear_prio.source_segments(" in src
    assert "_wear_prio.priority_for(" in src and "_wear_prio.resolve_daily(" in src


# ═══════════════════════════════════════════════════════════════════════════
#  5. Jen Oura ⇒ byte-identické chování dnešního bloku, žádná tichá změna
# ═══════════════════════════════════════════════════════════════════════════
def _adv_oura_only() -> dict:
    daily = [{"date": f"2026-09-{d:02d}", "sleep_score": 80, "hrv": 40.0, "rhr": 50.0,
              "temp_dev": 0.1, "spo2": 96.0, "deep_pct": 20.0} for d in range(1, 8)]
    return {
        "oura": {"available": True, "days": 7, "avg_sleep_score": 80, "avg_hrv": 40.0,
                 "avg_rhr": 50.0, "avg_temperature_deviation": 0.1, "avg_spo2": 96.0,
                 "avg_readiness": 75, "temperature_alerts": [], "daily": daily,
                 "hrv_trend": None, "spo2_screening": None, "correlations": []},
        "wearable_sources": _overview(oura=True, garmin=False, hc=None, days={"oura": 7}),
    }


def _oura_section(markup: str) -> str:
    m = re.search(r'<div class="sec"><div class="st">&#128995; Oura Ring &#8212; noční recovery.*?(?=<div class="sec">)',
                  markup, re.S)
    assert m, "sekce Oura musí být v reportu"
    # ``rstrip``: mezi sekcemi jsou v layoutu prázdné řádky za vynechanými
    # sekcemi — to není obsah sekce Oura, ale mezera před tou další.
    return m.group(0).rstrip()


def test_jen_oura_sekce_oura_je_byte_identicka_a_novy_blok_rika_oura():
    adv_old = _adv_oura_only()                      # dnešní JSON (bez bloku resting_hr)
    markup_old = _render(copy.deepcopy(adv_old))
    assert _rhr_section(markup_old) == ""           # ⭐ starý JSON ⇒ nic navíc (jako dřív)

    ov = adv_old["wearable_sources"]
    blk = _rhr_block(oura=_days(D_FROM, [48, 49, 47, 48, 50, 49, 48]), overview=ov)
    assert blk["source"] == "oura" and blk["state"] == "data" and blk["mixed"] is False
    adv_new = copy.deepcopy(adv_old)
    adv_new["resting_hr"] = blk
    markup_new = _render(adv_new)

    # ⭐ sekce Oura v HTML je BYTE-IDENTICKÁ; blok ``oura`` v JSONu netknutý
    assert _oura_section(markup_new) == _oura_section(markup_old)
    assert adv_new["oura"] == adv_old["oura"]
    # a nový blok říká, že číslo je z Oury (a čím Oura měří)
    sec = _rhr_section(markup_new)
    assert "zdroj: <b>Oura Ring</b>" in sec
    assert "Oura = nejni" in sec                      # „Oura = nejnižší tep v noci" (agregace z registru)
    assert "se v obdob&#237; m&#283;nil" not in sec


def test_dnesni_cesta_avg_rhr_z_oury_zustava_netknuta():
    """⛔ Žádná tichá změna: ``advanced["oura"]["avg_rhr"]`` se dál počítá z
    ``average_heart_rate`` Oury přesně jako dřív (blok je aditivní)."""
    src = Path(er.__file__).read_text(encoding="utf-8")
    assert '"avg_rhr": round(pystats.mean(_os_rhrs), 1) if _os_rhrs else None,' in src
    assert "_os_rhrs = [s.average_heart_rate for s in _oura_sleep if s.average_heart_rate]" in src


# ═══════════════════════════════════════════════════════════════════════════
#  6. Zlom Garminovy metody 27. 8. 2026 — jedna konstanta, přiznaný v reportu
# ═══════════════════════════════════════════════════════════════════════════
def test_zlom_garmin_27_8_2026_je_jedna_konstanta_a_report_ho_priznava():
    assert wsp.RESTING_HR_GARMIN_METHOD_CHANGE == date(2026, 8, 27)
    ov = _overview(oura=False, garmin=True, hc=None, days={"garmin": 6})
    garmin = _days(date(2026, 8, 25), [40, 39, 41, 55, 56, 55])   # 25.–30. 8.
    by = {"oura": [], "garmin": garmin, "health_connect": []}
    db = _FakeDB(*(by[k] for k in wsp.priority_for("resting_hr")))
    blk = _run(er._calc_resting_hr_block(7, db, date(2026, 8, 25), date(2026, 8, 30), None, ov))
    assert blk["garmin_method_change"] == {"date": "2026-08-27", "days_before": 3, "days_after": 3}
    sec = _rhr_section(_render({"resting_hr": blk, "wearable_sources": ov}))
    assert "27. 8. 2026" in sec
    assert "denn&#237; minimum tepu" in sec and "sedmidenn&#237; klouzav&#253; pr&#367;m&#283;r" in sec
    # ⛔ datum není opsané v reportu natvrdo — bere se z bloku/konstanty
    assert "2026, 8, 27" not in Path(er.__file__).read_text(encoding="utf-8")


def test_bez_garminovych_dnu_pred_zlomem_se_zlom_nezminuje():
    ov = _overview(oura=False, garmin=True, hc=None, days={"garmin": 3})
    blk = _rhr_block(garmin=_days(D_FROM, [55, 56, 55]), overview=ov)
    assert blk["garmin_method_change"] is None
    sec = _rhr_section(_render({"resting_hr": blk, "wearable_sources": ov}))
    assert "27. 8. 2026" not in sec


# ═══════════════════════════════════════════════════════════════════════════
#  7. Fail-safe: priorita nejde určit ⇒ jako dřív (Oura) a ŘEKNE SE TO
# ═══════════════════════════════════════════════════════════════════════════
def test_fallback_se_prizna_a_ukaze_ourin_udaj_jako_drive():
    blk = {"metric": "resting_hr", "state": "fallback", "reason": "RuntimeError",
           "source": "oura", "source_label": "Oura Ring", "avg": 50.0, "days": 7,
           "sources": {}, "aggregation": "…"}
    sec = _rhr_section(_render({"resting_hr": blk}))
    assert "nepodařilo určit" in sec
    assert "<b>50 tepu/min</b>" in sec and "zdroj: Oura Ring" in sec
    # bez Oury: řekne, že není nic — ⛔ ne nula
    blk_none = dict(blk, source=None, source_label=None, avg=None, days=0)
    sec2 = _rhr_section(_render({"resting_hr": blk_none}))
    assert "nepodařilo určit" in sec2 and "Žádný údaj z prstenu Oura" in sec2
    assert "tepu/min" not in sec2


def test_volajici_ma_fail_safe_a_nesaha_na_alarmy_ani_davku():
    """Statická pojistka: výjimka resolveru ⇒ ``fallback`` + ``degraded``;
    blok nic nevolá z alarmů ani z bolusové matematiky."""
    src = Path(er.__file__).read_text(encoding="utf-8")
    i = src.index("advanced[\"resting_hr\"] = await _calc_resting_hr_block(")
    tail = src[i:i + 2500]
    assert '"state": "fallback"' in tail
    assert '_record_degraded(_degraded_sections, "resting_hr"' in tail
    j = src.index("async def _calc_resting_hr_block(")
    body = src[j:src.index("def _record_degraded(")]
    for forbidden in ("bolus", "alarm", "alert", "iob", "worst_case_per_source", "cgm_source_priority"):
        assert forbidden not in body.lower(), forbidden


def test_sablona_nema_vlastni_seznam_zdroju():
    """🪤 Šablona nesmí znovu dostat vlastní pořadí/seznam zdrojů — bere klíče z bloku."""
    src = Path(rh.__file__).read_text(encoding="utf-8")
    i = src.index("_rhr = adv.get(\"resting_hr\")")
    body = src[i:src.index("# ── M297 helpers")]
    assert '["oura", "garmin", "health_connect"]' not in body
    assert '("oura", "garmin", "health_connect")' not in body
    assert "primary_source(" not in body and "resolve_daily(" not in body

"""⭐ B20.5 + B31.2 (3. 10. 2026, M-123 / M-153) — epizody vysoké glykémie
dvěma měřítky a souvislosti jako popis dat (ne příčina).

Runbook ``docs/audit-medicinsky-2026-10/RUNBOOK-PRO-AGENTA-2026-09-29.md``
oddíly „### B20.5" a „### B31.2". Každý test „dnes spadne → po opravě projde"
(proti kódu před B20.5: vlastní definice „nad horní mezí pacienta ≥ 30 min",
jídlo jen ±60 min, „Nedostatecna davka (podprumer)" bez ohledu na porci).

Bez DB:
    python -m pytest tests/test_b20_5_hyper_epizody_2026_10_03.py -q --noconftest
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc
BASE = datetime(2026, 9, 15, 0, 0, tzinfo=UTC)


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


def _ts(minutes):
    return BASE + timedelta(minutes=minutes)


def _rada(start_min: int, hodnoty: list[float], krok: int = 5) -> list:
    return [SimpleNamespace(timestamp=_ts(start_min + i * krok), value=v)
            for i, v in enumerate(hodnoty)]


class _Res:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)


class _Db:
    """Vrací připravené výsledky v pořadí volání ``db.execute()``."""

    def __init__(self, results):
        self._results = list(results)
        self.calls = 0

    async def execute(self, *args, **kwargs):
        assert self._results, "Test nepripravil dost výsledku"
        self.calls += 1
        return _Res(self._results.pop(0))


def _db(meals=(), doses=(), stress=(), iob=(), extra=()):
    # pořadí prefetch: jídla, dávky, stres, IOB; pak pizza / historie
    return _Db([list(meals), list(doses), list(stress), list(iob),
                *[list(e) for e in extra]])


def _ev(start_min: int, hour: int = 12) -> dict:
    return {"start": _ts(start_min).isoformat(), "hour": hour}


def _render(advanced: dict, *, target_high: float = 10.0, locale: str = "cs") -> str:
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": target_high},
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


# ═════════════════════════════════════════════════════════════════════════════
# B20.5 — dvě měřítka
# ═════════════════════════════════════════════════════════════════════════════

def test_model_8_5_po_polovicni_porci_mezinarodne_zadna_epizoda_2026_10_03():
    """Model runbooku: 8,5 mmol/l 40 min, cíl pacienta 3,9–7,8.
    Dnes: „vysoká epizoda" (nad horní mezí pacienta ≥ 30 min).
    Nově: mezinárodně žádná epizoda; „nad cílem pacienta" 1 epizoda 40 min."""
    rows = _rada(10 * 60, [7.0] * 4 + [8.5] * 8 + [7.0] * 6)
    intl, cil = er.hyper_epizody_dve_meritka(rows, 7.8)
    assert intl == []
    assert cil is not None and len(cil) == 1
    assert cil[0]["duration_min"] == 40
    assert cil[0]["meritko"] == "cil"
    assert cil[0]["tir_high"] == 7.8


def test_standardni_pasmo_jen_jedna_sada_2026_10_03():
    """Horní mez 10,0 (nebo chybí) ⇒ jen mezinárodní sada (jako B18)."""
    rows = _rada(10 * 60, [7.0] * 4 + [12.0] * 8 + [7.0] * 6)
    intl, cil = er.hyper_epizody_dve_meritka(rows, 10.0)
    assert len(intl) == 1 and cil is None
    intl2, cil2 = er.hyper_epizody_dve_meritka(rows, None)
    assert len(intl2) == 1 and cil2 is None


def test_mezinarodni_epizoda_15_min_a_uroven_2_casem_2026_10_03():
    """Dnes: 3 čtení Dexcomu nad 10,0 (= 15 min) epizodu nedají (≥ 30 min,
    první → poslední = 10 min) a TAR2 stačilo jedno čtení nad 13,9.
    Nově: epizoda ≥ 15 min z ČASU; úroveň 2 jen ≥ 15 min nad 13,9."""
    rows = _rada(10 * 60, [7.0] * 4 + [12.0, 14.5, 12.0] + [7.0] * 6)
    ep = er._detect_tar_episodes(rows)
    assert len(ep) == 1
    assert ep[0]["duration_min"] == 15
    assert ep[0]["level"] == "TAR1"  # jedno čtení nad 13,9 úroveň nemění
    assert ep[0]["meritko"] == "mezinarodni"


def test_tar_bloky_stejny_pocet_jako_tabulka_2026_10_03():
    """Akceptace B20: počet epizod v TAR blocích = mezinárodní epizody tabulky
    (dřív vlastní úsek > horní mez pacienta ≥ 25 min)."""
    rows = _rada(10 * 60, [7.0] * 4 + [12.0] * 3 + [7.0] * 6)
    bloky = er._calc_tar_risk_blocks(rows, tir_high=7.8)
    assert sum(b["tar_episode_count"] for b in bloky) == len(er._detect_tar_episodes(rows)) == 1


# ═════════════════════════════════════════════════════════════════════════════
# B20.5 — souvislosti místo verdiktu
# ═════════════════════════════════════════════════════════════════════════════

def test_model_2h_po_jidle_30g_2U_bez_poznamky_o_davce_2026_10_03():
    """Model runbooku: poloviční porce oběda (30 g) s poloviční dávkou (2 U),
    obvykle 60 g / 4 U ⇒ U na 10 g stejné ⇒ žádná poznámka o dávce.
    Dnes: jídlo 2 h před se nenajde (±60 min) a dávka 2 U < 0,8 × medián 4 U
    by byla „Nedostatecna davka (podprumer)"."""
    ev = _ev(12 * 60)
    meal_t = _ts(10 * 60)
    db = _db(meals=[(meal_t, "Obed", 30.0, None)],
             doses=[(meal_t, 2.0)],
             extra=[[(1, 60.0, 4.0), (2, 60.0, 4.0), (3, 60.0, 4.0)]])
    asyncio.run(er._add_tar_root_cause([ev], db, 1, [], {"detected": False}))
    assert ev["root_cause"] == "Po jidle"
    sv = ev["souvislost"]
    assert sv["jidlo_h_pred"] == 2.0 and sv["sacharidy_g"] == 30.0 and sv["davka_u"] == 2.0
    assert "u_na_10g" not in sv
    html = _render({"tar_episodes_cil": [dict(_tar_radek(), **ev)],
                    "tar_episodes_cil_hranice": 7.8, "tar_episodes": []},
                   target_high=7.8)
    assert "2 h po jídle Obed &#8212; 30 g sacharidů, dávka 2 U" in html
    assert "Doplněk: nad cílem pacienta" in html
    assert "Mezinárodně: žádná epizoda" in html
    assert "Malá dávka" not in html and "Nedostatečná dávka" not in html


def test_mensi_davka_jen_po_prepoctu_na_sacharidy_2026_10_03():
    """Bez sacharidů se o dávce neříká nic (a historie se ani nečte)."""
    ev = _ev(12 * 60)
    meal_t = _ts(11 * 60)
    db = _db(meals=[(meal_t, "Obed", None, None)], doses=[(meal_t, 1.0)])
    asyncio.run(er._add_tar_root_cause([ev], db, 1, [], {"detected": False}))
    assert ev["root_cause"] == "Po jidle"
    assert "u_na_10g" not in ev["souvislost"]
    assert db.calls == 4  # žádný dotaz na historii


def test_po_hypu_v_case_jen_do_3h_2026_10_03():
    """„po hypu v {čas}" jen když hypo (B20.1) skončilo do 3 h před epizodou.
    Dnes: „Rebound" ze 3 čtení < 3,9 v DB (bez definice epizody)."""
    cgm = (_rada(12 * 60 - 120, [3.4] * 5) + _rada(12 * 60 - 95, [6.0] * 19))
    ev = _ev(12 * 60)
    asyncio.run(er._add_tar_root_cause([ev], _db(), 1, cgm, {"detected": False}))
    assert ev["root_cause"] == "Po hypu"
    assert ev["souvislost"]["po_hypu_cas"] == er.fmt_time(_ts(12 * 60 - 120))
    # hypo 4 h před ⇒ žádné „po hypu"
    cgm2 = (_rada(12 * 60 - 240, [3.4] * 5) + _rada(12 * 60 - 215, [6.0] * 40))
    ev2 = _ev(12 * 60)
    asyncio.run(er._add_tar_root_cause([ev2], _db(), 1, cgm2, {"detected": False}))
    assert ev2["root_cause"] == "Nezjistena"
    assert "po_hypu_cas" not in ev2["souvislost"]


def test_bez_vysokeho_gi_jen_vzestup_2026_10_03():
    """⛔ „vysoký GI" — jídlo GI údaj nemá; zůstává jen naměřený vzestup."""
    ev = _ev(12 * 60)
    meal_t = _ts(11 * 60)
    cgm = _rada(11 * 60, [6.0] * 6 + [9.5] * 6)  # +3,5 za 30 min
    db = _db(meals=[(meal_t, "Rohlik", None, None)], doses=[(meal_t, 2.0)])
    asyncio.run(er._add_tar_root_cause([ev], db, 1, cgm, {"detected": False}))
    assert ev["root_cause"] == "Rychly vzestup po jidle"
    assert ev["souvislost"]["vzestup_30min"] == 3.5
    html = _render({"tar_episodes": [dict(_tar_radek(), **ev)] * 4})
    assert "vysoký GI" not in html
    assert "vzestup o 3,5 mmol/l za 30 min po jídle" in html


# ═════════════════════════════════════════════════════════════════════════════
# B31.2 — okno jídla 0–4 h, pravidla 8 a 9
# ═════════════════════════════════════════════════════════════════════════════

def test_tar_souvislost_jidlo_do_4h_2026_10_03():
    """Model runbooku: pizza v 19:00 (pizza příznak), epizoda nad 10,0 od 21:30.
    Dnes: „Nezjistena" (jídlo jen ±60 min). Nově: „2,5 h po jídle Pizza
    (pizza příznak)"."""
    meal_t = _ts(19 * 60)
    ev = _ev(21 * 60 + 30, hour=23)
    db = _db(meals=[(meal_t, "Pizza", None, 7)], doses=[(meal_t, 6.0)],
             extra=[[(7,)]])  # pizza příznak u meal_id 7
    asyncio.run(er._add_tar_root_cause([ev], db, 1, [], {"detected": False}))
    assert ev["souvislost"]["jidlo_h_pred"] == 2.5
    assert ev["souvislost"]["pizza"] is True
    html = _render({"tar_episodes": [dict(_tar_radek(), **ev)]})
    assert "2,5 h po jídle Pizza (pizza příznak)" in html


def test_tar_pravidlo9_muze_nastat_2026_10_03():
    """Pravidlo 9 (> 120 min po jídle) dnes nemůže nastat (jídlo ±60 min).
    Nově nastane — ⛔ ale jen s pizza příznakem; bez něj jen čas, bez
    „tučné jídlo"."""
    meal_t = _ts(19 * 60)
    ev = _ev(21 * 60 + 30, hour=23)
    db = _db(meals=[(meal_t, "Pizza", None, 7)], doses=[(meal_t, 6.0)],
             extra=[[(7,)]])
    asyncio.run(er._add_tar_root_cause([ev], db, 1, [], {"detected": False}))
    assert ev["root_cause"] == "Pozdni vzestup (pizza priznak)"
    # stejné jídlo bez příznaku
    ev2 = _ev(21 * 60 + 30, hour=23)
    db2 = _db(meals=[(meal_t, "Testoviny", None, 8)], doses=[(meal_t, 6.0)],
              extra=[[]])
    asyncio.run(er._add_tar_root_cause([ev2], db2, 1, [], {"detected": False}))
    assert ev2["root_cause"] == "Po jidle"
    html = _render({"tar_episodes": [dict(_tar_radek(), **ev2)] * 4})
    assert "tučné jídlo" not in html and "Opožděný peak" not in html


def test_tar_pravidlo8_cele_okno_30_az_120_min_2026_10_03():
    """Pravidlo 8 (IOB < 0,5 U při jídle) dnes jen 30–60 min (jídlo ±60 min);
    nově celé okno 30–120 min."""
    meal_t = _ts(10 * 60 + 30)
    ev = _ev(12 * 60)  # 90 min po jídle
    db = _db(meals=[(meal_t, "Obed", None, None)], doses=[(meal_t, 4.0)],
             iob=[(meal_t, 0.2)])
    asyncio.run(er._add_tar_root_cause([ev], db, 1, [], {"detected": False}))
    assert ev["root_cause"] == "Nizky IOB pri jidle"
    assert ev["souvislost"]["iob_pri_jidle"] == 0.2


def test_jidlo_po_zacatku_epizody_se_nepocita_2026_10_03():
    """Jídlo se hledá jen PŘED začátkem (0–4 h); nejbližší má přednost."""
    ev = _ev(12 * 60)
    db = _db(meals=[(_ts(8 * 60 + 30), "Snídaně", None, None),
                    (_ts(11 * 60), "Svačina", None, None),
                    (_ts(12 * 60 + 10), "Obed", None, None)],
             doses=[(_ts(11 * 60), 1.0)])
    asyncio.run(er._add_tar_root_cause([ev], db, 1, [], {"detected": False}))
    assert ev["souvislost"]["jidlo_nazev"] == "Svačina"
    assert ev["souvislost"]["jidlo_h_pred"] == 1.0


# ═════════════════════════════════════════════════════════════════════════════
# Report — texty bez verdiktu, anglicky
# ═════════════════════════════════════════════════════════════════════════════

def _tar_radek() -> dict:
    return {"start_local": "14:00", "start_date_local": "15.09.", "duration_min": 40,
            "peak": 11.0, "level": "TAR1", "nocturnal": False}


def test_report_bez_verdiktu_a_anglicky_2026_10_03():
    ev = dict(_tar_radek(), start=_ts(12 * 60).isoformat(), root_cause="Po jidle",
              souvislost={"jidlo_nazev": "Obed <b>", "jidlo_h_pred": 2.0,
                          "sacharidy_g": 30.0, "davka_u": 2.0, "pizza": False})
    html = _render({"tar_episodes": [ev] * 4})
    for zakazane in ("Nedostatečná dávka", "Rebound", "rule-based", "Gastropareza",
                     "nejčastější příčina"):
        assert zakazane not in html, zakazane
    assert "Souvislost (popis dat, ne příčina)" in html
    assert "Obed &lt;b&gt;" in html  # název jídla escapován
    en = _render({"tar_episodes": [ev] * 4}, locale="en")
    assert "2 h after meal" in en and "g carbs, dose 2 U" in en
    assert "h po jídle" not in en and "Souvislost" not in en

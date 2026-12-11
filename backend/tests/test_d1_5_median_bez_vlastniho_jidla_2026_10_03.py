"""⭐ D1-5 (3. 10. 2026, K-N3) — medián „obvyklé dávky na 10 g" bez vlastního jídla.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-D1-DENNI-BALIK.md`` oddíl
„### D1-5", ``KONTROLA-NOC-2026-10-03.md`` K-N3:

``export_report._add_tar_root_cause`` (souvislosti vysoké glykémie, B20.5)
porovnává dávku na 10 g s mediánem historie téhož jídla. Dřív medián
zahrnoval i POSUZOVANÉ jídlo (srovnání se sebou samým) a jídla zapsaná PO
konci období reportu. Nově se vylučuje jeho ``MealEvent.id`` a jídla
``>= period_to`` (období [od, do)); cache podle názvu zůstává (drží řádky,
vyloučení až při použití).

Model: jídlo se 4 záznamy — posuzované 1,0 U / 10 g, ostatní 2,0 / 2,0 / 2,0
— a jedno pozdější po období 0,5 ⇒ nově medián z 2,0 / 2,0 / 2,0 ⇒ „menší
dávka než obvykle" (1,0 < 0,8 × 2,0).

⛔ ``meal_protocol_service`` ani zmrazené měření se netýká (jen report).
Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from routers import export_report as er

UTC = timezone.utc
BASE = datetime(2026, 9, 15, 0, 0, tzinfo=UTC)
KONEC = BASE + timedelta(days=1)            # konec období reportu (exkluzivně)
JIDLO_T = BASE + timedelta(hours=11)        # posuzované jídlo
VLASTNI_ID = 100


def _ts(minutes):
    return BASE + timedelta(minutes=minutes)


class _Res:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)


class _Db:
    """Výsledky v pořadí volání: jídla, dávky, stres, IOB, historie."""

    def __init__(self, results):
        self._results = list(results)
        self.calls = 0

    async def execute(self, *args, **kwargs):
        assert self._results, "Test nepripravil dost vysledku"
        self.calls += 1
        return _Res(self._results.pop(0))


def _hist(u_na_10g_ostatni: list, u_na_10g_pozdejsi: list) -> list:
    """Řádky historie ``(id, g, U, čas)``; 50 g na jídlo."""
    rows = [(VLASTNI_ID, 50.0, 5.0, JIDLO_T)]                      # 1,0 U/10 g
    for i, u in enumerate(u_na_10g_ostatni):
        rows.append((200 + i, 50.0, u * 5.0, BASE - timedelta(days=i + 1)))
    for i, u in enumerate(u_na_10g_pozdejsi):
        rows.append((300 + i, 50.0, u * 5.0, KONEC + timedelta(days=i + 1)))
    return rows


def _spust(hist: list, **kw) -> dict:
    ev = {"start": (JIDLO_T + timedelta(minutes=60)).isoformat(), "hour": 12}
    db = _Db([[(JIDLO_T, "Obed", 50.0, None, VLASTNI_ID)],   # jídla (+ MealEvent.id)
              [(JIDLO_T, 5.0)],                              # dávky ⇒ 1,0 U/10 g
              [], [], hist])
    asyncio.run(er._add_tar_root_cause([ev], db, 1, [], {"detected": False}, **kw))
    return ev


# ─── čistá funkce ────────────────────────────────────────────────────────────

def test_model_median_bez_vlastniho_a_pozdejsiho_2026_10_03():
    rows = _hist([2.0, 2.0, 2.0], [0.5])
    # dřív: medián ze všech 5 (1,0 / 2,0 / 2,0 / 2,0 / 0,5)
    assert er._tar_median_u_na_10g([r[:3] for r in rows]) == 2.0
    assert er._tar_median_bez_vlastniho_d15(rows, VLASTNI_ID, KONEC) == 2.0


def test_median_se_zmeni_kdyz_pozdejsi_prevazi_2026_10_03():
    """Vlastní 1,0 + tři 2,0 + tři pozdější 0,5 ⇒ dřív medián 1,0 (posuzované
    jídlo „obvyklé"), nově 2,0."""
    rows = _hist([2.0, 2.0, 2.0], [0.5, 0.5, 0.5])
    assert er._tar_median_u_na_10g([r[:3] for r in rows]) == 1.0
    assert er._tar_median_bez_vlastniho_d15(rows, VLASTNI_ID, KONEC) == 2.0


def test_po_vylouceni_malo_jidel_nevime_2026_10_03():
    """Bez vlastního zbudou 2 jídla < minimum 3 ⇒ None (DK11: nevíme)."""
    rows = _hist([2.0, 2.0], [])
    assert er._tar_median_u_na_10g([r[:3] for r in rows]) == 2.0
    assert er._tar_median_bez_vlastniho_d15(rows, VLASTNI_ID, KONEC) is None


def test_starsi_tvar_radku_bez_casu_2026_10_03():
    """Řádek bez času (3 sloupce) zůstává; vlastní id se vyloučí i tak."""
    rows = [(VLASTNI_ID, 50.0, 5.0), (1, 50.0, 10.0), (2, 50.0, 10.0), (3, 50.0, 10.0)]
    assert er._tar_median_bez_vlastniho_d15(rows, VLASTNI_ID, KONEC) == 2.0


# ─── souvislost v _add_tar_root_cause ────────────────────────────────────────

def test_model_mensi_davka_nez_obvykle_2026_10_03():
    ev = _spust(_hist([2.0, 2.0, 2.0], [0.5]), period_to=KONEC)
    assert ev["root_cause"] == "Mensi davka nez obvykle"
    assert ev["souvislost"]["u_na_10g"] == 1.0
    assert ev["souvislost"]["obvykle_u_na_10g"] == 2.0


def test_pozdejsi_jidla_by_zmenila_verdikt_2026_10_03():
    """Dřív medián 1,0 (vlastní + pozdější) ⇒ „Po jidle"; nově „menší dávka"."""
    ev = _spust(_hist([2.0, 2.0, 2.0], [0.5, 0.5, 0.5]), period_to=KONEC)
    assert ev["root_cause"] == "Mensi davka nez obvykle"
    assert ev["souvislost"]["obvykle_u_na_10g"] == 2.0


def test_cache_podle_nazvu_vylucuje_kazde_jidlo_zvlast_2026_10_03():
    """Dvě epizody po dvou různých záznamech téhož jídla: historie se čte
    jednou (cache), ale každé jídlo se vyloučí samo za sebe."""
    t1, t2 = JIDLO_T, JIDLO_T - timedelta(days=2)
    hist = [(100, 50.0, 5.0, t1), (101, 50.0, 10.0, t2),
            (102, 50.0, 10.0, t1 - timedelta(days=3)),
            (103, 50.0, 10.0, t1 - timedelta(days=4)),
            (104, 50.0, 10.0, t1 - timedelta(days=5))]
    ev1 = {"start": (t1 + timedelta(minutes=60)).isoformat(), "hour": 12}
    ev2 = {"start": (t2 + timedelta(minutes=60)).isoformat(), "hour": 12}
    db = _Db([[(t2, "Obed", 50.0, None, 101), (t1, "Obed", 50.0, None, 100)],
              [(t2, 10.0), (t1, 5.0)], [], [], hist])
    asyncio.run(er._add_tar_root_cause([ev2, ev1], db, 1, [], {"detected": False},
                                       period_to=KONEC))
    assert db.calls == 5  # historie jen jednou
    assert ev1["root_cause"] == "Mensi davka nez obvykle"
    assert ev1["souvislost"]["obvykle_u_na_10g"] == 2.0
    # jídlo 101 (2,0 U/10 g) proti 1,0 / 2,0 / 2,0 / 2,0 bez sebe ⇒ ne menší
    assert ev2["root_cause"] == "Po jidle"

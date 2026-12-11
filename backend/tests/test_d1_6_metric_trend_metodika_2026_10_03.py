"""⭐ D1-6 (3. 10. 2026; ⏭️ z OPRAVY-OPR-3): `GET /statistics/metric-trend`
— každý bod nese `metodika` (tatáž funkce jako tabulka „Trend metrik mezi
reporty", `report_html._metodika_snimku`), odpověď `zlom_metodiky`.

Dnes spadne: body ani odpověď metodiku nenesou.
  * snímky 1. 10. a 4. 10. ⇒ body s metodikou 1 a 2;
  * snímek 2. 10. bez klíče `metodika` ⇒ `None`;
  * klíč `metodika` ve snímku přebije datum;
  * stará pole (`date`, `value`, `metric`, `period_days`, `months`) beze změny.
Aditivní — mobil endpoint dnes nevolá. Bez DB (falešná session).
"""
from __future__ import annotations

import asyncio
from datetime import date
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from routers import statistics as st


class _Vysledek:
    def __init__(self, radky):
        self._radky = radky

    def fetchall(self):
        return self._radky


class _Db:
    def __init__(self, radky):
        self._radky = radky

    async def execute(self, *_a, **_k):
        return _Vysledek(self._radky)


def _trend(monkeypatch, radky):
    async def _tz(db, uid):
        return ZoneInfo("Europe/Prague")

    monkeypatch.setattr(st, "resolve_user_timezone", _tz)
    return asyncio.run(st.get_metric_trend(
        metric="tir", months=36, period_days=14,
        current_user=SimpleNamespace(id=1), db=_Db(radky)))


def _r(d: date, metrics: dict):
    return SimpleNamespace(generated_at=d, metrics=metrics)


def test_body_nesou_metodiku_podle_data_2026_10_03(monkeypatch):
    out = _trend(monkeypatch, [
        _r(date(2026, 10, 1), {"tir_pct": 70.0}),
        _r(date(2026, 10, 2), {"tir_pct": 72.0}),
        _r(date(2026, 10, 4), {"tir_pct": 75.0}),
    ])
    assert [p.metodika for p in out.points] == [1, None, 2]
    assert out.zlom_metodiky == "2026-10-02"


def test_klic_metodika_prebije_datum_2026_10_03(monkeypatch):
    out = _trend(monkeypatch, [_r(date(2026, 10, 2), {"tir_pct": 72.0, "metodika": 2})])
    assert out.points[0].metodika == 2


def test_stara_pole_beze_zmeny_2026_10_03(monkeypatch):
    out = _trend(monkeypatch, [_r(date(2026, 9, 20), {"tir_pct": 62.0})])
    assert out.metric == "tir_pct" and out.period_days == 14 and out.months == 36
    p = out.points[0]
    assert p.date == "2026-09-20" and p.value == 62.0
    assert set(p.model_dump()) == {"date", "value", "metodika"}

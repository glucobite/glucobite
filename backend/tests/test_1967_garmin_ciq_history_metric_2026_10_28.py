"""1967 (28. 10. 2026) — ``GET /garmin-ciq/history?metric=`` volitelný filtr.

⭐ Dnes spadne (parametr ``metric`` neexistuje) → po opravě projde.
⭐ Zpětná kompatibilita: bez ``metric`` PŘESNĚ dosavadní dotaz (bez filtru).
Bez DB: funkce endpointu se volá přímo s falešnou session, kontroluje se SQL.
"""
from __future__ import annotations

import inspect
import typing
from types import SimpleNamespace

import pytest

from routers import garmin_ciq as G


class _FalesnaDB:
    def __init__(self):
        self.dotazy = []

    async def execute(self, stmt):
        self.dotazy.append(stmt)
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: []))


def _sql(stmt) -> str:
    return str(stmt.compile(compile_kwargs={"literal_binds": False})).lower()


def test_parametr_metric_je_volitelny_2026_10_28():
    p = inspect.signature(G.get_garmin_ciq_history).parameters["metric"]
    assert p.default.default is None
    povolene = set()
    for a in typing.get_args(p.annotation):
        povolene |= set(typing.get_args(a))
    assert povolene == set(G.HISTORY_METRICS)
    assert set(G.HISTORY_METRICS) <= set(G.GarminCIQReadingResponse.model_fields)


@pytest.mark.asyncio
async def test_bez_metric_dotaz_beze_zmeny_2026_10_28():
    db = _FalesnaDB()
    out = await G.get_garmin_ciq_history(hours=24, metric=None,
                                         current_user=SimpleNamespace(id=7), db=db)
    assert out == []
    sql = _sql(db.dotazy[0])
    assert "is not null" not in sql
    assert "order by" in sql


@pytest.mark.asyncio
@pytest.mark.parametrize("metrika", ["heart_rate", "body_battery", "stress", "steps"])
async def test_metric_filtruje_jen_radky_s_hodnotou_2026_10_28(metrika):
    db = _FalesnaDB()
    await G.get_garmin_ciq_history(hours=6, metric=metrika,
                                   current_user=SimpleNamespace(id=7), db=db)
    sql = _sql(db.dotazy[0])
    assert f"{metrika} is not null" in sql
    assert "user_id" in sql

"""RUN8 A18 / K6-6 (KONTROLA-RUN6-PRED-NASAZENIM, B6-2): diagnostika
K-R5B-1 v ``conftest.py`` měřila PŮJČENÁ spojení aplikačního enginu až PO
``engine.dispose()``. ``dispose()`` vymění pool za nový ⇒ ``checkedout()``
je vždy 0 ⇒ varování „K-R5B-1: … zůstalo N půjčených spojení“ nikdy
nepřišlo (falešný klid).

Oprava: počet se změří PŘED ``dispose()`` (v ``_zrus_ulohy_na_pozadi``)
a fixtura hlásí právě ten.

„Dnes spadne“: ``conftest.pujcena_pred_dispose`` neexistuje; měření až
po ``dispose()``.
"""
from __future__ import annotations

import asyncio
import inspect

from tests import conftest


class _Pool:
    def __init__(self, n: int) -> None:
        self.n = n

    def checkedout(self) -> int:
        return self.n


class _Engine:
    """Napodobí `AsyncEngine`: `dispose()` vymění pool za prázdný."""

    def __init__(self, n: int) -> None:
        self.pool = _Pool(n)

    async def dispose(self) -> None:
        self.pool = _Pool(0)


def test_a18_meri_se_pred_dispose_2026_11_05(monkeypatch):
    import database

    monkeypatch.setattr(database, "engine", _Engine(2))
    smycka = asyncio.new_event_loop()
    try:
        visi = smycka.run_until_complete(conftest._zrus_ulohy_na_pozadi(limit_s=0.5))
    finally:
        smycka.close()
    assert visi == []
    assert database.engine.pool.checkedout() == 0, "dispose proběhl"
    assert conftest.pujcena_pred_dispose() == 2, (
        "diagnostika musí vidět spojení půjčená PŘED dispose()"
    )


def test_a18_fixtura_hlasi_pocet_z_mereni_pred_dispose_2026_11_05():
    zdroj = inspect.getsource(conftest._ulohy_na_pozadi_nepreziji_test)
    assert "pujcena_pred_dispose()" in zdroj
    assert "_pujcena_spojeni_aplikace()" not in zdroj, (
        "⛔ měření po dispose() (vždy 0)"
    )
    uklid = inspect.getsource(conftest._zrus_ulohy_na_pozadi)
    assert uklid.index("_pujcena_spojeni_aplikace()") < uklid.index(
        "engine.dispose()"
    )

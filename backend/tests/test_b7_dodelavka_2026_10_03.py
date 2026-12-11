"""⭐ B7 dodělávka (noc 3. 10. 2026): NOC-B7-01, NOC-B7-05, NOC-B7-07, NOC-B7-08
(`docs/audit-overeni-2026-10-02/VYSLEDKY.md`). ⛔ Výpočet IOB beze změny.

Dnes spadne:
  * B7-07: test „97 časů × 10 dávek" porovnával nový kód sám se sebou —
    nově proti PEVNÝM hodnotám z `main` před B7 (fixture vygenerovaná důkazním
    skriptem auditora `dukazy/b7`).
  * B7-05: PUT se stejným subtypem dvakrát ⇒ dřív dva aktivní řádky → nově
    chyba `duplicitni_subtyp` (nic se nezapíše).
  * B7-08: selhání načtení parametrů ⇒ dřív 500 bez důvodu → nově 503
    s kódem `iob_parametry_nedostupne`.
  * B7-01: chybějící parametry ve výpočtu (ContextVar None) ⇒ dřív jen
    `logger.debug` → nově `logger.warning`; a stráž, že router předává
    parametry do všech vstupů výpočtu.
Bez DB.
"""
from __future__ import annotations

import asyncio
import inspect
import json
from pathlib import Path

import pytest
from fastapi import HTTPException

from routers import bolus_calculator as router_bc
import services.bolus_calculator_service as bcs
from services import iob_parametry as ip
from services.iob_service import calculate_iob_at_time
from tests.test_iob_parametry_2026_10_02 import NOW, _SADA_DAVEK, _migrovany

from datetime import timedelta

_FIX = Path(__file__).parent / "fixtures" / "iob_main_pred_b7_2026_10_03.json"


def test_b7_07_migrace_rovna_hodnotam_z_main_2026_10_03():
    ocekavane = json.loads(_FIX.read_text(encoding="utf-8"))["hodnoty"]
    par = _migrovany()
    for k in range(0, 8 * 12 + 1):
        t = NOW - timedelta(hours=2) + timedelta(minutes=5 * k)
        iob, aktivnich = calculate_iob_at_time(_SADA_DAVEK, t, iob_params=par)
        assert [iob, aktivnich] == ocekavane[k], t


def test_b7_05_duplicitni_subtyp_odmitnut_2026_10_03():
    with pytest.raises(ip.NeplatneParametry) as e:
        asyncio.run(ip.uloz_nastaveni(
            None, 1, [("fiasp", 360, 55), ("fiasp", 300, 55)],
            predvolba="vlastni", zmenil_user_id=1,
        ))
    assert ("duplicitni_subtyp", "fiasp") in [(k, s) for k, s, _d, _p in e.value.chyby]
    assert "dvakrát" in ip.text_kodu("duplicitni_subtyp", "fiasp", 0, 0, "cs")


def test_b7_08_selhani_parametru_je_503_s_duvodem_2026_10_03(monkeypatch):
    async def _boom(db, uid):
        raise RuntimeError("tabulka chybí")

    monkeypatch.setattr(router_bc, "efektivni_iob_parametry", _boom)
    user = type("U", (), {"id": 1})()
    with pytest.raises(HTTPException) as e:
        asyncio.run(router_bc._iob_parametry_uzivatele(db=None, current_user=user))
    assert e.value.status_code == 503
    assert e.value.detail["kod"] == "iob_parametry_nedostupne"


def test_b7_01_router_predava_parametry_vsude_2026_10_03():
    src = inspect.getsource(router_bc)
    for volani in ("suggest_dose(", "korekce_dose(", "confirm_suggestion("):
        assert src.count(f"bolus_calculator_service.{volani}") == 1, volani
    # každý vstup výpočtu dostane parametry uživatele (nic potichu „před B7")
    assert src.count("iob_parametry=_jen_parametry(iob_parametry)") == 3


def test_b7_01_chybejici_parametry_hlasi_warning_2026_10_03():
    src = inspect.getsource(bcs._compute_server_iob)
    assert "logger.warning(\"iob.parametry.nepredane_server_iob\"" in src

"""⭐ R5 (OPR-2, NOC-REP-04 + NOC-TEST-02, 3. 10. 2026): vážení čtení u výpadku.

Strana do výpadku (soused dál než 16 min) ⛔ nedostane automaticky 7,5 min:
½ odstupu k sousedovi na druhé straně (když ten výpadkem není), jinak
½ typického odstupu (medián odstupů ≤ 16 min). Vždy nejvýš 7,5 min.

Dnes spadne:
  * Dexcom: 30 min bez dat, jedno čtení 3,4, 30 min bez dat ⇒ dnes váha 15 min
    a 1 hypo epizoda 15 min → po opravě váha 5 min, žádná epizoda.
Pojistky (beze změny):
  * pravidelný Dexcom po 5 min a historie Libre po 15 min,
  * poslední čtení historie Libre před výpadkem dál 7,5 min do mezery,
  * konstanta výpadku jedna (glucose_stats = cgm_epizody).
Bez DB (čisté funkce).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from services import cgm_epizody
from services import glucose_stats as gs

UTC = timezone.utc
T0 = datetime(2026, 10, 3, 0, 0, tzinfo=UTC)


def _rada(start, minut, krok):
    return [start + timedelta(minutes=m) for m in range(0, minut, krok)]


def _cteni(casy, hodnoty):
    return [SimpleNamespace(timestamp=t, value=v) for t, v in zip(casy, hodnoty)]


def _dexcom_s_osamocenym():
    """2 h Dexcom 6,0 po 5 min · 30 min nic · 3,4 · 30 min nic · 2 h 6,0."""
    pred = _rada(T0, 120, 5)                                  # 00:00–01:55
    osamocene = T0 + timedelta(minutes=115 + 30)              # 02:25
    po = _rada(osamocene + timedelta(minutes=30), 120, 5)     # 02:55–…
    casy = pred + [osamocene] + po
    hodnoty = [6.0] * len(pred) + [3.4] + [6.0] * len(po)
    return casy, hodnoty, len(pred)


def test_osamocene_cteni_dexcom_vazi_5_min_2026_10_03():
    casy, _h, i = _dexcom_s_osamocenym()
    w = gs.vahy_casem(casy)
    assert w[i] == pytest.approx(5.0)  # dnes 15,0
    # sousedé výpadku: strana do výpadku podle druhé strany (2,5 min)
    assert w[i - 1] == pytest.approx(5.0)
    assert w[i + 1] == pytest.approx(5.0)


def test_osamocene_cteni_neudela_hypo_epizodu_2026_10_03():
    casy, hodnoty, _i = _dexcom_s_osamocenym()
    assert cgm_epizody.epizody_hypo(_cteni(casy, hodnoty)) == []  # dnes 1 × 15 min


def test_pravidelny_dexcom_a_historie_libre_beze_zmeny_2026_10_03():
    dex = _rada(T0, 600, 5)
    w = gs.vahy_casem(dex)
    assert w[0] == 10.0 and w[-1] == 10.0
    assert all(x == pytest.approx(5.0) for x in w[1:-1])
    libre = _rada(T0, 600, 15)
    w = gs.vahy_casem(libre)
    assert all(x == pytest.approx(15.0) for x in w)


def test_libre_pred_vypadkem_dal_7_5_min_do_mezery_2026_10_03():
    libre = _rada(T0, 120, 15) + _rada(T0 + timedelta(hours=4), 120, 15)
    w = gs.vahy_casem(libre)
    k = len(_rada(T0, 120, 15)) - 1  # poslední čtení před 2h výpadkem
    assert w[k] == pytest.approx(15.0)      # 7,5 zpět + 7,5 do mezery
    assert w[k + 1] == pytest.approx(15.0)  # první po výpadku


def test_bez_odstupu_do_16_min_typicky_je_7_5_2026_10_03():
    # dvě čtení hodinu od sebe: žádný „typický" odstup ⇒ 7,5 (jako dřív)
    assert gs.vahy_casem([T0, T0 + timedelta(hours=1)]) == [15.0, 15.0]


def test_jedna_konstanta_vypadku_2026_10_03():
    assert gs.VYPADEK_MIN == 16.0
    assert cgm_epizody.VYPADEK_MIN is gs.VYPADEK_MIN

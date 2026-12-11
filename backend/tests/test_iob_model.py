"""REFACTOR 2026-06: Záchranná síť pro IOB biexponenciální model.

Pokrývá čisté matematické jádro services/iob_service.py (Walsh 2014 /
OpenAPS oref0 exponenciální model) — část, na které stojí bolus kalkulátor
i report. Očekávané hodnoty jsou ověřené přímým výpočtem funkce
(replikace vzorce), viz komentáře.

2026-08: přibyla sekce na konci — `bolus_calculator_service._compute_matched_iob`
musí používat TENTÝŽ model a tytéž per-inzulinové parametry jako `current_iob`
(dřív měl vlastní lineární matematiku, viz komentář u té sekce).

Pozn.: testy importují `services.iob_service` (a v poslední sekci
`services.bolus_calculator_service`). Spouštět s `--noconftest`
(nepotřebují DB ani app fixtures), např.:
    python -m pytest tests/test_iob_model.py -q --noconftest
"""

import pytest

from services.iob_service import (
    INSULIN_SUBTYPE_PARAMS,
    _get_iob_params_for_subtype,
    _iob_fraction_biexp,
    _iob_fraction_linear,
)


# ═════════════════════════════════════════════════════════════════════════════
# Biexponenciální IOB frakce — hraniční chování
# ═════════════════════════════════════════════════════════════════════════════

def test_biexp_full_dose_at_t0():
    """V čase 0 je aktivní celá dávka (frakce = 1.0)."""
    assert _iob_fraction_biexp(0, 300, 75) == 1.0
    assert _iob_fraction_biexp(-10, 300, 75) == 1.0


def test_biexp_zero_after_dia():
    """Po uplynutí DIA je IOB = 0 (a zůstává 0)."""
    assert _iob_fraction_biexp(300, 300, 75) == 0.0
    assert _iob_fraction_biexp(360, 300, 75) == 0.0
    assert _iob_fraction_biexp(240, 240, 55) == 0.0  # Fiasp DIA


def test_biexp_monotonically_non_increasing():
    """IOB frakce nesmí v čase růst (inzulín jen ubývá)."""
    vals = [_iob_fraction_biexp(t, 300, 75) for t in range(0, 301, 15)]
    assert all(vals[i] >= vals[i + 1] for i in range(len(vals) - 1))


def test_biexp_always_within_unit_interval():
    """Frakce je vždy v [0, 1]."""
    for t in range(-30, 360, 5):
        f = _iob_fraction_biexp(t, 300, 75)
        assert 0.0 <= f <= 1.0


def test_biexp_known_values_novorapid():
    """Ověřené hodnoty pro NovoRapid (DIA=300, peak=75) — přímý výpočet vzorce."""
    assert _iob_fraction_biexp(60, 300, 75) == pytest.approx(0.764006, abs=1e-5)
    assert _iob_fraction_biexp(120, 300, 75) == pytest.approx(0.410580, abs=1e-5)
    assert _iob_fraction_biexp(150, 300, 75) == pytest.approx(0.268113, abs=1e-5)
    assert _iob_fraction_biexp(240, 300, 75) == pytest.approx(0.032925, abs=1e-5)


def test_biexp_known_values_fiasp():
    """Fiasp (DIA=240, peak=55) — rychlejší pokles než NovoRapid."""
    assert _iob_fraction_biexp(55, 240, 55) == pytest.approx(0.683895, abs=1e-5)
    assert _iob_fraction_biexp(120, 240, 55) == pytest.approx(0.239350, abs=1e-5)


def test_fiasp_decays_faster_than_novorapid():
    """Klinicky: Fiasp (kratší DIA) má ve stejném čase nižší IOB než NovoRapid."""
    t = 120
    assert _iob_fraction_biexp(t, 240, 55) < _iob_fraction_biexp(t, 300, 75)


# ═════════════════════════════════════════════════════════════════════════════
# Lineární model (legacy)
# ═════════════════════════════════════════════════════════════════════════════

def test_linear_fraction():
    assert _iob_fraction_linear(0, 300) == 1.0
    assert _iob_fraction_linear(150, 300) == pytest.approx(0.5)
    assert _iob_fraction_linear(300, 300) == 0.0
    assert _iob_fraction_linear(360, 300) == 0.0


# ═════════════════════════════════════════════════════════════════════════════
# Výběr parametrů dle subtypu
# ═════════════════════════════════════════════════════════════════════════════

def test_subtype_params_fiasp():
    p = _get_iob_params_for_subtype("fiasp")
    assert p["dia"] == 240
    assert p["peak"] == 55


def test_subtype_params_case_insensitive():
    assert _get_iob_params_for_subtype("FIASP") == _get_iob_params_for_subtype("fiasp")


def test_subtype_params_unknown_falls_back_to_default():
    """Neznámý subtyp → konzervativní default (NovoRapid 300/75 = delší DIA,
    méně stackingu)."""
    default = _get_iob_params_for_subtype("xyz_neexistuje")
    assert default["dia"] == 300
    assert default["peak"] == 75


def test_subtype_params_none_falls_back_to_default():
    default = _get_iob_params_for_subtype(None)
    assert default["dia"] == 300 and default["peak"] == 75


def test_subtype_params_table_documented_values():
    """Tabulka odpovídá dokumentaci (DIA/peak per subtyp)."""
    assert INSULIN_SUBTYPE_PARAMS["fiasp"] == {"dia": 240, "peak": 55}
    assert INSULIN_SUBTYPE_PARAMS["novorapid"] == {"dia": 300, "peak": 75}
    assert INSULIN_SUBTYPE_PARAMS["humalog"] == {"dia": 270, "peak": 65}
    assert INSULIN_SUBTYPE_PARAMS["apidra"] == {"dia": 255, "peak": 60}


# ═════════════════════════════════════════════════════════════════════════════
# `matched_iob` = TÝŽ model jako `current_iob` (sjednocení 2026-08)
#
# `bolus_calculator_service._compute_matched_iob` počítal do 8/2026 VLASTNÍ
# LINEÁRNÍ pokles `1 - elapsed/300` s natvrdo DIA 300 pro všechny inzuliny,
# zatímco `current_iob` (`_compute_server_iob`) je biexponenciální a respektuje
# subtyp. Zobrazovaný rozpad `iob_free = current_iob − matched_iob` byl proto
# ROZDÍLEM DVOU MODELŮ. Tyto testy hlídají, že se to nevrátí.
#
# POZOR: `matched_iob` je POUZE informativní (breakdown pro UI). Do doporučené
# dávky NEVSTUPUJE (AUDIT-FIX 2026-06 C2) — matematiku dávky hlídá
# tests/test_bolus_golden.py.
# ═════════════════════════════════════════════════════════════════════════════

from datetime import datetime, timedelta, timezone  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import services.bolus_calculator_service as bcs  # noqa: E402


class _FakeResult:
    def __init__(self, *, scalar=None, scalars_all=(), rows=()):
        self._scalar = scalar
        self._scalars_all = scalars_all
        self._rows = rows

    def scalar(self):
        return self._scalar

    def scalars(self):
        return SimpleNamespace(all=lambda: list(self._scalars_all))

    def __iter__(self):
        return iter(self._rows)


class _FakeDb:
    """Vrací připravené výsledky v pořadí volání db.execute()."""

    def __init__(self, results):
        self._results = list(results)

    async def execute(self, *args, **kwargs):
        assert self._results, "service provedl více dotazů, než test připravil"
        return self._results.pop(0)

    @property
    def remaining(self):
        return len(self._results)


def _linked_dose(amount, minutes_ago, subtype, *, now):
    """Dávka NAVÁZANÁ na jídlo (meal_event_id), jak ji čte _compute_matched_iob."""
    return SimpleNamespace(
        amount=amount,
        timestamp=now - timedelta(minutes=minutes_ago),
        insulin_type="rapid",
        insulin_name="pero",
        insulin_subtype=subtype,
        meal_event_id=1,
        is_deleted=False,
        is_prime=False,
    )


def _matched_db(doses):
    """FakeDb pro _compute_matched_iob: probe → dávky → per-pero subtypy."""
    return _FakeDb([
        _FakeResult(scalar=len(doses)),   # Sprint 9 FIX-3 existence probe
        _FakeResult(scalars_all=doses),   # navázané dávky
        _FakeResult(rows=[]),             # insulin_pen_subtypes (prázdné)
    ])


async def test_matched_iob_respects_insulin_subtype_fiasp_vs_novorapid():
    """Fiasp vs NovoRapid: TYTÉŽ dávky musí dát JINÝ matched_iob.

    Do 8/2026 dávaly OBĚ 5.6 U (lineární model, DIA 300 natvrdo) — Fiasp se
    tedy zobrazoval, jako by účinkoval o hodinu déle, než ve skutečnosti
    účinkuje (DIA 240).
    """
    now = datetime.now(timezone.utc)
    novorapid = [
        _linked_dose(4.0, 60, "novorapid", now=now),
        _linked_dose(4.0, 120, "novorapid", now=now),
    ]
    fiasp = [
        _linked_dose(4.0, 60, "fiasp", now=now),
        _linked_dose(4.0, 120, "fiasp", now=now),
    ]

    m_novorapid = await bcs._compute_matched_iob(_matched_db(novorapid), 1)
    m_fiasp = await bcs._compute_matched_iob(_matched_db(fiasp), 1)

    # Biexponenciální model + parametry subtypu (tolerance kryje ~vteřinu
    # rozdílu mezi `now` v testu a `now` uvnitř service).
    assert m_novorapid == pytest.approx(4.70, abs=0.02)
    assert m_fiasp == pytest.approx(3.53, abs=0.02)

    # Jádro nálezu: subtyp se PROJEVÍ, a Fiasp odeznívá rychleji.
    assert m_fiasp < m_novorapid
    # Regrese: ani jedna hodnota nesmí být zpátky lineárních 5.6 U.
    assert m_novorapid < 5.5 and m_fiasp < 5.5


async def test_matched_iob_zero_when_no_linked_doses():
    """Bez navázaných dávek se hlavní sken vůbec nespustí (Sprint 9 FIX-3)."""
    db = _FakeDb([_FakeResult(scalar=0)])
    assert await bcs._compute_matched_iob(db, 1) == 0.0
    assert db.remaining == 0


async def test_matched_iob_never_exceeds_current_iob():
    """Invariant rozpadu: matched <= current → iob_free nikdy záporné.

    `_compute_matched_iob` je PODMNOŽINA dávek `_compute_server_iob` a nově
    i TÝŽ model — nerovnost tedy musí platit i tam, kde ji lineární model
    porušoval (Fiasp: linear matched 5.6 U > biexp current 3.53 U → iob_free
    se ořezávalo na 0 a UI tvrdilo, že žádný „volný" inzulin není).
    """
    now = datetime.now(timezone.utc)
    doses = [
        _linked_dose(4.0, 60, "fiasp", now=now),
        _linked_dose(4.0, 120, "fiasp", now=now),
    ]
    # nenavázaná dávka navíc — je v current_iob, ale NE v matched
    free = _linked_dose(2.0, 30, "fiasp", now=now)
    free.meal_event_id = None

    current = await bcs._compute_server_iob(
        _FakeDb([_FakeResult(scalars_all=doses + [free]), _FakeResult(rows=[])]), 1
    )
    matched = await bcs._compute_matched_iob(_matched_db(doses), 1)

    assert matched <= current
    assert round(current - matched, 2) > 0  # volný inzulin je vidět
    # a je to opravdu ta nenavázaná dávka (2 U, 30 min → biexp frakce < 1)
    assert 0.0 < current - matched < 2.0

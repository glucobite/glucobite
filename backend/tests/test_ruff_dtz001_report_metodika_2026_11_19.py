"""Ruff DTZ001 v ``routers/report_html.py`` (19. 11. 2026, generálka 1 CI lokálně).

Veřejné CI (``cd backend && ruff check .``, ruff 0.3.2) padalo mimo jiné na
``_DEN_ZMENY_METODIKY_SNAPSHOTU = datetime(2026, 10, 2).date()`` (naivní
``datetime``). Oprava jen doplní ``tzinfo`` — ``.date()`` vrací tentýž den.

⛔ Report pro lékaře: žádné vypočtené číslo se nesmí změnit. Proto test zamyká:
1. konstanta je pořád přesně ``date(2026, 10, 2)`` (typ ``date``, ne ``datetime``);
2. ``_metodika_snimku`` dává pro hraniční dny STEJNÉ výsledky jako dřív
   (1 / None / 2, naivní i časová pásma, klíč ``metodika`` má přednost);
3. v modulu není žádné volání ``datetime(...)`` bez ``tzinfo`` (= DTZ001) —
   dnes spadne → po opravě projde, bez závislosti na nainstalovaném ruffu.
Bez DB.
"""
from __future__ import annotations

import ast
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from routers import report_html as rh

_SOUBOR = Path(rh.__file__)


@pytest.fixture(scope="session")
def setup_schema():
    """No-op přepis DB fixtury z conftest.py — modul DB nepotřebuje."""
    yield


def test_konstanta_je_porad_2_10_2026():
    assert rh._DEN_ZMENY_METODIKY_SNAPSHOTU == date(2026, 10, 2)
    assert type(rh._DEN_ZMENY_METODIKY_SNAPSHOTU) is date


@pytest.mark.parametrize("generated_at, ocekavano", [
    (datetime(2026, 10, 1, 12, 0), 1),
    (datetime(2026, 10, 2, 0, 0), None),
    (datetime(2026, 10, 2, 23, 59), None),
    (datetime(2026, 10, 3, 0, 0), 2),
    # UTC večer 1. 10. = pražský 2. 10. ⇒ den nasazení (neznámá metodika)
    (datetime(2026, 10, 1, 22, 30, tzinfo=timezone.utc), None),
    (datetime(2026, 10, 1, 21, 30, tzinfo=timezone.utc), 1),
    (datetime(2026, 10, 2, 22, 30, tzinfo=timezone.utc), 2),
    (date(2026, 10, 1), 1),
    (date(2026, 10, 2), None),
    (date(2026, 10, 3), 2),
    (None, None),
])
def test_metodika_snimku_beze_zmeny(generated_at, ocekavano):
    s = SimpleNamespace(generated_at=generated_at)
    assert rh._metodika_snimku(s, {}) == ocekavano


def test_klic_metodika_ma_prednost():
    s = SimpleNamespace(generated_at=datetime(2026, 10, 2, 12, 0))
    assert rh._metodika_snimku(s, {"metodika": 2}) == 2
    assert rh._metodika_snimku(s, {"metodika": True}) is None


def _je_volani_datetime(uzel: ast.Call) -> bool:
    f = uzel.func
    if isinstance(f, ast.Name):
        return f.id == "datetime"
    return isinstance(f, ast.Attribute) and f.attr == "datetime" \
        and isinstance(f.value, ast.Name) and f.value.id == "datetime"


def test_report_html_bez_naivniho_datetime_dtz001():
    strom = ast.parse(_SOUBOR.read_text(encoding="utf-8"))
    naivni = []
    for uzel in ast.walk(strom):
        if not (isinstance(uzel, ast.Call) and _je_volani_datetime(uzel)):
            continue
        if any(k.arg == "tzinfo" for k in uzel.keywords):
            continue
        if len(uzel.args) >= 8:  # tzinfo jako 8. poziční argument
            continue
        naivni.append(uzel.lineno)
    assert not naivni, f"naivní datetime(...) bez tzinfo na řádcích {naivni}"

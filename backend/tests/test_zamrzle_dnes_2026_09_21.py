"""„Zamrzlé dnes“ — testy, které drží pravdu jen v den, kdy byly napsané.

PROČ TENHLE SOUBOR EXISTUJE (backlog 21. 9. 2026)
-------------------------------------------------
18. 9. spadl ``test_data_sources_hint_i18n_2026_09_10.py`` ⛔ beze změny kódu:
měl v sobě ``_NOW = datetime(2026, 9, 10, …)``, zatímco kód se ptal na
skutečný čas. *Test, který drží pravdu jen v den, kdy byl napsán, není
pojistka — je to odpočet.*

JAK SE HLEDALO (21. 9. 2026) — ať se to nemusí vymýšlet znovu
--------------------------------------------------------------
Natvrdo zapsaných dat je v ``tests/`` přes 260 (64 souborů) a drtivá většina
je v pořádku: čas se předává testovanému kódu jako parametr (``now=NOW``),
takže je zmrazený i v kódu. Statické pravidlo „žádné ``datetime(2026, …)``“
by tedy lhalo. Proto se to měřilo EMPIRICKY: celá sada se pustila s posunutými
hodinami (``libfaketime``, ``FAKETIME=+400d`` a ``+1100d``, PostgreSQL pod
týmž posunem) a porovnala s během v reálném čase. Rozdíl = odpočty:

  * ``test_wearable_daily_rollup_db_2026_08.py`` — ``_DAY = date(2026, 8, 20)``
    vs. ``aggregate_realtime_to_daily(days=30)``, které počítá okno od
    SKUTEČNÉHO teď. Od 19. 9. 2026 tři testy červené beze změny kódu.
    ⇒ opraveno kotvou na ``now()`` (den před týdnem).

Nic dalšího při posunu o 400 ani 1100 dní nespadlo.

Postup k zopakování (Linux, z ``backend/``)::

    LD_PRELOAD=…/libfaketime.so.1 FAKETIME=+400d FAKETIME_NO_CACHE=1 \\
        python -m pytest tests/ -q      # PostgreSQL pusť pod stejným LD_PRELOAD

Co se tu hlídá: opravená kotva se nesmí vrátit k pevnému datu.
"""
from __future__ import annotations

from datetime import datetime, timezone

from tests import test_wearable_daily_rollup_db_2026_08 as rollup

#: Okno, které `GarminService.aggregate_realtime_to_daily(days=30)` počítá
#: od skutečného teď — testovaný den musí ležet uvnitř.
_ROLLUP_WINDOW_DAYS = 30


def test_den_v_rollup_testu_je_ukotveny_na_now_a_lezi_v_oknu_agregace():
    today = datetime.now(timezone.utc).date()
    age = (today - rollup._DAY).days
    assert 0 <= age < _ROLLUP_WINDOW_DAYS, (
        f"_DAY={rollup._DAY} je {age} dní starý — mimo {_ROLLUP_WINDOW_DAYS}denní okno "
        "aggregate_realtime_to_daily(days=30). Vrátilo se pevné datum? "
        "Kotva musí být relativní k now()."
    )

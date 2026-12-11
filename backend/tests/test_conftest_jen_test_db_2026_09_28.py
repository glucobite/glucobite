"""conftest smí mazat JEN databázi ``glucobite_test`` (N4 / SO-NEW-06, 28. 9. 2026).

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
``tests/conftest.py::setup_schema`` (session, autouse) dělá nad DB
z ``TEST_DATABASE_URL`` terminate všech spojení, ``drop_all``, ``create_all``
a na konci znovu ``drop_all``. Do 28. 9. 2026 se jméno DB nekontrolovalo ⇒
ruční ``pytest`` se zkopírovanou produkční adresou by ⛔ smazal ostrou DB.

⭐ Test „dnes spadne": ``test_netestovaci_db_se_zastavi_pred_pripojenim``
s původním conftestem ``--collect-only`` nad DB ``glucobite`` projde (kód 0).

⛔ Nic se nepřipojuje: podprocesy míří na ``127.0.0.1:1`` a jen sbírají testy.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest


_BACKEND = Path(__file__).resolve().parents[1]
# Malý soubor — sbírá se jen kvůli importu conftestu.
_CIL = "tests/test_conftest_hermeticky_jwt_2026_09_21.py"


def _sber(db_cast: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    # ⛔ nedosažitelný hostitel: kdyby se cokoli připojovalo, spadne to, ⛔ nesmaže
    env["TEST_DATABASE_URL"] = f"postgresql+asyncpg://u:tajneheslo@127.0.0.1:1/{db_cast}"
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
         "--collect-only", _CIL],
        cwd=_BACKEND, env=env, capture_output=True, text=True, timeout=150,
    )


@pytest.mark.parametrize("db_cast", [
    "glucobite",                              # ⭐ produkční jméno — dnes projde
    "postgres",                               # starý sandbox
    "glucobite_test_kopie",
    "glucobite_test?options=-csearch_path%3Dx",
    "",
])
def test_netestovaci_db_se_zastavi_pred_pripojenim(db_cast):
    r = _sber(db_cast)
    vystup = r.stdout + r.stderr
    assert r.returncode != 0, f"conftest přijal DB {db_cast!r}:\n{vystup[-800:]}"
    assert "odmítá TEST_DATABASE_URL" in vystup, vystup[-800:]
    # ⛔ heslo z URL se do hlášky nedostane
    assert "tajneheslo" not in vystup
    # ⛔ ani sběr testů neproběhl (zastaveno při importu conftestu)
    assert "collected" not in vystup


def test_glucobite_test_projde():
    r = _sber("glucobite_test")
    assert r.returncode == 0, (r.stdout + r.stderr)[-800:]
    assert "odmítá TEST_DATABASE_URL" not in r.stdout + r.stderr


def test_kontrola_je_pred_engine_a_importem_app():
    src = (_BACKEND / "tests" / "conftest.py").read_text(encoding="utf-8")
    kontrola = src.index("_duvod_odmitnuti_db = _proc_neni_testovaci_db(_TEST_DB)")
    assert kontrola < src.index('os.environ["DATABASE_URL"] = _TEST_DB')
    assert kontrola < src.index("from main import app")
    assert kontrola < src.index("_test_engine = create_async_engine(")


def test_zadny_unikovy_prepinac():
    """⛔ Guard se nesmí dát vypnout proměnnou prostředí (obešel by se omylem)."""
    src = (_BACKEND / "tests" / "conftest.py").read_text(encoding="utf-8")
    blok = src[src.index("POVOLENE_TEST_DB"):src.index('os.environ["DATABASE_URL"] = _TEST_DB')]
    assert "getenv" not in blok and "os.environ" not in blok


# G-2 (19. 11. 2026): _URL a test_shoda_s_benchmarkem_ops07 -> test_conftest_jen_test_db_soukrome_2026_11_19.py
# (čte soukromý backend/scripts/bench_report_90d.py, veřejný export ho nenese).



"""U12 / F3 (zkušebna U11-A, 18. 10. 2026): texty souhlasů při startu backendu.

Nález F3: čistá instalace má po migracích v ``consent_versions`` jen verzi 1,
``consent_texts.json`` je výš ⇒ ``POST /consents`` = 409
``stale_or_unknown_version``, dokud někdo ručně nepustí
``scripts/seed_consent_versions.py``.

Oprava: start backendu změří soulad (logika ``check_consent_versions``)
a když CHYBÍ řádky, pustí idempotentní seed (``seed_consent_versions.upsert_texty``).
Produkce se souladem = no-op. ⛔ Fail-safe: chyba / překročený čas ⇒ WARNING,
start jede dál.

„Dnes padá" (HEAD 40c352e2): modul ``services/consent_seed_pri_startu.py``
ani ``upsert_texty`` neexistují a ``main.py`` nic takového nevolá ⇒ všechny
testy spadnou.

Bez DB (falešná session) — jde pustit i lokálně:
    cd backend && python -m pytest --noconftest -q -p no:cacheprovider \\
        tests/test_u12_consent_seed_pri_startu_2026_10_18.py
"""
from __future__ import annotations

import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import asyncio  # noqa: E402
import json  # noqa: E402
import pathlib  # noqa: E402

import pytest  # noqa: E402

from scripts import check_consent_versions as chk  # noqa: E402
from scripts import seed_consent_versions as seed  # noqa: E402
from services import consent_seed_pri_startu as cs  # noqa: E402

_BACKEND = pathlib.Path(__file__).resolve().parents[1]
DATA = json.loads(seed._JSON.read_text(encoding="utf-8"))


def _radky_jako_produkce() -> list[dict]:
    ocek, _ = chk.ocekavane_radky(DATA)
    assert ocek, "consent_texts.json nemá co seedovat?"
    return [{**o, "is_active": True} for o in ocek]


def _radky_cista_instalace() -> list[dict]:
    """Jen verze 1 z migrací (otisk jiný — text verze 1 v JSON už není)."""
    return [{"purpose": o["purpose"], "locale": o["locale"], "version": 1,
             "text_hash": "0" * 64, "is_active": True}
            for o in chk.ocekavane_radky(DATA)[0] if o["version"] != 1]


class _Session:
    def __init__(self, stav: dict):
        self.stav = stav

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def commit(self):
        self.stav["commity"] += 1

    async def rollback(self):
        pass


@pytest.fixture
def svet(monkeypatch):
    """Falešná DB: `nacti_radky` čte `stav["radky"]`, `upsert_texty` doplní
    očekávané řádky (jako skutečný seed) a počítá volání."""
    stav = {"radky": [], "upserty": 0, "commity": 0}

    async def _nacti(db):
        return list(stav["radky"])

    async def _upsert(db, data):
        stav["upserty"] += 1
        stav["radky"] = _radky_jako_produkce()
        return len(stav["radky"]), {}

    monkeypatch.setattr(chk, "nacti_radky", _nacti)
    monkeypatch.setattr(seed, "upsert_texty", _upsert)
    stav["tovarna"] = lambda: _Session(stav)
    return stav


async def test_produkce_se_souladem_je_no_op_2026_10_18(svet):
    svet["radky"] = _radky_jako_produkce()
    out = await cs.zajisti_texty_souhlasu(svet["tovarna"], data=DATA)
    assert out == cs.STAV_OK
    assert svet["upserty"] == 0 and svet["commity"] == 0, "⛔ produkce: nic se nezapisuje"


async def test_cista_instalace_se_naseeduje_2026_10_18(svet):
    svet["radky"] = _radky_cista_instalace()
    out = await cs.zajisti_texty_souhlasu(svet["tovarna"], data=DATA)
    assert out == cs.STAV_NASEEDOVANO
    assert svet["upserty"] == 1 and svet["commity"] == 1
    # Druhý start = no-op (idempotence).
    out2 = await cs.zajisti_texty_souhlasu(svet["tovarna"], data=DATA)
    assert out2 == cs.STAV_OK and svet["upserty"] == 1


async def test_prazdna_tabulka_se_naseeduje_2026_10_18(svet):
    svet["radky"] = []
    assert await cs.zajisti_texty_souhlasu(svet["tovarna"], data=DATA) == cs.STAV_NASEEDOVANO


async def test_zmeneny_text_bez_nove_verze_se_neprepise_sam_2026_10_18(svet):
    """⚖️ Otisk nesedí (text změněn BEZ nové verze) ⇒ ⛔ nepřepisovat
    automaticky, jen WARNING — rozhoduje člověk."""
    radky = _radky_jako_produkce()
    radky[0] = {**radky[0], "text_hash": "f" * 64}
    svet["radky"] = radky
    out = await cs.zajisti_texty_souhlasu(svet["tovarna"], data=DATA)
    assert out == cs.STAV_NESOULAD
    assert svet["upserty"] == 0 and svet["commity"] == 0


async def test_chyba_db_nezastavi_start_2026_10_18(monkeypatch, svet):
    async def _spadne(db):
        raise ConnectionError("db dole")

    monkeypatch.setattr(chk, "nacti_radky", _spadne)
    out = await cs.zajisti_texty_souhlasu(svet["tovarna"], data=DATA)
    assert out == cs.STAV_CHYBA


async def test_pomala_db_nezdrzi_start_2026_10_18(monkeypatch, svet):
    async def _visi(db):
        await asyncio.sleep(5)
        return []

    monkeypatch.setattr(chk, "nacti_radky", _visi)
    out = await cs.zajisti_texty_souhlasu(svet["tovarna"], data=DATA, limit_s=0.05)
    assert out == cs.STAV_CHYBA


async def test_necitelny_json_je_nevime_ne_chyba_startu_2026_10_18(svet):
    out = await cs.zajisti_texty_souhlasu(svet["tovarna"], data={"bez_locales": 1})
    assert out == cs.STAV_NEVIME
    assert svet["upserty"] == 0


def test_start_backendu_vola_seed_fail_safe_2026_10_18():
    """`main.py` startup volá `zajisti_texty_souhlasu` v try/except, pod
    zámkem migrace (seeduje jen jedna instance)."""
    src = (_BACKEND / "main.py").read_text(encoding="utf-8")
    i_zamek = src.index("async with startup_migration_lock():")
    i_volani = src.index("await zajisti_texty_souhlasu()")
    i_hotovo = src.index('logger.info("startup.migrate_seed.done")')
    assert i_zamek < i_volani < i_hotovo
    okoli = src[i_volani - 300:i_volani + 300]
    assert "try:" in okoli and "except Exception" in okoli


def test_seed_skript_a_start_sdili_jednu_logiku_2026_10_18():
    """⛔ Žádná druhá kopie pravidel seedu: skript i start volají `upsert_texty`."""
    src_seed = (_BACKEND / "scripts" / "seed_consent_versions.py").read_text(encoding="utf-8")
    src_start = (_BACKEND / "services" / "consent_seed_pri_startu.py").read_text(encoding="utf-8")
    assert "await upsert_texty(db, data)" in src_seed
    assert "from scripts.seed_consent_versions import upsert_texty" in src_start
    assert "from scripts.check_consent_versions import nacti_radky, vyhodnot" in src_start
    assert "ConsentVersion(" not in src_start

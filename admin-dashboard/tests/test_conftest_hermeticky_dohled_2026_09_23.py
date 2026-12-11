"""Fixtura dohledu nese ZDRAVOTNÍ BLOK `/system` včetně `alembic_version`.

PROČ TENHLE SOUBOR EXISTUJE (23. 9. 2026)
-----------------------------------------
Backendová půlka téhle práce je hotová od 21. 9. (`backend/tests/conftest.py`
+ `test_conftest_hermeticky_jwt_2026_09_21.py`): testy si ⛔ nesmí nechat
vnutit stav z prostředí a z živé databáze.

U dohledu zbývala přesně opačná varianta téže vady: ``tests/conftest.py``
posílal v obálce ``/system`` ⛔ **jen ``ingest``**. Backend přitom
(`services/admin_dashboard_service.py::get_system`) posílá vedle něj
``database``, ``migrations``, ``schedulers`` a ``storage`` — a ``migrations``
je sonda nad tabulkou **``alembic_version``** (``current`` / ``head`` /
``match``, viz ``_migrations_state``).

⛔ Následek: čtyři karty nahoře na stránce Systém se v KAŽDÉM testu vykreslily
jako ❔ ``unknown`` — tedy tvar, který backend posílá jen tehdy, když sonda
spadla. Vykreslení **zdravých** ani **rozjetých** migrací nebylo čím otestovat
a kdo to chtěl vidět, musel pustit dohled proti živému backendu nad živou DB —
⛔ tedy si stav vynutit tabulkou ``alembic_version`` na serveru.

⭐ *Zelený test nad vymyšleným tvarem dat je horší než žádný* — a ❔ nad
tvarem, který se v provozu nevyskytuje, je jeho dvojče.

🪤 Mutace, na které tenhle soubor musí zčervenat: vyhodit z fixtury blok
``migrations`` (nebo ho zplošťovat na ``{"state": ...}`` bez ``current`` /
``head`` / ``match``).

⚠️ ``admin-dashboard/pyproject.toml`` má ``addopts = "-q"`` — při ručním běhu
je výpis tichý; podrobnosti vyvolá ``-vv``.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests import conftest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_SERVICE = (
    _REPO_ROOT / "backend" / "services" / "admin_dashboard_service.py"
)

#: Karty, které stránka Systém kreslí nahoře (`templates/system.html`).
_KARTY = ("database", "migrations", "schedulers", "storage")


def _system_data(fake_api) -> dict:
    return fake_api.responses["/system"]["data"]


def _karta(html: str, code: str) -> str:
    """Kus HTML jedné karty (`<article …><code>…{code}…</code>…</article>`)."""
    for blok in re.findall(r"<article class=\"metric-card.*?</article>", html, re.S):
        if f">{code}<" in blok:
            return blok
    raise AssertionError(f"karta {code!r} na stránce není")


# ═══════════════════════════════════════════════════════════════════════════
# A) FIXTURA — tvar, který backend opravdu posílá
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("klic", _KARTY)
def test_fixtura_posila_cely_zdravotni_blok(fake_api, klic):
    data = _system_data(fake_api)
    assert klic in data, (
        f"`/system` ve fixtuře neposílá {klic!r} ⇒ karta se vykreslí jako ❔ "
        "a vykreslení zdravého stavu nemá co otestovat"
    )
    assert data[klic].get("state") == "ok"


def test_fixtura_nese_sondu_alembic_version(fake_api):
    """`migrations` = sonda nad tabulkou `alembic_version`, ⛔ ne holý stav."""
    migrations = _system_data(fake_api)["migrations"]
    assert set(migrations) >= {"state", "current", "head", "match"}
    # ⚠️ SEZNAMY revizí, ⛔ ne řetězce — backend dává `sorted(db_revs)`.
    assert isinstance(migrations["current"], list)
    assert isinstance(migrations["head"], list)
    assert migrations["match"] is True


def test_tvar_odpovida_backendu(fake_api):
    """Zdroj pravdy je backend, ⛔ ne naše představa.

    ⛔ Nečte se DB ani se neimportuje backend (dohled nesmí mít DB ovladače —
    `test_sections_read_only.py`). Čte se ZDROJ: `get_system` skládá `data`
    z týchž klíčů a `_migrations_state` vrací `current`/`head`/`match`.
    """
    src = _BACKEND_SERVICE.read_text(encoding="utf-8")
    for klic in _KARTY:
        assert f'"{klic}": {{' in src, (
            f"backend už klíč {klic!r} v /system neposílá — fixtura je pozadu"
        )
    assert '"current": sorted(db_revs), "head": sorted(heads), "match": ok' in src
    assert "SELECT version_num FROM alembic_version" in src


# ═══════════════════════════════════════════════════════════════════════════
# B) VYKRESLENÍ — teprve tohle je ta ušetřená cesta k živé DB
# ═══════════════════════════════════════════════════════════════════════════
def test_stranka_kresli_zdrave_migrace_a_ne_otaznik(admin_client):
    html = admin_client.get("/system").text
    for klic in _KARTY:
        karta = _karta(html, klic)
        assert "state-ok" in karta, f"karta {klic} není zelená: {karta}"
        assert "state-unknown" not in karta


def test_rozjeta_migrace_se_netvari_jako_poradek(fake_api, admin_client):
    """`current != head` (⛔ rozjetá migrace) ⛔ NESMÍ být zelená.

    Tohle je ten stav, kvůli kterému sonda vznikla — a do 23. 9. 2026 se
    nedal v testu vůbec vyrobit.
    """
    fake_api.responses["/system"] = {
        **fake_api.responses["/system"],
        "data": {
            **_system_data(fake_api),
            "migrations": {"state": "degraded", "current": ["0079"],
                           "head": ["0080"], "match": False},
        },
    }
    karta = _karta(admin_client.get("/system").text, "migrations")
    assert "state-ok" not in karta
    assert "state-degraded" in karta


def test_spadla_sonda_je_otaznik_a_ne_zelena(fake_api, admin_client):
    """Když sonda spadne, backend pošle `unknown` + trojici `None`."""
    fake_api.responses["/system"] = {
        **fake_api.responses["/system"],
        "data": {
            **_system_data(fake_api),
            "migrations": {"state": "unknown", "current": None,
                           "head": None, "match": None},
        },
    }
    karta = _karta(admin_client.get("/system").text, "migrations")
    assert "state-ok" not in karta
    assert "state-unknown" in karta


# ═══════════════════════════════════════════════════════════════════════════
# C) ZDROJOVÁ POJISTKA — ať se to nevrátí
# ═══════════════════════════════════════════════════════════════════════════
def test_conftest_ma_blok_migraci_natvrdo():
    src = Path(conftest.__file__).read_text(encoding="utf-8")
    assert '"migrations": {"state": "ok", "current": ["0080"]' in src


def test_conftest_zamerne_neposila_verzi_backendu(fake_api):
    """⛔ `backend: {version}` ve fixtuře být NESMÍ.

    `test_versions_2026_09_02.py::test_system_page_admits_unknown_backend_version`
    na jeho nepřítomnosti stojí: dohled musí umět přiznat „Backend svoji verzi
    neposlal" (build starší než 1.8.0). ⭐ Doplnění zdravotního bloku tuhle
    díru ⛔ nezaplácne omylem.
    """
    assert "backend" not in _system_data(fake_api)


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................

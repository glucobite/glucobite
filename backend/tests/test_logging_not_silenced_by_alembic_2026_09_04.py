"""⛔⛔ Alembic nesmí při startovní migraci oslepit celý backend.

CO SE STALO (2026-09-04)
-----------------------
Backend měl v logu za **48 hodin 19 řádků**. Synchronizace Oury byla **tři dny
mrtvá** a ⛔ nikdo se to nedozvěděl — protože se to hlásilo jako INFO a INFO
se zahazovalo.

Řetěz příčin:

1. ``main.py`` spustí při startu ``command.upgrade(alembic_cfg, "head")``
2. alembic načte ``migrations/env.py``
3. ten volal ``fileConfig(config.config_file_name)``
4. 🪤 ``logging.config.fileConfig()`` má ve výchozím stavu
   **``disable_existing_loggers=True``** a aplikuje ``[logger_root] level = WARN``
   z ``alembic.ini``
5. ⇒ ⛔ od té chvíle se v **celém procesu** zahodí všechno pod WARNING —
   ``startup.migrate_seed.done``, všech 14 ``*_sync.started``,
   ``wearables.batch_start`` i ``wearables.oura.done`` se ``status="error"``

⭐ **Poznávací znamení v logu:** prefix ``WARNI [jmeno.loggeru]``. To je
``%(levelname)-5.5s`` z ``[formatter_generic]`` v ``alembic.ini``
(„WARNING" oříznuté na pět znaků) — ⛔ **ne** náš structlog, ten píše čistý JSON.

⭐ PROČ JE TENHLE TEST STATICKÝ
------------------------------
Chování by šlo testovat i tak, že se ``fileConfig`` doopravdy zavolá a změří se
úroveň root loggeru. ⛔ Jenže logování je **globální stav procesu** — takový test
by nastavení rozbil i ostatním testům v běhu a stal by se zdrojem náhodných
pádů. ⭐ Proto se čte zdroják: past je v **jednom konkrétním volání**, a to se
dá uhlídat spolehlivě a bez vedlejších účinků.

📌 Stejný trik používá ``admin-dashboard/tests/test_versions_2026_09_02.py``.
"""
from __future__ import annotations

from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    path = BACKEND / relative
    assert path.is_file(), f"⛔ Čekal jsem soubor {relative}, ale není tam."
    return path.read_text(encoding="utf-8")


def test_env_py_nevypina_existujici_loggery() -> None:
    """⭐ ``fileConfig`` MUSÍ dostat ``disable_existing_loggers=False``."""
    env_py = _read("migrations/env.py")
    assert "fileConfig(" in env_py, "⛔ Zmizelo volání fileConfig — ověř, co ho nahradilo."
    assert "disable_existing_loggers=False" in env_py, (
        "⛔⛔ `migrations/env.py` volá `fileConfig()` bez "
        "`disable_existing_loggers=False`.\n"
        "⇒ Alembic při startovní migraci VYPNE loggery celé aplikace a backend "
        "oslepne na všechno pod WARNING.\n"
        "⚠️ Přesně tohle 4. 9. 2026 způsobilo, že tři dny mrtvá synchronizace "
        "Oury nebyla nikde vidět."
    )


def test_env_py_respektuje_configure_logger() -> None:
    """⭐ Když migraci pouští aplikace, logování si nastavuje ⭐ ONA."""
    env_py = _read("migrations/env.py")
    assert 'attributes.get(' in env_py and '"configure_logger"' in env_py, (
        "⛔ `migrations/env.py` nekontroluje `config.attributes['configure_logger']`.\n"
        "⇒ Alembic si přenastaví logování i tehdy, když ho volá aplikace, "
        "která má vlastní (`utils/logging.py`).\n"
        "⭐ Při ručním `alembic upgrade head` z příkazové řádky atribut chybí → "
        "výchozí True → formátování z `alembic.ini` funguje jako dřív."
    )


def test_main_py_vypina_alembicu_konfiguraci_logovani() -> None:
    """⭐ Druhá polovina opravy — ⛔ bez ní je ta první k ničemu."""
    main_py = _read("main.py")
    assert 'alembic_cfg.attributes["configure_logger"] = False' in main_py, (
        "⛔⛔ V `main.py` chybí `alembic_cfg.attributes[\"configure_logger\"] = False` "
        "před `command.upgrade()`.\n"
        "⇒ Alembic přepíše logování celého procesu na WARN a backend oslepne."
    )


def test_alembic_ini_ma_porad_root_na_warn() -> None:
    """⭐ Ostraha proti falešnému klidu.

    ⛔ Tenhle test **nechce**, aby se `alembic.ini` opravovalo — WARN je tam
    pro ruční spouštění z příkazové řádky v pořádku. ⭐ Je tu proto, že kdyby
    ho někdo „opravil" na INFO, past by **zdánlivě zmizela** a oba testy výš
    by se pak daly nevědomky smazat jako zbytečné. ⇒ ⭐ Když tenhle test spadne,
    ⛔ neupravuj ho — přečti si nejdřív hlavičku souboru.
    """
    ini = _read("alembic.ini")
    assert "level = WARN" in ini, (
        "⚠️ `alembic.ini` už nemá `level = WARN`. ⭐ To je samo o sobě v pořádku, "
        "⛔ ale znamená to, že past má teď jinou podobu — projdi hlavičku tohohle "
        "souboru a rozmysli, jestli pojistky výš pořád dávají smysl."
    )

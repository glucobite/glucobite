"""OPS vlna 0 / KROK 7 — log musí přežít recreate kontejneru.

PROČ TENHLE TEST EXISTUJE
-------------------------
Docker drží stdout log **uvnitř kontejneru**. Každý `docker compose up -d` po
přebuildu vyrobí NOVÝ kontejner → historie začíná od nuly. 25. 8. 2026 to
znamenalo, že `docker compose logs --since 72h glucobite` vrátil **7 řádků**
a zpětně dohledat noční průběh **nešlo**.

U aplikace, která hlídá noční hypoglykémie, je to vážnější, než to vypadá:
když v noci něco selže a ráno není jak zjistit co, tak se to nikdy neopraví.

Řešení = druhý handler do `/app/logs` (bind-mount na hostitele) s rotací.

⚠️ Dvě věci, které test hlídá především:
  1. **Nezapisovatelný adresář NESMÍ shodit logování.** `/app/logs` je
     bind-mount → přebíjí `chown` z Dockerfile. Přesně tohle potkalo
     `/app/data` 4. 8. (tiše nešel report ani lékařské dokumenty).
  2. **Selhání se musí ozvat.** Pozitivní detekce — „logy se neukládají" je
     porucha, kterou nikdo nezpozoruje, dokud je nepotřebuje.
"""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

import pytest

from utils.logging import _add_file_handler


@pytest.fixture(autouse=True)
def ciste_prostredi(monkeypatch):
    """Testy NESMÍ záviset na okolním prostředí.

    Zjištěno při psaní (25. 8.): stačilo pustit sadu s `LOG_TO_FILE=false`
    v shellu a tři z těchhle testů spadly — ne kvůli kódu, ale kvůli
    zděděné proměnné. Test závislý na okolí je test, kterému se nedá věřit.
    """
    for promenna in ("LOG_TO_FILE", "LOG_DIR", "LOG_FILE_MAX_BYTES", "LOG_FILE_BACKUP_COUNT"):
        monkeypatch.delenv(promenna, raising=False)


@pytest.fixture()
def root(request):
    """Izolovaný logger — ať test nesahá na globální root logging."""
    logger = logging.getLogger(f"gb-test-{request.node.name}")
    logger.handlers.clear()
    yield logger
    for handler in logger.handlers:
        handler.close()
    logger.handlers.clear()


def test_soubor_se_zalozi_a_zapisuje(tmp_path, monkeypatch, root):
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))

    _add_file_handler(root, logging.Formatter("%(message)s"))
    root.error("noční hypo alarm")

    cil = tmp_path / "logs" / "glucobite.log"
    assert cil.is_file()
    assert "noční hypo alarm" in cil.read_text(encoding="utf-8")


def test_rotace_je_zapnuta_aby_log_nezaplnil_disk(tmp_path, monkeypatch, root):
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("LOG_FILE_MAX_BYTES", "2048")
    monkeypatch.setenv("LOG_FILE_BACKUP_COUNT", "2")

    _add_file_handler(root, logging.Formatter("%(message)s"))

    handler = root.handlers[0]
    assert isinstance(handler, RotatingFileHandler)
    assert handler.maxBytes == 2048
    assert handler.backupCount == 2


def test_nesmyslna_hodnota_v_env_neshodi_start(tmp_path, monkeypatch, root):
    """Překlep v `.env` nesmí shodit backend — spadne se na výchozí hodnotu."""
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("LOG_FILE_MAX_BYTES", "hodne")

    _add_file_handler(root, logging.Formatter("%(message)s"))

    assert root.handlers, "handler se měl přesto postavit"
    assert root.handlers[0].maxBytes == 50 * 1024 * 1024


def test_nezapisovatelny_adresar_NESHODI_logovani(tmp_path, monkeypatch, root, caplog):
    """⛔ Nejdůležitější případ: bind-mount bez práv (poučení z `/app/data`).

    Backend musí naběhnout a logovat na stdout dál. Alarmy jsou důležitější
    než historie logu.
    """
    prekazka = tmp_path / "logs"
    prekazka.write_text("nejsem adresář", encoding="utf-8")  # mkdir tu selže
    monkeypatch.setenv("LOG_DIR", str(prekazka))

    with caplog.at_level(logging.ERROR):
        _add_file_handler(root, logging.Formatter("%(message)s"))  # nesmí vyhodit

    assert root.handlers == [], "při selhání se nesmí přidat rozbitý handler"
    assert any(
        "logging.file_handler_failed" in zaznam.getMessage() for zaznam in caplog.records
    ), "selhání se MUSÍ ozvat (pozitivní detekce), ne proběhnout potichu"


def test_vypnuti_pres_env_nic_nezalozi(tmp_path, monkeypatch, root):
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("LOG_TO_FILE", "false")

    _add_file_handler(root, logging.Formatter("%(message)s"))

    assert root.handlers == []
    assert not (tmp_path / "logs" / "glucobite.log").exists()

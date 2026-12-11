"""SECOPS08 (audit 2026-09-25, V1-H2) — testy ⛔ nesmí sahat na OSTRÉ ``UPLOAD_DIR``.

🔴 Proč: noční brána (`docker/run-k2-gate.sh`, `docker/run-full-gate.sh`) pouští
sadu ⭐ UVNITŘ produkčního kontejneru. ``config.settings.upload_dir`` má výchozí
hodnotu ``/app/data/uploads`` = bind-mount ``../data`` produkce. Testy „smaž
účet" (``DataSubjectService.hard_delete`` → ``_delete_user_files``) vytvoří
v prázdné testovací DB uživatele s nízkým ``id`` (typicky 1 = majitel) a
zavolají ``shutil.rmtree(<upload_dir>/<id>)`` ⇒ ⛔ mohly smazat SKUTEČNÉ fotky
jídel a lékařské dokumenty skutečného člověka se stejným číslem.

⭐ Oprava: ``tests/conftest.py`` nastaví ``UPLOAD_DIR`` na dočasný adresář
⭐ PŘED importem aplikace (natvrdo, ⛔ ne ``setdefault``) a ověří, že
nezačíná ``/app/data``.

Dnes (před opravou) spadne: ``settings.upload_dir == "/app/data/uploads"``.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from config import settings
from models.user import User
from utils.security import hash_password

OSTRA_DATA = "/app/data"


def _pod_tempem(cesta: str) -> bool:
    tmp = Path(tempfile.gettempdir()).resolve()
    try:
        Path(cesta).resolve().relative_to(tmp)
        return True
    except ValueError:
        return False


def test_upload_dir_behem_testu_neukazuje_do_ostrych_dat():
    """⭐ SECOPS08: během testů ``settings.upload_dir`` ⛔ nesmí být ``/app/data…``."""
    assert not settings.upload_dir.startswith(OSTRA_DATA), (
        f"upload_dir={settings.upload_dir!r} ukazuje do OSTRÝCH dat — testy "
        "mazání účtu by mohly smazat skutečné fotky/dokumenty"
    )
    assert _pod_tempem(settings.upload_dir), (
        f"upload_dir={settings.upload_dir!r} není pod {tempfile.gettempdir()!r}"
    )
    # Proměnná prostředí i singleton musí říkat totéž — jinak by modul, který
    # si `Settings()` postaví znovu, dostal jinou (ostrou) cestu.
    assert os.environ.get("UPLOAD_DIR") == settings.upload_dir


@pytest.mark.asyncio
async def test_hard_delete_v_testu_maze_jen_docasny_adresar(db):
    """Sentinel: v dočasném upload_dir vytvořím ``<uid>/x``, zavolám
    ``hard_delete`` a ověřím, že zmizelo ⭐ JEN to dočasné."""
    from services.data_subject_service import DataSubjectService

    # ⛔ Bez tohohle předpokladu by test sám sahal na ostrá data.
    assert not settings.upload_dir.startswith(OSTRA_DATA), (
        "předpoklad testu: upload_dir je izolovaný (jinak by test mazal ostrá data)"
    )

    user = User(
        email="upload-izolace@glucobite.local",
        username="upload_izolace",
        hashed_password=hash_password("TestPassword123!"),
        is_active=True,
    )
    db.add(user)
    await db.flush()
    uid = user.id

    uzivatel = Path(settings.upload_dir) / str(uid)
    uzivatel.mkdir(parents=True, exist_ok=True)
    (uzivatel / "x").write_bytes(b"sentinel")
    # Soused se jiným číslem ⛔ nesmí zmizet.
    soused = Path(settings.upload_dir) / str(uid + 100000)
    soused.mkdir(parents=True, exist_ok=True)
    (soused / "y").write_bytes(b"soused")

    await DataSubjectService(db).hard_delete(user)

    assert not uzivatel.exists(), "hard_delete nesmazal soubory uživatele v tmp"
    assert (soused / "y").exists(), "hard_delete sáhl i na cizí adresář"
    assert _pod_tempem(str(uzivatel))

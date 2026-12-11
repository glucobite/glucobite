"""⭐ U15 (19. 10. 2026) — export dat (GDPR) a DK11: nečitelná složka nebo
soubor se ⛔ nesmí z exportu vynechat POTICHU.

Dnes (do 19. 10. 2026): ``_list_user_files`` / ``_add_user_files`` se ptaly
``os.path.isdir`` / ``os.path.isfile`` a volaly ``os.walk`` bez ``onerror``.
Ty spolknou JAKOUKOLI ``OSError`` (EACCES, I/O chyba) ⇒
  (A) nečitelná podsložka (``medical_docs/``) se přeskočila, manifest mlčel;
  (B) nečitelný soubor (stat selže) se přeskočil, manifest mlčel;
  (C) nečitelný kořen = export „bez souborů", manifest mlčel;
  (D) soubor, který nejde otevřít, shodil celý ZIP export (500).

Po opravě (stejně jako výmaz účtu, ``_stav_cesty``): manifest má
``files_complete: false`` + ``files_unverifiable: [{path, error}]``,
poznámku v ``notes``, počet v souhrnu i v auditu a ERROR
``data.export_files_unverifiable`` v logu. Kompletní export beze změny
(``files_complete: true``, prázdný seznam).

Chyby práv se simulují monkeypatchem (``os.scandir`` / ``os.stat`` /
``open``), aby test platil i pod rootem a na Windows.
"""
from __future__ import annotations

import asyncio
import json
import os
import zipfile
from types import SimpleNamespace

import pytest

import services.data_subject_service as dss

UID = 4343


class _SpionLogu:
    def __init__(self):
        self.errory: list[tuple[str, dict]] = []

    def error(self, udalost, **kw):
        self.errory.append((udalost, kw))

    def exception(self, udalost, **kw):
        self.errory.append((udalost, kw))

    def warning(self, *a, **k):
        return None

    def info(self, *a, **k):
        return None

    def udalosti(self) -> list[str]:
        return [u for u, _ in self.errory]


@pytest.fixture
def up(tmp_path, monkeypatch):
    upload = tmp_path / "uploads"
    (upload / str(UID) / "medical_docs").mkdir(parents=True)
    (upload / str(UID) / "foto.jpg").write_bytes(b"x")
    (upload / str(UID) / "medical_docs" / "zprava.pdf").write_bytes(b"y")
    monkeypatch.setattr(dss.settings, "upload_dir", str(upload))
    # tmp_path mimo upload_dir ⇒ export ZIPu jde do pytest tmp
    monkeypatch.setattr(dss.tempfile, "tempdir", str(tmp_path))
    return upload


@pytest.fixture
def spion(monkeypatch):
    s = _SpionLogu()
    monkeypatch.setattr(dss, "logger", s)
    return s


def _sluzba(audity: list):
    """Služba bez DB: tabulky prázdné, audit se jen zapíše do seznamu."""
    svc = object.__new__(dss.DataSubjectService)

    async def _tabulka_zip(self, zf, entry, uid):
        with zf.open(f"tables/{entry.key}.json", "w") as fp:
            fp.write(b"[]")
        return 0

    async def _tabulka_json(self, fp, entry, uid):
        fp.write(b"[]")
        return 0

    async def _log(self, uid, **kw):
        audity.append(kw)

    svc._write_table_entry = _tabulka_zip.__get__(svc)
    svc._write_table_rows = _tabulka_json.__get__(svc)
    svc._log_export = _log.__get__(svc)
    return svc


def _uzivatel():
    return SimpleNamespace(
        id=UID, email="u15@example.test", username="u15", is_active=True,
        is_admin=False, created_at=None, updated_at=None,
    )


def _export_zip(svc):
    cesta, _jm, souhrn = asyncio.run(svc.export_all_zip(_uzivatel()))
    try:
        with zipfile.ZipFile(cesta) as zf:
            manifest = json.loads(zf.read("manifest.json"))
            jmena = set(zf.namelist())
    finally:
        os.remove(cesta)
    return manifest, jmena, souhrn


def _export_json(svc):
    cesta, _jm, souhrn = asyncio.run(svc.export_all_json(_uzivatel()))
    try:
        with open(cesta, "rb") as fh:
            dok = json.loads(fh.read())
    finally:
        os.remove(cesta)
    return dok["manifest"], souhrn


def _nectena_slozka(monkeypatch, slozka: str):
    """``os.scandir`` pro danou složku ⇒ ``PermissionError`` (os.walk ji tak
    projde přes ``onerror``, nebo ji bez něj tiše přeskočí)."""
    puvodni = os.scandir
    cil = os.path.normcase(os.path.abspath(slozka))

    def _scandir(p=".", *a, **k):
        if os.path.normcase(os.path.abspath(os.fspath(p))) == cil:
            raise PermissionError(13, "Permission denied", os.fspath(p))
        return puvodni(p, *a, **k)

    monkeypatch.setattr(os, "scandir", _scandir)


def _necteny_stat(monkeypatch, cesta: str):
    puvodni = os.stat
    cil = os.path.normcase(os.path.abspath(cesta))

    def _stat(p, *a, **k):
        if isinstance(p, (str, bytes, os.PathLike)) and \
                os.path.normcase(os.path.abspath(os.fspath(p))) == cil:
            raise PermissionError(13, "Permission denied", os.fspath(p))
        return puvodni(p, *a, **k)

    monkeypatch.setattr(os, "stat", _stat)


# ─── kompletní export: beze změny ────────────────────────────────────────────

def test_u15_kompletni_export_hlasi_kompletni_2026_10_19(up, spion):
    audity: list = []
    manifest, jmena, souhrn = _export_zip(_sluzba(audity))
    assert {"files/foto.jpg", "files/medical_docs/zprava.pdf"} <= jmena
    assert manifest["files_complete"] is True
    assert manifest["files_unverifiable"] == []
    assert "POZOR" not in manifest["notes"]
    assert souhrn["files"] == 2 and souhrn["files_unverifiable"] == 0
    assert audity[0]["files_unverifiable"] == 0
    assert "data.export_files_unverifiable" not in spion.udalosti()


# ─── A: nečitelná podsložka ─────────────────────────────────────────────────

def test_u15_zip_necitelna_slozka_neni_ticho_2026_10_19(up, monkeypatch, spion):
    """⭐ DNES SPADNE: ``medical_docs/`` se tiše vynechala, manifest mlčel."""
    _nectena_slozka(monkeypatch, str(up / str(UID) / "medical_docs"))
    audity: list = []
    manifest, jmena, souhrn = _export_zip(_sluzba(audity))
    assert "files/foto.jpg" in jmena  # čitelné se dál exportuje
    assert manifest["files_complete"] is False
    assert manifest["files_unverifiable"] == [
        {"path": "files/medical_docs", "error": "PermissionError"}
    ]
    assert "POZOR" in manifest["notes"]
    assert souhrn["files_unverifiable"] == 1
    assert audity[0]["files_unverifiable"] == 1
    assert "data.export_files_unverifiable" in spion.udalosti()


def test_u15_json_necitelna_slozka_neni_ticho_2026_10_19(up, monkeypatch, spion):
    """⭐ DNES SPADNE: totéž ve formátu JSON (metadata souborů)."""
    _nectena_slozka(monkeypatch, str(up / str(UID) / "medical_docs"))
    manifest, souhrn = _export_json(_sluzba([]))
    assert [f["path"] for f in manifest["files"]] == ["files/foto.jpg"]
    assert manifest["files_complete"] is False
    assert manifest["files_unverifiable"][0]["path"] == "files/medical_docs"
    assert souhrn["files_unverifiable"] == 1


# ─── B: nečitelný soubor (stat) ─────────────────────────────────────────────

def test_u15_neovereny_soubor_neni_ticho_2026_10_19(up, monkeypatch, spion):
    """⭐ DNES SPADNE: ``os.path.isfile`` spolkl ``PermissionError`` ⇒ soubor
    z exportu zmizel bez poznámky."""
    _necteny_stat(monkeypatch, str(up / str(UID) / "foto.jpg"))
    manifest, jmena, _s = _export_zip(_sluzba([]))
    assert "files/foto.jpg" not in jmena
    assert "files/medical_docs/zprava.pdf" in jmena
    assert manifest["files_unverifiable"] == [
        {"path": "files/foto.jpg", "error": "PermissionError"}
    ]


# ─── C: nečitelný kořen ─────────────────────────────────────────────────────

def test_u15_neovereny_koren_neni_prazdny_export_2026_10_19(up, monkeypatch, spion):
    """⭐ DNES SPADNE: ``os.path.isdir`` vrátil False ⇒ „žádné soubory"."""
    _necteny_stat(monkeypatch, str(up / str(UID)))
    manifest, souhrn = _export_json(_sluzba([]))
    assert manifest["files"] == []
    assert manifest["files_complete"] is False
    assert manifest["files_unverifiable"] == [
        {"path": "files/", "error": "PermissionError"}
    ]
    assert souhrn["files_unverifiable"] == 1


def test_u15_chybejici_adresar_je_kompletni_2026_10_19(tmp_path, monkeypatch, spion):
    """Uživatel bez fotek (adresář neexistuje) ⇒ kompletní, nic neověřeného."""
    monkeypatch.setattr(dss.settings, "upload_dir", str(tmp_path / "nic"))
    manifest, _s = _export_json(_sluzba([]))
    assert manifest["files"] == [] and manifest["files_complete"] is True


# ─── D: soubor nejde otevřít ────────────────────────────────────────────────

def test_u15_neotevritelny_soubor_neshodi_export_2026_10_19(up, monkeypatch, spion):
    """⭐ DNES SPADNE: ``open`` s ``PermissionError`` shodil celý ZIP export.
    Po opravě: ostatní soubory se exportují, nečitelný je v manifestu."""
    puvodni_open = open
    cil = os.path.normcase(str(up / str(UID) / "medical_docs" / "zprava.pdf"))

    def _open(p, *a, **k):
        if os.path.normcase(os.fspath(p)) == cil:
            raise PermissionError(13, "Permission denied", os.fspath(p))
        return puvodni_open(p, *a, **k)

    monkeypatch.setattr(dss, "open", _open, raising=False)
    manifest, jmena, souhrn = _export_zip(_sluzba([]))
    assert "files/foto.jpg" in jmena
    assert manifest["files_unverifiable"] == [
        {"path": "files/medical_docs/zprava.pdf", "error": "PermissionError"}
    ]
    assert souhrn["files"] == 1 and souhrn["files_unverifiable"] == 1

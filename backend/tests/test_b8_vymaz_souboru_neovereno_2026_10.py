"""⭐ B8-SOUBORY (vlna B8, nález 3 / SO29-NEW-01) — výmaz souborů účtu:
„nevím, jestli tam jsou" ⛔ není „smazáno" (DK11).

Dnes (do 1. 10. 2026): ``_presun_do_kose`` / ``_smaz_strom`` / ``uklid_kose``
se ptaly ``os.path.isdir`` / ``os.path.lexists``. Ty spolknou JAKOUKOLI
``OSError`` ze ``stat`` (EACCES, I/O chyba) a vrátí ``False`` ⇒
  (A) smazání účtu hlásilo ``files_cleanup_pending: 0`` a nic nenaplánovalo,
      přestože fotky a lékařské dokumenty dál ležely na disku;
  (B) úklid koše smazal značku ``.odlozeno`` jako vyřízenou, soubory zůstaly;
  (D) nečitelný kořen koše = tichý návrat jako „prázdný koš".

Po opravě: ``_stav_cesty`` (``os.stat`` / ``os.lstat``): neexistuje ⇒ ``"ne"``,
jiná chyba ⇒ ``"nevim"`` + ERROR. ⛔ Nesmaže se nic navíc — jen se poctivě
hlásí „čeká".

Rozhodnutí O-B8-5 B: jen výmaz; export dat (``_list_user_files`` /
``_add_user_files``) beze změny ⇒ BACKLOG.

Chyby práv se simulují monkeypatchem ``os.stat`` / ``os.lstat``
(``PermissionError`` jen pro cílovou cestu), aby test platil i pod rootem
(brána běží v kontejneru). Varianta se skutečným ``chmod`` (EACCES) se
ověřila jednorázově v sandboxu bez rootu — viz záznam B8-BACKEND.md.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import services.data_subject_service as dss

UID = 4242
UTC = timezone.utc


class _SpionLogu:
    def __init__(self):
        self.errory: list[tuple[str, dict]] = []
        self.varovani: list[tuple[str, dict]] = []

    def error(self, udalost, **kw):
        self.errory.append((udalost, kw))

    def exception(self, udalost, **kw):
        self.errory.append((udalost, kw))

    def warning(self, udalost, **kw):
        self.varovani.append((udalost, kw))

    def info(self, *a, **k):
        return None

    def udalosti(self) -> list[str]:
        return [u for u, _ in self.errory]


class _FakeRes:
    def scalars(self):
        return self

    def all(self):
        return []  # žádný živý účet


class _FakeDB:
    async def execute(self, *_a, **_k):
        return _FakeRes()


def _nepristupne(monkeypatch, *cesty: str, stat: bool = True, lstat: bool = True):
    """``os.stat`` / ``os.lstat`` pro dané cesty ⇒ ``PermissionError`` (EACCES)."""
    cil = {os.fspath(c) for c in cesty}
    if stat:
        puvodni_stat = os.stat

        def _stat(p, *a, **k):
            if isinstance(p, (str, bytes, os.PathLike)) and os.fspath(p) in cil:
                raise PermissionError(13, "Permission denied", os.fspath(p))
            return puvodni_stat(p, *a, **k)

        monkeypatch.setattr(os, "stat", _stat)
    if lstat:
        puvodni_lstat = os.lstat

        def _lstat(p, *a, **k):
            if isinstance(p, (str, bytes, os.PathLike)) and os.fspath(p) in cil:
                raise PermissionError(13, "Permission denied", os.fspath(p))
            return puvodni_lstat(p, *a, **k)

        monkeypatch.setattr(os, "lstat", _lstat)


@pytest.fixture
def up(tmp_path, monkeypatch):
    upload = tmp_path / "uploads"
    (upload / str(UID) / "medical_docs").mkdir(parents=True)
    (upload / str(UID) / "foto.jpg").write_bytes(b"x")
    (upload / str(UID) / "medical_docs" / "zprava.pdf").write_bytes(b"y")
    monkeypatch.setattr(dss.settings, "upload_dir", str(upload))
    return upload


def _souboru(upload) -> int:
    return sum(len(f) for _, _, f in os.walk(upload / str(UID)))


@pytest.fixture
def spion(monkeypatch):
    s = _SpionLogu()
    monkeypatch.setattr(dss, "logger", s)
    return s


# ─── A: kroky 4 + 8 smazání účtu ─────────────────────────────────────────────

def test_a_presun_do_kose_pri_neoverene_ceste_vyhodi(up, monkeypatch, spion):
    """⭐ DNES SPADNE: ``_presun_do_kose`` vrátil ``None`` („nebylo co") ⇒
    volající nepřešel do větve ``mazat_po_commitu``. Po opravě propadne
    původní ``PermissionError``."""
    d = os.path.join(str(up), str(UID))
    _nepristupne(monkeypatch, d)
    with pytest.raises(PermissionError):
        dss._presun_do_kose(UID)
    assert "account.files_path_unverifiable" in spion.udalosti()
    monkeypatch.undo()
    assert _souboru(up) == 2  # ⛔ nic se nesmazalo ani nepřesunulo


def test_a_smaz_strom_neovereny_koren_neni_hotovo(up, monkeypatch, spion):
    """⭐ DNES SPADNE: ``_smaz_strom`` vrátil ``(0, 0)`` = „nic nezbylo"."""
    d = os.path.join(str(up), str(UID))
    _nepristupne(monkeypatch, d)
    smazano, zbylo = dss._smaz_strom(d)
    assert smazano == 0 and zbylo >= 1
    monkeypatch.undo()
    assert _souboru(up) == 2


def test_a_kroky_4_a_8_poskladane_jako_delete_account(up, monkeypatch, spion):
    """Kroky 4 + 8 přesně podle ``hard_delete``: dnes ``kos=None, pending=0``
    a žádné plánování; po opravě ``pending >= 1`` a větev plánování."""
    d = os.path.join(str(up), str(UID))
    _nepristupne(monkeypatch, d)
    kos = None
    mazat_po_commitu = None
    try:
        kos = dss._presun_do_kose(UID)
    except OSError:
        mazat_po_commitu = dss._user_upload_dir(UID)
    _deleted, pending = dss._smaz_strom(kos or mazat_po_commitu or "")
    assert kos is None and mazat_po_commitu == d
    assert pending >= 1
    assert bool(pending and kos is None and mazat_po_commitu)


@pytest.mark.db
async def test_a2_cele_smazani_uctu_hlasi_ceka_a_planuje(db, monkeypatch, tmp_path):
    """⭐ DNES SPADNE (``files_cleanup_pending: 0``, ``scheduled: None``):
    celé ``hard_delete`` nad DB, adresář uživatele nejde ověřit (EACCES)."""
    from config import settings
    from models.user import User
    from services import erasure_ledger
    from utils.security import hash_password

    monkeypatch.setattr(erasure_ledger, "cesta_deniku", lambda: tmp_path / "denik.jsonl")
    u = User(email=f"b8_soubory_{uuid.uuid4().hex[:8]}@glucobite.local",
             username=f"b8_soubory_{uuid.uuid4().hex[:8]}",
             hashed_password=hash_password("B8Test123!"), is_active=True)
    db.add(u)
    await db.flush()
    uid = u.id
    zaklad = os.path.join(settings.upload_dir, str(uid))
    os.makedirs(os.path.join(zaklad, "medical_docs"), exist_ok=True)
    for c in (os.path.join(zaklad, "foto.webp"),
              os.path.join(zaklad, "medical_docs", "z.bin")):
        Path(c).write_bytes(b"data")
    kos = os.path.join(settings.upload_dir, ".trash")
    spion = _SpionLogu()
    monkeypatch.setattr(dss, "logger", spion)
    _nepristupne(monkeypatch, zaklad)
    try:
        vysledek = await dss.DataSubjectService(db).hard_delete(u)
        assert vysledek["files_cleanup_pending"] >= 1
        assert vysledek["files_cleanup_scheduled"] in {"deferred_marker", "unscheduled"}
        assert "account.files_path_unverifiable" in spion.udalosti()
        assert "account.files_cleanup_pending" in spion.udalosti()
        monkeypatch.undo()
        # ⛔ nic se nesmazalo navíc — soubory leží, čekají na úklid
        assert os.path.exists(os.path.join(zaklad, "foto.webp"))
        if vysledek["files_cleanup_scheduled"] == "deferred_marker":
            znacky = [n for n in os.listdir(kos)
                      if n.startswith(f"{uid}-") and n.endswith(".odlozeno")]
            assert len(znacky) == 1
    finally:
        monkeypatch.undo()
        shutil.rmtree(zaklad, ignore_errors=True)
        if os.path.isdir(kos):
            for n in os.listdir(kos):
                if n.startswith(f"{uid}-"):
                    p = os.path.join(kos, n)
                    if os.path.isdir(p):
                        shutil.rmtree(p, ignore_errors=True)
                    else:
                        os.remove(p)


# ─── B: značka odloženého mazání ─────────────────────────────────────────────

def _znacka(up, stari=timedelta(days=2)):
    trash = up / ".trash"
    trash.mkdir(exist_ok=True)
    razitko = (datetime.now(UTC) - stari).strftime("%Y%m%dT%H%M%S%f")
    marker = trash / f"{UID}-{razitko}.odlozeno"
    marker.write_text("")
    return marker


def test_b_znacka_zustane_kdyz_lstat_selze(up, monkeypatch, spion):
    """⭐ DNES SPADNE (``znacky_vyrizeno=1``, značka smazána): značka starší
    24 h, účet neexistuje, ``lstat`` původního adresáře ⇒ ``PermissionError``.
    Po opravě: značka zůstane (``znacky_ponechano=1``)."""
    marker = _znacka(up)
    _nepristupne(monkeypatch, os.path.join(str(up), str(UID)), stat=False)
    out = asyncio.run(dss.uklid_kose(_FakeDB()))
    assert out["znacky_ponechano"] == 1
    assert out["znacky_vyrizeno"] == 0
    assert marker.exists()
    assert "account.files_cleanup_pending" in spion.udalosti()


def test_b2_znacka_zustane_kdyz_selze_stat_i_lstat(up, monkeypatch, spion):
    """Úplné EACCES (stat i lstat): nic se nesmaže, značka zůstane."""
    marker = _znacka(up)
    _nepristupne(monkeypatch, os.path.join(str(up), str(UID)))
    out = asyncio.run(dss.uklid_kose(_FakeDB()))
    assert out["znacky_ponechano"] == 1 and out["znacky_vyrizeno"] == 0
    assert out["zbylo"] >= 1
    assert marker.exists()
    monkeypatch.undo()
    assert _souboru(up) == 2


def test_b_kontrola_citelna_znacka_se_vyridi(up, spion):
    """Pozitivní kontrola: bez poruchy úklid soubory smaže a značku vyřídí."""
    marker = _znacka(up)
    out = asyncio.run(dss.uklid_kose(_FakeDB()))
    assert out["znacky_vyrizeno"] == 1 and out["smazano"] == 2
    assert not marker.exists()
    assert not (up / str(UID)).exists()


# ─── C: adresář opravdu chybí (beze změny) ──────────────────────────────────

def test_c_kontrola_skutecne_chybejici_adresar(up):
    shutil.rmtree(up / str(UID))
    assert dss._presun_do_kose(UID) is None
    assert dss._smaz_strom("") == (0, 0)
    assert dss._smaz_strom(str(up / str(UID))) == (0, 0)


# ─── D: nečitelný kořen koše ─────────────────────────────────────────────────

def test_d_necitelny_koren_kose_neni_prazdny_kos(up, monkeypatch, spion):
    """⭐ DNES SPADNE (tichý ``return``): ``kos_neoveren = 1`` + ERROR."""
    marker = _znacka(up)
    _nepristupne(monkeypatch, str(up / ".trash"))
    out = asyncio.run(dss.uklid_kose(_FakeDB()))
    assert out["kos_neoveren"] == 1
    assert "account.trash_unverifiable" in spion.udalosti()
    assert out["smazano"] == 0
    monkeypatch.undo()
    assert marker.exists() and _souboru(up) == 2


def test_d2_koren_kose_nejde_vypsat(up, monkeypatch, spion):
    """``stat`` projde, ``listdir`` selže ⇒ taky ``kos_neoveren = 1``."""
    _znacka(up)
    trash = str(up / ".trash")
    puvodni = os.listdir

    def _listdir(p=".", *a, **k):
        if os.fspath(p) == trash:
            raise PermissionError(13, "Permission denied", trash)
        return puvodni(p, *a, **k)

    monkeypatch.setattr(os, "listdir", _listdir)
    out = asyncio.run(dss.uklid_kose(_FakeDB()))
    assert out["kos_neoveren"] == 1
    assert "account.trash_unverifiable" in spion.udalosti()


def test_d_kontrola_chybejici_kos_je_prazdny(up, spion):
    out = asyncio.run(dss.uklid_kose(_FakeDB()))
    assert out["kos_neoveren"] == 0 and out["smazano"] == 0
    assert spion.errory == []


# ─── _stav_cesty ─────────────────────────────────────────────────────────────

def test_stav_cesty(tmp_path, monkeypatch, spion):
    soubor = tmp_path / "f.txt"
    soubor.write_text("x")
    assert dss._stav_cesty(str(tmp_path), adresar=True) == "ano"
    assert dss._stav_cesty(str(soubor), adresar=False) == "ano"
    assert dss._stav_cesty(str(soubor), adresar=True) == "ne"   # není adresář (jako isdir)
    assert dss._stav_cesty(str(tmp_path / "nic"), adresar=True) == "ne"
    assert dss._stav_cesty(str(soubor / "pod"), adresar=True) == "ne"  # NotADirectoryError
    assert dss._stav_cesty("", adresar=True) == "ne"
    assert spion.errory == []
    _nepristupne(monkeypatch, str(tmp_path))
    assert dss._stav_cesty(str(tmp_path), adresar=True) == "nevim"
    assert dss._stav_cesty(str(tmp_path), adresar=False) == "nevim"
    assert spion.udalosti().count("account.files_path_unverifiable") == 2
    # ⛔ log nenese text chyby, jen typ
    assert all(kw.get("error") == "PermissionError" for _, kw in spion.errory)

"""V5-OPRAVY — logické nálezy z nezávislé revize vlny V5 (``V5-REVIZE.md``).

* **L1** 🔴 — ``hard_delete``: výjimka v DELETE (krok 5/6) PŘED commitem
  nechala fotky a dokumenty ŽIVÉHO účtu v koši (``try`` hlídal jen commit)
  ⇒ týdenní úklid by je nevratně smazal (DK11).
* **L2** 🟠 — ``uklid_kose``: mazal celý koš, i položky účtu, který žije
  (vrácení z koše selhalo / souběh se smazáním). Teď jen účty, které už
  v ``users`` nejsou, a jen položky starší než 24 h.

⭐ Každý test tady dnes (před opravou) spadne — kromě výslovně označených
regresních pojistek.
"""
from __future__ import annotations

import os
import shutil
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.sql.dml import Delete

from config import settings
from models.user import User
from utils.security import hash_password


# ── pomocníci ────────────────────────────────────────────────────────────────

async def _user(db, jmeno: str) -> User:
    u = User(
        email=f"{jmeno}@glucobite.local",
        username=jmeno,
        hashed_password=hash_password("V5Opravy123!"),
        is_active=True,
    )
    db.add(u)
    await db.flush()
    return u


def _nasad_soubory(uid: int) -> list[str]:
    zaklad = os.path.join(settings.upload_dir, str(uid))
    os.makedirs(os.path.join(zaklad, "medical_docs"), exist_ok=True)
    cesty = [
        os.path.join(zaklad, "foto.webp"),
        os.path.join(zaklad, "medical_docs", "zprava.bin"),
    ]
    for c in cesty:
        with open(c, "wb") as fh:
            fh.write(b"data")
    return cesty


def _kos() -> str:
    return os.path.join(settings.upload_dir, ".trash")


def _polozky_kose(uid: int) -> list[str]:
    k = _kos()
    if not os.path.isdir(k):
        return []
    return [n for n in os.listdir(k) if n.startswith(f"{uid}-")]


class _SpionLogu:
    """Zaznamená volání ``logger.error`` (a propustí ostatní úrovně)."""

    def __init__(self):
        self.errory: list[tuple[str, dict]] = []

    def error(self, udalost, **kw):
        self.errory.append((udalost, kw))

    def warning(self, *a, **k):
        return None

    def info(self, *a, **k):
        return None

    def exception(self, udalost, **kw):
        self.errory.append((udalost, kw))


@pytest.fixture
def denik(monkeypatch, tmp_path):
    """Deník odvolání do dočasného souboru (⛔ nikdy ne sdílená cesta)."""
    from services import erasure_ledger

    cesta = tmp_path / "erasure_ledger.jsonl"
    monkeypatch.setattr(erasure_ledger, "cesta_deniku", lambda: cesta)
    return cesta


# ═════════════════════════════════════════════════════════════════════════════
# L1 — selhání DELETE před commitem ⇒ soubory zpátky, účet žije
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_l1_delete_v_kroku_5_spadne_soubory_zpet_ucet_existuje(db, monkeypatch, denik):
    """Modelová situace: pacient klikne „Smazat účet“, DELETE první tabulky
    spadne (FK nové tabulky / deadlock). Transakce se vrátí, účet žije — a
    jeho fotky i lékařská zpráva musí ležet zpátky na svém místě, ⛔ ne v koši,
    který by nedělní úklid smazal."""
    from services import data_subject_service
    from services.data_subject_service import DataSubjectService

    u = await _user(db, "v5o_l1_delete_spadne")
    uid = u.id
    # Účet „existoval už předtím“ (commit do SAVEPOINTu fixture) ⇒ rollback
    # v hard_delete ho nesmí vzít s sebou a test pozná, že účet žije.
    await db.commit()
    cesty = _nasad_soubory(uid)
    spion = _SpionLogu()
    monkeypatch.setattr(data_subject_service, "logger", spion)

    svc = DataSubjectService(db)
    puvodni_execute = db.execute

    async def _execute(stmt, *a, **k):
        if isinstance(stmt, Delete):
            raise RuntimeError("FK violation v kroku 5")
        return await puvodni_execute(stmt, *a, **k)

    monkeypatch.setattr(db, "execute", _execute)
    try:
        with pytest.raises(RuntimeError):
            await svc.hard_delete(u)
    finally:
        monkeypatch.setattr(db, "execute", puvodni_execute)

    try:
        for c in cesty:
            assert os.path.exists(c), f"soubor živého účtu zůstal v koši / zmizel: {c}"
        assert _polozky_kose(uid) == [], "v koši zůstala položka účtu, který se nesmazal"
        # účet v DB existuje (DELETE neproběhl, transakce vrácena)
        nalezeno = (await db.execute(select(User.id).where(User.id == uid))).scalar_one_or_none()
        assert nalezeno == uid, "účet po neúspěšném smazání v DB chybí"
        # nahlas (DK11) — a do deníku odvolání nic (smazání neproběhlo)
        assert any(ev == "account.delete_failed_rolled_back" for ev, _ in spion.errory), spion.errory
        assert not denik.exists() or denik.read_text(encoding="utf-8").strip() == ""
    finally:
        shutil.rmtree(os.path.join(settings.upload_dir, str(uid)), ignore_errors=True)
        for n in _polozky_kose(uid):
            shutil.rmtree(os.path.join(_kos(), n), ignore_errors=True)


@pytest.mark.asyncio
async def test_l1_delete_users_v_kroku_6_spadne_soubory_zpet(db, monkeypatch, denik):
    """Totéž pro krok 6 (DELETE users) — registry prošly, users ne."""
    from services.data_subject_service import DataSubjectService

    u = await _user(db, "v5o_l1_users_spadne")
    uid = u.id
    cesty = _nasad_soubory(uid)
    svc = DataSubjectService(db)
    puvodni_execute = db.execute

    async def _execute(stmt, *a, **k):
        if isinstance(stmt, Delete) and getattr(stmt.table, "name", "") == "users":
            raise RuntimeError("deadlock na users")
        return await puvodni_execute(stmt, *a, **k)

    monkeypatch.setattr(db, "execute", _execute)
    try:
        with pytest.raises(RuntimeError):
            await svc.hard_delete(u)
    finally:
        monkeypatch.setattr(db, "execute", puvodni_execute)
    try:
        for c in cesty:
            assert os.path.exists(c), f"soubor zůstal v koši: {c}"
        assert _polozky_kose(uid) == []
    finally:
        shutil.rmtree(os.path.join(settings.upload_dir, str(uid)), ignore_errors=True)
        for n in _polozky_kose(uid):
            shutil.rmtree(os.path.join(_kos(), n), ignore_errors=True)


# ═════════════════════════════════════════════════════════════════════════════
# L2 — úklid koše nikdy nesmaže koš živého účtu
# ═════════════════════════════════════════════════════════════════════════════

def _polozka(uid: int, kdy: datetime) -> str:
    nazev = f"{uid}-{kdy.strftime('%Y%m%dT%H%M%S%f')}"
    cesta = os.path.join(_kos(), nazev)
    os.makedirs(cesta, exist_ok=True)
    with open(os.path.join(cesta, "foto.webp"), "wb") as fh:
        fh.write(b"data")
    return cesta


@pytest.mark.asyncio
async def test_l2_uklid_kose_nesmaze_kos_ziveho_uctu(db, monkeypatch):
    """Modelová situace: smazání účtu pacienta A selhalo a vrácení souborů
    z koše taky (mezitím vznikl nový adresář). A dál žije. Nedělní úklid
    ⛔ nesmí jeho fotky smazat — nechá je a řekne to nahlas (ERROR)."""
    from services import data_subject_service

    u = await _user(db, "v5o_l2_zivy")
    stara = datetime.now(timezone.utc) - timedelta(days=3)
    cesta = _polozka(u.id, stara)
    spion = _SpionLogu()
    monkeypatch.setattr(data_subject_service, "logger", spion)
    try:
        vysledek = await data_subject_service.uklid_kose(db)
        assert os.path.exists(os.path.join(cesta, "foto.webp")), "úklid smazal koš ŽIVÉHO účtu"
        assert vysledek["ponechano_zivy_ucet"] == 1
        assert any(ev == "account.trash_of_live_account_kept" for ev, _ in spion.errory)
    finally:
        shutil.rmtree(cesta, ignore_errors=True)


@pytest.mark.asyncio
async def test_l2_uklid_kose_nesmaze_cerstvou_polozku(db):
    """Položka mladší než 24 h (smazání může ještě běžet / obnova DB) zůstane,
    i když účet v ``users`` není."""
    from services import data_subject_service

    cesta = _polozka(999_991, datetime.now(timezone.utc) - timedelta(minutes=5))
    try:
        vysledek = await data_subject_service.uklid_kose(db)
        assert os.path.exists(os.path.join(cesta, "foto.webp")), "úklid smazal čerstvou položku"
        assert vysledek["ponechano_cerstve"] >= 1
    finally:
        shutil.rmtree(cesta, ignore_errors=True)


@pytest.mark.asyncio
async def test_l2_uklid_kose_smaze_starou_polozku_smazaneho_uctu(db):
    """Regresní pojistka: koš opravdu smazaného účtu (uid v ``users`` není,
    položka starší než 24 h) se dočistí."""
    from services import data_subject_service

    cesta = _polozka(999_992, datetime.now(timezone.utc) - timedelta(days=2))
    try:
        vysledek = await data_subject_service.uklid_kose(db)
        assert not os.path.exists(cesta), "koš smazaného účtu zůstal"
        assert vysledek["smazano"] >= 1
    finally:
        shutil.rmtree(cesta, ignore_errors=True)


@pytest.mark.asyncio
async def test_l2_uklid_kose_bez_db_nesmaze_nic(monkeypatch):
    """DB nedostupná ⇒ nevíme, kdo žije ⇒ ⛔ nesmazat nic (výjimka propadne,
    ``cleanup_erasure_leftovers`` ji zaloguje)."""
    from services import data_subject_service

    class _RozbitaDb:
        async def execute(self, *a, **k):
            raise RuntimeError("db pryč")

    cesta = _polozka(999_993, datetime.now(timezone.utc) - timedelta(days=2))
    try:
        with pytest.raises(RuntimeError):
            await data_subject_service.uklid_kose(_RozbitaDb())
        assert os.path.exists(os.path.join(cesta, "foto.webp"))
    finally:
        shutil.rmtree(cesta, ignore_errors=True)

"""JSON export dat (GDPR) streamuje řádky na disk — nedrží historii v paměti.

PROČ TENHLE SOUBOR EXISTUJE (backlog 21. 9. 2026)
-------------------------------------------------
``DataSubjectService.export_all_json`` dřív nasbíral VŠECHNY řádky všech
tabulek do jednoho dictu a ten celý serializoval do ``bytes``. ZIP varianta
streamovala, JSON ne. U dlouhé CGM historie (Dexcom = 288 řádků/den, za rok
100k+) to na 1-worker backendu znamenalo stovky MB naráz — a ten samý proces
hlídá hypoglykémie. Teď jde JSON stejnou cestou jako ZIP: řádky po dávkách
do dočasného souboru, ``FileResponse`` ho odstreamuje, ``BackgroundTask``
smaže.

Co se tu hlídá:
  1. Tvar dokumentu zůstal: ``manifest`` / ``account`` / ``tables`` a počty
     v manifestu sedí na skutečné řádky.
  2. Řádky jdou na disk PRŮBĚŽNĚ — v půlce streamu už první řádek v souboru
     JE. (Se starou implementací by na disku nebylo nic.)
  3. Paměťová špička exportu neroste s počtem řádků (tracemalloc).
  4. Endpoint: 200, ``attachment; filename=….json``, validní JSON, a dočasný
     soubor po odeslání zmizí.

🪤 Kontrolní výjimky dědí z ``BaseException`` — kdyby je někdo v kódu
zabalil do fail-open ``except Exception``, test by tiše prošel.
"""
from __future__ import annotations

import glob
import json
import os
import tempfile
import tracemalloc
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

from models.glucose_reading import GlucoseReading
from models.user import User
from services import data_subject_service as dss
from services.data_subject_service import DataSubjectService
from utils.security import hash_password

pytestmark = pytest.mark.db

_PW = "ExportStream123!"


@pytest_asyncio.fixture
async def exporter(db) -> User:
    u = User(email="export_stream@glucobite.local", username="export_stream",
             hashed_password=hash_password(_PW), is_active=True, is_admin=False)
    db.add(u)
    await db.flush()
    return u


async def _seed_cgm(db, uid: int, n: int) -> None:
    t0 = datetime.now(timezone.utc) - timedelta(minutes=5 * n)
    db.add_all([
        GlucoseReading(user_id=uid, value=5.0 + (i % 40) / 10, timestamp=t0 + timedelta(minutes=5 * i),
                       source="dexcom", idempotency_key=str(uuid.uuid4()),
                       is_calibration=False, is_deleted=False)
        for i in range(n)
    ])
    await db.flush()


def _tmp_exports(uid: int) -> list[str]:
    return glob.glob(os.path.join(tempfile.gettempdir(), f"glucobite_export_{uid}_*.json"))


# ── 1) tvar dokumentu a počty ───────────────────────────────────────────────

async def test_dokument_ma_manifest_account_tables_a_pocty_sedi(db, exporter):
    await _seed_cgm(db, exporter.id, 37)
    path, filename, summary = await DataSubjectService(db).export_all_json(exporter)
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))   # musí být validní JSON
    finally:
        os.remove(path)

    assert filename.startswith(f"glucobite_data_{exporter.id}_") and filename.endswith(".json")
    assert set(doc) == {"manifest", "account", "tables"}
    assert doc["account"]["email"] == exporter.email
    assert "hashed_password" not in doc["account"]
    assert doc["manifest"]["user_id"] == exporter.id
    assert doc["manifest"]["format"] == "json"
    assert len(doc["tables"]["glucose_readings"]) == 37
    by_key = {t["key"]: t["count"] for t in doc["manifest"]["tables"]}
    assert by_key["glucose_readings"] == 37
    assert summary["counts"]["glucose_readings"] == 37
    # každá exportovaná tabulka je v dokumentu (i prázdná = [])
    for entry in dss.OWNED_TABLES:
        if entry.include_in_export:
            assert entry.key in doc["tables"], f"tabulka {entry.key} v exportu chybí"
            assert isinstance(doc["tables"][entry.key], list)


# ── 2) řádky jdou na disk průběžně ──────────────────────────────────────────

class _NotStreaming(BaseException):
    """⛔ BaseException — musí projít i přes případný fail-open ``except``."""


async def test_radky_se_zapisuji_na_disk_prubezne_ne_az_na_konci(db, exporter, monkeypatch):
    """Uprostřed streamu tabulky glucose_readings už MUSÍ být první řádek
    v dočasném souboru. Stará implementace (``[row async for …]``) by v tu
    chvíli neměla na disku nic.

    🪤 Soubor je bufferovaný (8 KB ≈ 25 řádků), proto se kontroluje až u
    150. řádku z 200 — do té doby buffer několikrát protekl na disk."""
    await _seed_cgm(db, exporter.id, 200)
    uid = exporter.id
    original = DataSubjectService._stream_rows
    seen_on_disk: dict = {}

    async def _spy(self, entry, user_id):
        n = 0
        async for row in original(self, entry, user_id):
            n += 1
            if entry.key == "glucose_readings" and n == 150:
                files = _tmp_exports(uid)
                if not files:
                    raise _NotStreaming("uprostřed streamu neexistuje dočasný soubor")
                seen_on_disk["bytes"] = Path(files[0]).read_bytes()
            yield row

    monkeypatch.setattr(DataSubjectService, "_stream_rows", _spy)
    path, _fn, _s = await DataSubjectService(db).export_all_json(exporter)
    os.remove(path)

    assert "bytes" in seen_on_disk, "špion se nedostal ke 150. řádku glucose_readings"
    partial = seen_on_disk["bytes"].decode("utf-8", errors="ignore")
    assert '"glucose_readings": [' in partial, "tabulka se na disk začala psát až na konci"
    assert partial.count('"idempotency_key"') >= 2, "první řádky nebyly na disku dřív než poslední"


# ── 3) paměť neroste s počtem řádků ─────────────────────────────────────────

async def test_pametova_spicka_exportu_neroste_s_poctem_radku(db, exporter):
    """tracemalloc: export 6 000 řádků nesmí mít špičku o řád vyšší než export
    600 řádků. Stará implementace držela všech N řádků jako dicty + celý
    JSON text (lineárně s N); streamovaná drží jen jednu dávku."""
    svc = DataSubjectService(db)

    async def _peak(n_rows: int) -> int:
        await _seed_cgm(db, exporter.id, n_rows)
        tracemalloc.start()
        try:
            path, _fn, _s = await svc.export_all_json(exporter)
            _cur, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        os.remove(path)
        return peak

    small = await _peak(600)
    # od teď je v DB 600 + 6 000 řádků → druhý export je 11× větší
    large = await _peak(6000)
    assert large < small * 4, (
        f"paměťová špička roste s počtem řádků: 600 řádků → {small/1e6:.1f} MB, "
        f"6 600 řádků → {large/1e6:.1f} MB (export už zase drží všechno v paměti?)"
    )


# ── 4) endpoint ─────────────────────────────────────────────────────────────

async def test_endpoint_streamuje_soubor_a_po_odeslani_ho_smaze(client, db, exporter):
    await _seed_cgm(db, exporter.id, 12)
    r = await client.post("/api/v1/auth/login", json={"email": exporter.email, "password": _PW})
    assert r.status_code == 200, r.text
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    before = set(_tmp_exports(exporter.id))     # cizí/staré soubory nás nezajímají
    resp = await client.get("/api/v1/data/export?format=json", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("application/json")
    cd = resp.headers["content-disposition"]
    assert "attachment" in cd and f'glucobite_data_{exporter.id}_' in cd and ".json" in cd
    doc = json.loads(resp.text)
    assert doc["manifest"]["user_id"] == exporter.id
    assert len(doc["tables"]["glucose_readings"]) == 12
    # BackgroundTask úklid: po odeslání nesmí v tempu zůstat export tohoto uživatele
    leftover = set(_tmp_exports(exporter.id)) - before
    assert leftover == set(), f"dočasný JSON export zůstal na disku: {leftover}"

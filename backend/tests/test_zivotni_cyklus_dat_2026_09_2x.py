"""V5-B — životní cyklus dat (audit 2026-09-23, vlna V5).

Nálezy, které tenhle soubor drží:

* **SECOPS01** — deaktivovaný účet: server mu dál stahoval Dexcom / Libre
  (výběr v ``tasks/dexcom_sync.py`` a ``tasks/libre_sync.py`` nekoukal na
  ``users.is_active``). ⛔ Nezaměňovat s chybějícím souhlasem: aktivní účet
  bez řádku souhlasu se sbírá dál (alarmová politika, ``consent_pro_ulohy``).
* **SECOPS03** — smazání účtu: soubory (fotky, lékařské dokumenty) se mazaly
  PŘED commitem ⇒ při selhání commitu byly pryč a účet zůstal; a počet
  „smazaných“ se počítal předem ⇒ appka hlásila smazáno, i když mazání selhalo.
* **SECOPS05 / INT08** — výmaz de-id artefaktu: při ``OSError`` se stejně
  zapsalo ``deleted_at`` ⇒ soubor zůstal a nikdo se už o výmaz nepokusil.
* **SECOPS06** (rozhodnutí Q23 A) — deník odvolání mimo DB
  (``services/erasure_ledger.py``) + přehrání po obnově zálohy
  (``scripts/prehraj_denik_odvolani.py``). ⛔ Žádná blokace ``restore.sh``.
* **P10** (PREDAT, V1-G1) — Libre: „člověk ze seznamu LLU zmizel“ má vlastní
  hlasitou událost hned, ⛔ ne obecné ``libre.ingest_stale`` po 20 min.
* **V4-8** (PREDAT) — model účtenky zásob patří do ``models/`` a do registru
  ``OWNED_TABLES`` (export podle čl. 20 GDPR).

⭐ Každý test tady dnes (před opravou) spadne — kromě výslovně označených
regresních pojistek.
"""
from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select

from config import settings
from models.dexcom_connection import DexcomConnection
from models.libre_connection import LibreConnection
from models.training_suppression import TrainingSuppression
from models.user import User
from models.user_consent import UserConsent
from models.user_supplies import UserSupply
from utils.pseudonym import pseudonymous_subject_id
from utils.security import hash_password


# ── pomocníci ────────────────────────────────────────────────────────────────

async def _user(db, jmeno: str, *, created_at: datetime | None = None) -> User:
    u = User(
        email=f"{jmeno}@glucobite.local",
        username=jmeno,
        hashed_password=hash_password("ZivotniCyklus123!"),
        is_active=True,
    )
    if created_at is not None:
        u.created_at = created_at
    db.add(u)
    await db.flush()
    return u


class _SessionShim:
    """``AsyncSessionLocal()`` z úloh → testovací session (vidí necommitnutá
    data v SAVEPOINTu fixture ``db``)."""

    def __init__(self, db):
        self._db = db

    async def __aenter__(self):
        return self._db

    async def __aexit__(self, *exc):
        return False


def _presmeruj_session(monkeypatch, db) -> None:
    import database

    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: _SessionShim(db))


@pytest.fixture
def denik(monkeypatch, tmp_path):
    """Deník odvolání do dočasného souboru (⛔ nikdy ne sdílená cesta)."""
    from services import erasure_ledger

    cesta = tmp_path / "erasure_ledger.jsonl"
    monkeypatch.setattr(erasure_ledger, "cesta_deniku", lambda: cesta)
    return cesta


def _radky(cesta) -> list[dict]:
    if not cesta.exists():
        return []
    return [json.loads(r) for r in cesta.read_text(encoding="utf-8").splitlines() if r.strip()]


# ═════════════════════════════════════════════════════════════════════════════
# SECOPS01 — deaktivovaný účet se nesbírá
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_secops01_deaktivovany_ucet_dexcom_sync_preskoci(db, monkeypatch):
    from services.data_subject_service import DataSubjectService
    from tasks import dexcom_sync

    u = await _user(db, "v5b_dex_deakt")
    db.add(DexcomConnection(user_id=u.id, enc_username="x", enc_password="y", is_active=True))
    await db.flush()
    await DataSubjectService(db).deactivate(u)

    _presmeruj_session(monkeypatch, db)
    volano: list[int] = []

    async def _spion(user_id, key):
        volano.append(user_id)

    monkeypatch.setattr(dexcom_sync, "_sync_user", _spion)
    assert settings.cred_encryption_key, "conftest nastavuje CREDENTIALS_ENCRYPTION_KEY"

    pocet = await dexcom_sync.sync_all_dexcom()
    assert u.id not in volano, "deaktivovaný účet se dál stahuje z Dexcomu"
    assert pocet == 0


@pytest.mark.asyncio
async def test_secops01_deaktivovany_ucet_libre_sync_preskoci(db, monkeypatch):
    from services.data_subject_service import DataSubjectService
    from tasks import libre_sync

    u = await _user(db, "v5b_llu_deakt")
    db.add(LibreConnection(user_id=u.id, enc_email="x", enc_password="y", is_active=True))
    await db.flush()
    await DataSubjectService(db).deactivate(u)

    _presmeruj_session(monkeypatch, db)
    volano: list[int] = []

    async def _spion(user_id, key):
        volano.append(user_id)

    monkeypatch.setattr(libre_sync, "_sync_user", _spion)
    assert settings.cred_encryption_key, "conftest nastavuje CREDENTIALS_ENCRYPTION_KEY"

    pocet = await libre_sync.sync_all_libre()
    assert u.id not in volano, "deaktivovaný účet se dál stahuje z LibreLinkUp"
    assert pocet == 0


@pytest.mark.asyncio
async def test_secops01_aktivni_ucet_bez_souhlasu_se_sbira_dal(db, monkeypatch):
    """⛔ Regresní pojistka (prochází i dnes): chybějící souhlas ≠ deaktivace.
    Aktivní účet bez řádku souhlasu se sbírá dál — u Dexcomu je to jediný zdroj
    nočních alarmů (``consent_pro_ulohy``: ❔ nevíme ⇒ sbírej a řekni nahlas)."""
    from tasks import dexcom_sync, libre_sync

    u = await _user(db, "v5b_bez_souhlasu")
    db.add(DexcomConnection(user_id=u.id, enc_username="x", enc_password="y", is_active=True))
    db.add(LibreConnection(user_id=u.id, enc_email="x", enc_password="y", is_active=True))
    await db.flush()

    _presmeruj_session(monkeypatch, db)
    volano_dex: list[int] = []
    volano_llu: list[int] = []

    async def _spion_dex(user_id, key):
        volano_dex.append(user_id)

    async def _spion_llu(user_id, key):
        volano_llu.append(user_id)

    monkeypatch.setattr(dexcom_sync, "_sync_user", _spion_dex)
    monkeypatch.setattr(libre_sync, "_sync_user", _spion_llu)
    assert settings.cred_encryption_key, "conftest nastavuje CREDENTIALS_ENCRYPTION_KEY"

    await dexcom_sync.sync_all_dexcom()
    await libre_sync.sync_all_libre()
    assert u.id in volano_dex
    assert u.id in volano_llu


@pytest.mark.asyncio
async def test_secops01_deaktivace_nemaze_pripojeni(db):
    """Deaktivace je VRATNÁ: připojení (šifrované údaje) zůstávají, po
    znovuaktivaci účtu sběr naváže bez nového zadávání hesel."""
    from services.data_subject_service import DataSubjectService

    u = await _user(db, "v5b_vratna")
    db.add(DexcomConnection(user_id=u.id, enc_username="x", enc_password="y", is_active=True))
    await db.flush()
    await DataSubjectService(db).deactivate(u)
    conn = (
        await db.execute(select(DexcomConnection).where(DexcomConnection.user_id == u.id))
    ).scalar_one()
    assert conn.enc_username == "x"


# ═════════════════════════════════════════════════════════════════════════════
# SECOPS03 — smazání účtu: soubory až po commitu, počet jen doložený
# ═════════════════════════════════════════════════════════════════════════════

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


@pytest.mark.asyncio
async def test_secops03_selhani_commitu_soubory_zustanou(db, monkeypatch, denik):
    from services.data_subject_service import DataSubjectService

    u = await _user(db, "v5b_commit_selze")
    cesty = _nasad_soubory(u.id)
    svc = DataSubjectService(db)

    async def _commit_spadne():
        raise RuntimeError("db spadla při commitu")

    monkeypatch.setattr(svc.db, "commit", _commit_spadne)
    with pytest.raises(RuntimeError):
        await svc.hard_delete(u)

    for c in cesty:
        assert os.path.exists(c), f"soubor zmizel, i když se smazání účtu nepovedlo: {c}"
    assert _radky(denik) == [], "neprovedené smazání nesmí do deníku"
    shutil.rmtree(os.path.join(settings.upload_dir, str(u.id)), ignore_errors=True)


@pytest.mark.asyncio
async def test_secops03_mazani_souboru_selze_nehlasi_smazano(db, monkeypatch, denik):
    from services.data_subject_service import DataSubjectService

    u = await _user(db, "v5b_rmtree_selze")
    _nasad_soubory(u.id)

    def _nejde(*a, **k):
        raise PermissionError("nejde smazat")

    def _tiche_rmtree(*a, **k):  # jako ignore_errors=True: nic neudělá, nic neřekne
        return None

    monkeypatch.setattr(os, "remove", _nejde)
    monkeypatch.setattr(os, "unlink", _nejde)
    monkeypatch.setattr(shutil, "rmtree", _tiche_rmtree)

    vysledek = await DataSubjectService(db).hard_delete(u)
    monkeypatch.undo()

    assert vysledek["files_deleted"] == 0, (
        "odpověď tvrdí smazané soubory, přestože mazání selhalo"
    )
    assert vysledek.get("files_cleanup_pending") == 2
    # úklid po testu (soubory mohly skončit v koši)
    shutil.rmtree(os.path.join(settings.upload_dir, str(u.id)), ignore_errors=True)
    shutil.rmtree(os.path.join(settings.upload_dir, ".trash"), ignore_errors=True)


@pytest.mark.asyncio
async def test_secops03_uspech_soubory_pryc_a_pocet_sedi(db, denik):
    """Regresní pojistka: normální smazání — soubory pryč (ani v koši), počet sedí."""
    from services.data_subject_service import DataSubjectService

    u = await _user(db, "v5b_rmtree_ok")
    cesty = _nasad_soubory(u.id)
    vysledek = await DataSubjectService(db).hard_delete(u)
    assert vysledek["files_deleted"] == 2
    for c in cesty:
        assert not os.path.exists(c)
    kos = os.path.join(settings.upload_dir, ".trash")
    zbytek = [n for n in (os.listdir(kos) if os.path.isdir(kos) else []) if n.startswith(f"{u.id}-")]
    assert zbytek == [], f"v koši zůstaly soubory smazaného účtu: {zbytek}"


# ═════════════════════════════════════════════════════════════════════════════
# SECOPS05 / INT08 — výmaz de-id artefaktu jen po doloženém smazání
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_secops05_oserror_deleted_at_zustane_none_a_retry(db, monkeypatch, tmp_path):
    from services import training_suppression as ts

    sid = "gb-v5b-secops05"
    soubor = tmp_path / "deid.json"
    soubor.write_text("{}", encoding="utf-8")
    art = await ts.register_artifact(db, "art-v5b-05", str(soubor), [sid], 1)

    def _nejde(*a, **k):
        raise PermissionError("nejde smazat")

    monkeypatch.setattr(os, "remove", _nejde)
    n = await ts.purge_artifacts_for_subject(db, sid)
    monkeypatch.undo()

    await db.refresh(art)
    assert art.deleted_at is None, "artefakt označen jako smazaný, i když soubor zůstal"
    assert n == 0
    assert soubor.exists()

    # druhý pokus (chyba pominula) ⇒ doopravdy smazáno a teprve teď deleted_at
    n2 = await ts.purge_artifacts_for_subject(db, sid)
    await db.refresh(art)
    assert n2 == 1
    assert art.deleted_at is not None
    assert not soubor.exists()


@pytest.mark.asyncio
async def test_secops05_chybejici_soubor_je_uspech(db, tmp_path):
    from services import training_suppression as ts

    sid = "gb-v5b-secops05b"
    art = await ts.register_artifact(db, "art-v5b-05b", str(tmp_path / "neni.json"), [sid], 1)
    n = await ts.purge_artifacts_for_subject(db, sid)
    await db.refresh(art)
    assert n == 1
    assert art.deleted_at is not None


@pytest.mark.asyncio
async def test_secops05_opakovani_nedokonceneho_vymazu(db, monkeypatch, tmp_path):
    """Nedokončený výmaz se zopakuje i bez dalšího odvolání (úklidová úloha /
    přehrání deníku) — jen pro AKTIVNĚ potlačené subjekty."""
    from services import training_suppression as ts

    sid = "gb-v5b-secops05c"
    soubor = tmp_path / "deid_c.json"
    soubor.write_text("{}", encoding="utf-8")
    art = await ts.register_artifact(db, "art-v5b-05c", str(soubor), [sid], 1)
    await ts.suppress_subject(db, sid)

    def _nejde(*a, **k):
        raise PermissionError("nejde smazat")

    monkeypatch.setattr(os, "remove", _nejde)
    await ts.purge_artifacts_for_subject(db, sid)
    monkeypatch.undo()
    assert soubor.exists()

    souhrn = await ts.opakuj_nedokonceny_vymaz(db)
    await db.refresh(art)
    assert souhrn["purged"] == 1
    assert souhrn["failed"] == 0
    assert art.deleted_at is not None
    assert not soubor.exists()


# ═════════════════════════════════════════════════════════════════════════════
# SECOPS06 — deník odvolání mimo DB + přehrání po obnově (Q23 A)
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_secops06_odvolani_zapise_radek_do_deniku(db, denik):
    from services.consent_service import ConsentService

    u = await _user(db, "v5b_ledger_revoke")
    await ConsentService(db).grant(u.id, "model_training", source="test")
    await ConsentService(db).revoke(u.id, "model_training", source="test")

    radky = _radky(denik)
    sid = pseudonymous_subject_id(u.id)
    odvolani = [r for r in radky if r["reason"] == "consent_revoked"]
    assert odvolani, f"odvolání se do deníku nezapsalo: {radky}"
    posledni = odvolani[-1]
    assert posledni["subject_id"] == sid
    assert posledni["purpose"] == "model_training"
    assert "at" in posledni
    # ⛔ žádná identita ani zdravotní data — jen pseudonym + čas + důvod
    text = denik.read_text(encoding="utf-8")
    assert u.email not in text
    assert "user_id" not in posledni


@pytest.mark.asyncio
async def test_secops06_smazani_uctu_zapise_radek_do_deniku(db, denik):
    from services.data_subject_service import DataSubjectService

    u = await _user(db, "v5b_ledger_delete")
    sid = pseudonymous_subject_id(u.id)
    await DataSubjectService(db).hard_delete(u)

    radky = _radky(denik)
    assert any(r["subject_id"] == sid and r["reason"] == "account_deleted" for r in radky), radky
    assert u.email not in denik.read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_secops06_prehrani_po_obnove_potlaci_subjekt(db, denik):
    """Záloha T0 (souhlas udělen) → odvolání (deník) → obnova T0 → přehrání."""
    from services.consent_service import ConsentService
    from services.erasure_ledger import prehrat_denik
    from services.training_suppression import active_suppressed_subject_ids

    u = await _user(db, "v5b_replay")
    sid = pseudonymous_subject_id(u.id)
    await ConsentService(db).grant(u.id, "model_training", source="test")
    await ConsentService(db).revoke(u.id, "model_training", source="test")
    assert sid in await active_suppressed_subject_ids(db)

    # „Obnova zálohy T0": tombstone neexistoval, souhlas byl udělen.
    await db.execute(
        TrainingSuppression.__table__.delete().where(TrainingSuppression.subject_id == sid)
    )
    row = (
        await db.execute(
            select(UserConsent).where(
                UserConsent.user_id == u.id, UserConsent.purpose == "model_training"
            )
        )
    ).scalar_one()
    row.status = "granted"
    row.revoked_at = None
    await db.flush()
    assert sid not in await active_suppressed_subject_ids(db)

    nanecisto = await prehrat_denik(db, ostre=False)
    assert nanecisto["potlacit"] == [sid]
    assert sid not in await active_suppressed_subject_ids(db), "nanečisto nesmí nic zapsat"

    ostre = await prehrat_denik(db, ostre=True)
    assert ostre["potlacit"] == [sid]
    assert sid in await active_suppressed_subject_ids(db)

    # idempotence: druhé přehrání už nic nemění
    znovu = await prehrat_denik(db, ostre=True)
    assert znovu["potlacit"] == []


@pytest.mark.asyncio
async def test_secops06_prehrani_zablokuje_obnoveny_smazany_ucet(db, denik):
    from services import erasure_ledger
    from services.erasure_ledger import prehrat_denik

    zalozen = datetime.now(timezone.utc) - timedelta(days=30)
    u = await _user(db, "v5b_obnoveny", created_at=zalozen)
    db.add(DexcomConnection(user_id=u.id, enc_username="x", enc_password="y", is_active=True))
    await db.flush()
    sid = pseudonymous_subject_id(u.id)
    # smazání proběhlo PO záloze (účet je tu jen díky obnově)
    erasure_ledger.zapis_udalost(sid, erasure_ledger.DUVOD_SMAZANI_UCTU)

    nanecisto = await prehrat_denik(db, ostre=False)
    assert nanecisto["zablokovat_ucty"] == [u.id]
    await db.refresh(u)
    assert u.is_active is True, "nanečisto nesmí nic zapsat"

    await prehrat_denik(db, ostre=True)
    await db.refresh(u)
    assert u.is_active is False
    conn = (
        await db.execute(select(DexcomConnection).where(DexcomConnection.user_id == u.id))
    ).scalar_one()
    assert conn.is_active is False
    # ⛔ nic se nemaže — jen blokace (smazání je výslovný krok majitele)
    assert conn.enc_username == "x"
    assert (await db.execute(select(User).where(User.id == u.id))).scalar_one_or_none()


@pytest.mark.asyncio
async def test_secops06_prehrani_neblokuje_novy_ucet_se_stejnym_id(db, denik):
    """Po obnově se čísla účtů mohou použít znovu. Účet založený AŽ PO
    události v deníku je jiný člověk ⇒ ⛔ neblokovat, jen ohlásit."""
    from services import erasure_ledger
    from services.erasure_ledger import prehrat_denik

    u = await _user(db, "v5b_novy_ucet", created_at=datetime.now(timezone.utc))
    sid = pseudonymous_subject_id(u.id)
    pred_zalozenim = datetime.now(timezone.utc) - timedelta(days=2)
    erasure_ledger.zapis_udalost(sid, erasure_ledger.DUVOD_SMAZANI_UCTU, cas=pred_zalozenim)

    vysledek = await prehrat_denik(db, ostre=True)
    await db.refresh(u)
    assert u.is_active is True
    assert vysledek["zablokovat_ucty"] == []
    assert vysledek["preskoceno_novy_ucet"] == [u.id]
    assert sid not in {
        r for r in (
            await db.execute(select(TrainingSuppression.subject_id))
        ).scalars().all()
    }


@pytest.mark.asyncio
async def test_secops06_znovuudeleni_po_odvolani_neni_potlaceno(db, denik):
    """Poslední vůle platí: odvolal a pak znovu udělil ⇒ přehrání nepotlačí."""
    from services.consent_service import ConsentService
    from services.erasure_ledger import prehrat_denik

    u = await _user(db, "v5b_znovu")
    sid = pseudonymous_subject_id(u.id)
    svc = ConsentService(db)
    await svc.grant(u.id, "model_training", source="test")
    await svc.revoke(u.id, "model_training", source="test")
    await svc.grant(u.id, "model_training", source="test")
    assert _radky(denik)[-1]["reason"] == "consent_regranted"

    vysledek = await prehrat_denik(db, ostre=False)
    assert sid not in vysledek["potlacit"]


@pytest.mark.asyncio
async def test_secops06_vadny_radek_se_nahlasi_nezamlci(db, denik):
    from services.erasure_ledger import prehrat_denik

    denik.write_text('{"nedokonceny": \n{"subject_id":"gb-x","reason":"consent_revoked","at":"2026-09-01T00:00:00+00:00","purpose":"model_training","v":1}\n', encoding="utf-8")
    vysledek = await prehrat_denik(db, ostre=False)
    assert vysledek["vadne_radky"] == [1]
    assert vysledek["potlacit"] == ["gb-x"]


def test_secops06_vychozi_cesta_deniku_je_vedle_uploads_ne_v_nich():
    """Deník leží v datovém adresáři (``/app/data``), ⛔ ne v ``uploads/`` —
    obnova archivu uploads ho tak nepřepíše starší verzí. V testech je to
    dočasný adresář (conftest natvrdo přepisuje UPLOAD_DIR)."""
    from services.erasure_ledger import cesta_deniku

    cesta = cesta_deniku()
    assert cesta.name == "erasure_ledger.jsonl"
    assert cesta.parent == Path(settings.upload_dir).parent
    assert not str(cesta).startswith("/app/data")


# ═════════════════════════════════════════════════════════════════════════════
# P10 — Libre: zmizelý člověk má vlastní hlasitou událost hned
# ═════════════════════════════════════════════════════════════════════════════

class _LogSpy:
    def __init__(self):
        self.errors: list[tuple] = []

    def error(self, event, **kw):
        self.errors.append((event, kw))

    def info(self, *a, **k):
        pass

    def warning(self, *a, **k):
        pass

    @property
    def error_events(self):
        return [e for e, _ in self.errors]


def test_p10_zmizely_clovek_hlasi_vlastni_udalost_hned(monkeypatch):
    from tasks import libre_sync

    spy = _LogSpy()
    monkeypatch.setattr(libre_sync, "logger", spy)
    monkeypatch.setattr(libre_sync, "_last_ok", {})
    monkeypatch.setattr(libre_sync, "_last_stale_log", {})
    now = datetime(2026, 9, 26, 3, 0, tzinfo=timezone.utc)

    libre_sync._check_ingest_health(7, {"status": "ok"}, now)
    libre_sync._check_ingest_health(
        7, {"status": "patient_missing", "reason": "stored_patient_not_in_connections",
            "sensor_present": None}, now + timedelta(minutes=1),
    )
    assert spy.error_events == ["libre.ingest_patient_missing"], spy.errors
    # throttle: další minuty už ne
    libre_sync._check_ingest_health(
        7, {"status": "patient_missing", "sensor_present": None}, now + timedelta(minutes=2),
    )
    # a po 20 min ⛔ ne druhý, obecný poplach
    libre_sync._check_ingest_health(
        7, {"status": "patient_missing", "sensor_present": None}, now + timedelta(minutes=25),
    )
    assert spy.error_events == ["libre.ingest_patient_missing"]


def test_p10_vyber_cloveka_hlasi_vlastni_udalost(monkeypatch):
    from tasks import libre_sync

    spy = _LogSpy()
    monkeypatch.setattr(libre_sync, "logger", spy)
    monkeypatch.setattr(libre_sync, "_last_ok", {})
    monkeypatch.setattr(libre_sync, "_last_stale_log", {})
    now = datetime(2026, 9, 26, 3, 0, tzinfo=timezone.utc)
    libre_sync._check_ingest_health(
        8, {"status": "patient_selection_required", "sensor_present": None}, now,
    )
    assert spy.error_events == ["libre.ingest_patient_missing"]
    assert spy.errors[0][1]["last_status"] == "patient_selection_required"


# ═════════════════════════════════════════════════════════════════════════════
# V4-8 — účtenky zásob v models/ a v registru (export čl. 20)
# ═════════════════════════════════════════════════════════════════════════════

def test_v4_8_model_uctenky_je_v_models_a_v_registru():
    from models.supply_operation_receipt import SupplyOperationReceipt
    from routers.supplies import SupplyOperationReceipt as ZRouteru
    from services.data_subject_service import OWNED_TABLES, SCOPE_VIA_SUPPLIES

    assert ZRouteru is SupplyOperationReceipt, "router musí používat model z models/"
    by_key = {t.key: t for t in OWNED_TABLES}
    entry = by_key.get("supply_operation_receipts")
    assert entry is not None
    assert entry.scope == SCOPE_VIA_SUPPLIES
    assert entry.include_in_export and entry.include_in_hard_delete
    klice = [t.key for t in OWNED_TABLES]
    assert klice.index("supply_operation_receipts") < klice.index("user_supplies"), (
        "dítě musí být v registru PŘED rodičem (FK-bezpečné mazání)"
    )


@pytest.mark.asyncio
async def test_v4_8_export_obsahuje_jen_vlastni_uctenky(db):
    from models.supply_operation_receipt import SupplyOperationReceipt
    from services.data_subject_service import DataSubjectService

    a = await _user(db, "v5b_uctenka_a")
    b = await _user(db, "v5b_uctenka_b")
    for u in (a, b):
        s = UserSupply(user_id=u.id, kind="sensor", quantity=3)
        db.add(s)
        await db.flush()
        db.add(SupplyOperationReceipt(
            supply_id=s.id, idempotency_key=f"k-{u.id}", operation="consume", amount=1,
        ))
    await db.flush()

    cesta, _jmeno, souhrn = await DataSubjectService(db).export_all_json(a)
    try:
        dok = json.loads(Path(cesta).read_text(encoding="utf-8"))
    finally:
        os.remove(cesta)
    uctenky = dok["tables"]["supply_operation_receipts"]
    assert [r["idempotency_key"] for r in uctenky] == [f"k-{a.id}"]
    assert souhrn["counts"]["supply_operation_receipts"] == 1


# ═════════════════════════════════════════════════════════════════════════════
# SECOPS06 — skript přehrání: bezpečné výchozí chování
# ═════════════════════════════════════════════════════════════════════════════

def test_secops06_skript_ostre_bez_zalohy_odmitne(monkeypatch):
    import sys

    from scripts import prehraj_denik_odvolani as skript

    monkeypatch.setattr(sys, "argv", ["prehraj_denik_odvolani", "--ostre"])
    with pytest.raises(SystemExit) as e:
        skript.main()
    assert e.value.code == 2


@pytest.mark.asyncio
async def test_secops06_skript_bez_deniku_nahlas_a_nenulovy_kod(tmp_path, capsys):
    import argparse

    from scripts import prehraj_denik_odvolani as skript

    kod = await skript._run(argparse.Namespace(
        denik=str(tmp_path / "neni.jsonl"), zaloha=False, ostre=False,
    ))
    assert kod == 2
    assert "NEEXISTUJE" in capsys.readouterr().out

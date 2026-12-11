"""Consent — akceptační testy (texty vs. kód). PRIORITA 1 z 10 (koncept 4.3):
  test 1 = fail-closed ingest (bez care_analytics → 403),
  test 2 = základní funkce nezávislé na model_training,
  test 3 = odmítající účet NIKDY ve výběru trénovacích dat (útočný),
  test 4 = po udělení model_training je zařazení možné + dohledatelné (lineage).

Útočné/negativní ve stejném duchu jako K2 izolace. Ověřuje se chování při
``consent_enforced=True`` (monkeypatch) v oddělené test DB — NE že se produkce
přepne (majitel jede False do K7 + reálných textů). Testy 5–10 = další fáze.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

from config import settings
from models.user import User
from utils.security import hash_password

_PW = "ConsentAccept123!"


@pytest_asyncio.fixture
async def user_a(db) -> User:
    u = User(
        email="consent_a@glucobite.local", username="consent_iso_a",
        hashed_password=hash_password(_PW), is_active=True, is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


@pytest_asyncio.fixture
async def user_b(db) -> User:
    u = User(
        email="consent_b@glucobite.local", username="consent_iso_b",
        hashed_password=hash_password(_PW), is_active=True, is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    from middleware import rate_limit
    rate_limit._buckets.clear()
    yield
    rate_limit._buckets.clear()


async def _login(client, email: str) -> dict:
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": _PW})
    assert r.status_code == 200, f"login {email} failed: {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _reading() -> dict:
    return {
        "value": 6.1,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": "manual",
        "idempotency_key": str(uuid.uuid4()),
    }


def _dose() -> dict:
    return {
        "amount": 5.0,
        "insulin_type": "rapid",
        "insulin_name": "NovoRapid",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": "manual",
        "idempotency_key": str(uuid.uuid4()),
    }


def _meal() -> dict:
    return {
        "meal_name_override": "TestJidlo",
        "timestamp": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
        "portion_value": 1.0,
        "portion_unit": "porce",
    }


# ── TEST 1 — fail-closed ingest ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_1_ingest_fail_closed_without_consent(client, user_a, monkeypatch):
    """enforced=True + bez care_analytics → zdravotní ingest 403 (glucose/insulin/meal)."""
    monkeypatch.setattr(settings, "consent_enforced", True)
    ha = await _login(client, user_a.email)
    rg = await client.post("/api/v1/glucose/readings/", headers=ha, json={"readings": [_reading()]})
    assert rg.status_code == 403, rg.text
    ri = await client.post("/api/v1/insulin/doses/", headers=ha, json={"doses": [_dose()]})
    assert ri.status_code == 403, ri.text
    rm = await client.post("/api/v1/meal-events/", headers=ha, json=_meal())
    assert rm.status_code == 403, rm.text


@pytest.mark.asyncio
async def test_1_ingest_allowed_with_care_analytics(client, user_a, monkeypatch):
    """enforced=True + care_analytics granted → ingest projde (201)."""
    monkeypatch.setattr(settings, "consent_enforced", True)
    ha = await _login(client, user_a.email)
    g = await client.post("/api/v1/consents", headers=ha, json={"purpose": "care_analytics"})
    assert g.status_code in (200, 201), g.text
    rg = await client.post("/api/v1/glucose/readings/", headers=ha, json={"readings": [_reading()]})
    assert rg.status_code == 201, rg.text


@pytest.mark.asyncio
async def test_1_ingest_open_when_not_enforced(client, user_a):
    """enforced=False (default/pre-beta) → ingest projde i bez souhlasu (0 změna chování)."""
    ha = await _login(client, user_a.email)
    rg = await client.post("/api/v1/glucose/readings/", headers=ha, json={"readings": [_reading()]})
    assert rg.status_code == 201, rg.text


# ── TEST 2 — základní funkce nezávislé na model_training ─────────────────

@pytest.mark.asyncio
async def test_2_base_functions_independent_of_model_training(client, user_a, monkeypatch):
    """care_analytics granted, model_training NEudělen → základní ingest funguje (201)."""
    monkeypatch.setattr(settings, "consent_enforced", True)
    ha = await _login(client, user_a.email)
    await client.post("/api/v1/consents", headers=ha, json={"purpose": "care_analytics"})
    # model_training záměrně NEudělen (default revoked) — nesmí nic omezit.
    rg = await client.post("/api/v1/glucose/readings/", headers=ha, json={"readings": [_reading()]})
    assert rg.status_code == 201, rg.text
    ri = await client.post("/api/v1/insulin/doses/", headers=ha, json={"doses": [_dose()]})
    assert ri.status_code == 201, ri.text


# ── TEST 3 — odmítající účet NIKDY ve výběru trénovacích dat ─────────────

@pytest.mark.asyncio
async def test_3_refusing_account_never_in_training_selection(client, db, user_a, user_b):
    """A udělí model_training, B ne → extrakční brána vrátí A, NIKDY B (útočný)."""
    from services.consent_data_gate import eligible_training_user_ids
    ha = await _login(client, user_a.email)
    await client.post("/api/v1/consents", headers=ha, json={"purpose": "model_training"})
    eligible = await eligible_training_user_ids(db)
    assert user_a.id in eligible          # udělivší JE
    assert user_b.id not in eligible      # odmítající / neudělivší NENÍ


@pytest.mark.asyncio
async def test_3_revoked_training_excluded(client, db, user_a):
    """A udělí a pak ODVOLÁ model_training → není ve výběru (revoke drží)."""
    from services.consent_data_gate import (
        eligible_training_user_ids,
        is_training_eligible,
    )
    ha = await _login(client, user_a.email)
    await client.post("/api/v1/consents", headers=ha, json={"purpose": "model_training"})
    await client.post("/api/v1/consents/model_training/revoke", headers=ha)
    assert user_a.id not in await eligible_training_user_ids(db)
    assert await is_training_eligible(db, user_a.id) is False


# ── TEST 4 — grant → zařazení možné + dohledatelné (lineage) ─────────────

@pytest.mark.asyncio
async def test_4_grant_enables_inclusion_with_lineage(client, db, user_a):
    """Po udělení model_training je účet zařaditelný a grant je dohledatelný (verze)."""
    from services.consent_data_gate import (
        eligible_training_user_ids,
        is_training_eligible,
    )
    ha = await _login(client, user_a.email)
    g = await client.post(
        "/api/v1/consents", headers=ha,
        json={"purpose": "model_training", "version": 1},
    )
    assert g.status_code in (200, 201), g.text
    assert await is_training_eligible(db, user_a.id) is True
    assert user_a.id in await eligible_training_user_ids(db)
    # Lineage: stav souhlasu nese verzi (audit_logs drží plnou historii kdo/kdy/verze).
    st = await client.get("/api/v1/consents", headers=ha)
    mt = next(c for c in st.json()["consents"] if c["purpose"] == "model_training")
    assert mt["status"] == "granted" and mt["version"] == 1


# ── TEST 7 — podvržená/zastaralá verze či hash odmítnuta ─────────────────

@pytest.mark.asyncio
async def test_7_forged_or_stale_version_hash_rejected(client, db, user_a):
    """Server ověří verzi+hash proti aktivní consent_versions; podvrh → 409, správné → OK.

    Test DB je neseeded → zaseeduju aktivní verzi, aby se verifikace zapnula
    (bez seedu je grant zpětně kompatibilní = přijme klientovu verzi)."""
    from models.consent_version import ConsentVersion
    db.add(ConsentVersion(
        purpose="care_analytics", version=1, text_hash="realhash123",
        locale="cs", is_active=True,
    ))
    await db.flush()
    ha = await _login(client, user_a.email)
    bad_hash = await client.post(
        "/api/v1/consents", headers=ha,
        json={"purpose": "care_analytics", "version": 1, "text_hash": "FORGED"},
    )
    assert bad_hash.status_code == 409, bad_hash.text          # podvržený hash
    bad_ver = await client.post(
        "/api/v1/consents", headers=ha,
        json={"purpose": "care_analytics", "version": 999},
    )
    assert bad_ver.status_code == 409, bad_ver.text            # neexistující/zastaralá verze
    ok = await client.post(
        "/api/v1/consents", headers=ha,
        json={"purpose": "care_analytics", "version": 1, "text_hash": "realhash123"},
    )
    assert ok.status_code in (200, 201), ok.text               # správná verze+hash
    st = await client.get("/api/v1/consents", headers=ha)
    ca = next(c for c in st.json()["consents"] if c["purpose"] == "care_analytics")
    assert ca["status"] == "granted" and ca["version"] == 1    # serverová verze zapsána


# ── TEST 9 — export obsahuje historii souhlasů ───────────────────────────

@pytest.mark.asyncio
async def test_9_export_includes_consent_history(client, user_a):
    """GDPR export (JSON) obsahuje souhlasy uživatele (sekce + účel + stav)."""
    ha = await _login(client, user_a.email)
    await client.post("/api/v1/consents", headers=ha, json={"purpose": "model_training"})
    r = await client.get("/api/v1/data/export?format=json", headers=ha)
    assert r.status_code == 200, r.text
    body = r.text
    assert "user_consents" in body      # sekce souhlasů v exportu
    assert "model_training" in body     # udělený účel
    assert "granted" in body            # stav


# ── TEST 10 — crash opt-out respektován ──────────────────────────────────

@pytest.mark.asyncio
async def test_10_crash_optout_respected(client, user_a, monkeypatch):
    """enforced=True + crash_reports revoked → payload se nesbírá (suppressed); služba běží."""
    monkeypatch.setattr(settings, "consent_enforced", True)
    ha = await _login(client, user_a.email)
    r = await client.post(
        "/api/v1/crash-report", headers=ha,
        json={"app_version": "1.0", "error": "boom"},
    )
    assert r.status_code == 200, r.text
    assert "suppress" in r.json()["message"].lower()       # nesebíráno (opt-out)
    # s uděleným crash_reports → normálně přijato
    await client.post("/api/v1/consents", headers=ha, json={"purpose": "crash_reports"})
    r2 = await client.post(
        "/api/v1/crash-report", headers=ha,
        json={"app_version": "1.0", "error": "boom"},
    )
    assert r2.status_code == 200, r2.text
    assert "suppress" not in r2.json()["message"].lower()   # přijato


@pytest.mark.asyncio
async def test_10_crash_anonymous_still_works(client):
    """Anonymní crash (bez tokenu) běží dál — diagnostika nezablokuje službu."""
    r = await client.post(
        "/api/v1/crash-report",
        json={"app_version": "1.0", "error": "boom"},
    )
    assert r.status_code == 200, r.text


# ── TEST 1 (config guard) — veřejná registrace vyžaduje vynucený souhlas ──

def test_1_config_guard_registration_requires_consent():
    """Ochrana konfigurace: enable_registration=True BEZ consent_enforced=True →
    Settings se odmítne postavit (fail-fast). Bezpečné kombinace projdou.

    Dev prostředí: slabé sekrety jen VARUJÍ (neblokují), takže jediný raise je
    tenhle guard."""
    from config import Settings
    # study_mode=False explicitně: Settings() jinak čte ambientní STUDY_MODE z env
    # (na produkčním kontejneru =true) → spustil by se guard vzájemného vyloučení
    # study×registrace a zamaskoval/rozbil test consent-guardu. Pinujeme, ať test
    # exercisuje POUZE „registrace vyžaduje consent".
    with pytest.raises(Exception):
        Settings(
            environment="development",
            enable_registration=True,
            consent_enforced=False,
            study_mode=False,
        )
    # Bezpečné kombinace se postaví bez výjimky.
    # 2026-08-28: k veřejné registraci přibyl DRUHÝ požadavek —
    # email_verification_enabled=True (registrace bez ověření e-mailu umožní
    # založit účet na cizí adresu). Samostatně ho testuje
    # tests/test_registration_email_verification_2026_08.py.
    Settings(
        environment="development",
        enable_registration=True,
        consent_enforced=True,
        email_verification_enabled=True,
        study_mode=False,
    )
    Settings(environment="development", enable_registration=False, consent_enforced=False, study_mode=False)


# ── TEST 8 — podstatná změna textu vyžádá nový souhlas ───────────────────

@pytest.mark.asyncio
async def test_8_purpose_change_requires_reconsent(client, db, user_a):
    """Vyšší aktivní verze textu než udělená → needs_reconsent; re-grant → zhasne."""
    from models.consent_version import ConsentVersion
    db.add(ConsentVersion(
        purpose="care_analytics", version=1, text_hash="h1",
        locale="cs", is_active=True,
    ))
    await db.flush()
    ha = await _login(client, user_a.email)
    g1 = await client.post(
        "/api/v1/consents", headers=ha,
        json={"purpose": "care_analytics", "version": 1, "text_hash": "h1"},
    )
    assert g1.status_code in (200, 201), g1.text
    st1 = await client.get("/api/v1/consents", headers=ha)
    ca1 = next(c for c in st1.json()["consents"] if c["purpose"] == "care_analytics")
    assert ca1["needs_reconsent"] is False        # čerstvě uděleno na aktivní verzi
    # PODSTATNÁ ZMĚNA: aktivuje se verze 2
    db.add(ConsentVersion(
        purpose="care_analytics", version=2, text_hash="h2",
        locale="cs", is_active=True,
    ))
    await db.flush()
    st2 = await client.get("/api/v1/consents", headers=ha)
    ca2 = next(c for c in st2.json()["consents"] if c["purpose"] == "care_analytics")
    assert ca2["needs_reconsent"] is True         # udělena v1 < aktivní v2
    # re-grant nové verze → re-consent zhasne
    g2 = await client.post(
        "/api/v1/consents", headers=ha,
        json={"purpose": "care_analytics", "version": 2, "text_hash": "h2"},
    )
    assert g2.status_code in (200, 201), g2.text
    st3 = await client.get("/api/v1/consents", headers=ha)
    ca3 = next(c for c in st3.json()["consents"] if c["purpose"] == "care_analytics")
    assert ca3["needs_reconsent"] is False and ca3["version"] == 2


# ── TEST 5 — odvolání model_training → tombstone + SLA výmaz artefaktů ────

def _cgm_row(uid: int):
    """Jedna platná CGM hodnota (aby měl subjekt co extrahovat do datasetu)."""
    from models.glucose_reading import GlucoseReading
    return GlucoseReading(
        user_id=uid, value=6.0, timestamp=datetime.now(timezone.utc),
        source="libre2", idempotency_key=str(uuid.uuid4()),
    )


@pytest.mark.asyncio
async def test_5_revocation_purges_persisted_artifacts(client, db, user_a, tmp_path):
    """Odvolání model_training → SLA výmaz persistované de-id kopie obsahující
    subjekt (soubor zmizí z disku + registr označen deleted) + subjekt zmizí i
    z čerstvého datasetu. GDPR „právo být zapomenut"."""
    import json as _json
    from services.deid_dataset import build_deid_dataset, pseudonymous_subject_id
    from services.training_suppression import register_artifact

    ha = await _login(client, user_a.email)
    await client.post("/api/v1/consents", headers=ha, json={"purpose": "model_training"})
    db.add(_cgm_row(user_a.id))
    await db.flush()

    sid = pseudonymous_subject_id(user_a.id)
    data0 = await build_deid_dataset(db)
    assert sid in {s["subject_id"] for s in data0["subjects"]}   # se souhlasem JE

    # persistovaná kopie na disku + evidence v registru artefaktů
    art = tmp_path / "deid_dataset.json"
    art.write_text(_json.dumps(data0, ensure_ascii=False), encoding="utf-8")
    await register_artifact(
        db, artifact_id="art-test-5", path=str(art), subject_ids=[sid], row_count=1,
    )
    await db.flush()
    assert art.exists()

    # ODVOLÁNÍ → SLA výmaz persistované kopie + tombstone
    r = await client.post("/api/v1/consents/model_training/revoke", headers=ha)
    assert r.status_code in (200, 204), r.text
    assert not art.exists()                                       # kopie SMAZÁNA (SLA)
    data1 = await build_deid_dataset(db)
    assert sid not in {s["subject_id"] for s in data1["subjects"]}   # VEN z datasetu


# ── TEST 6 — tombstone přežije obnovu zálohy (2. brána) + re-consent ──────

@pytest.mark.asyncio
async def test_6_suppression_je_druha_brana_i_pri_granted_souhlasu(client, db, user_a):
    """Tombstone je nezávislá 2. brána: i když je v user_consents 'granted',
    suppression drží subjekt VENKU. Až EXPLICITNÍ re-consent ho vrátí zpět
    (nikdy se neodvozuje z obnovených timestampů).

    SECOPS06 / Q23 A (vlna V5-B): přejmenováno z
    ``test_6_suppression_survives_backup_restore`` — test obnovu zálohy
    NEDĚLÁ a plná obnova (``restore.sh``: DROP DATABASE) tombstone smaže
    taky. Obnovu kryje deník odvolání mimo DB + přehrání:
    ``test_zivotni_cyklus_dat_2026_09_2x.py::test_secops06_prehrani_po_obnove_potlaci_subjekt``."""
    from services.consent_data_gate import eligible_training_user_ids
    from services.consent_service import ConsentService
    from services.deid_dataset import build_deid_dataset, pseudonymous_subject_id
    from services.training_suppression import suppress_subject

    ha = await _login(client, user_a.email)
    await client.post("/api/v1/consents", headers=ha, json={"purpose": "model_training"})
    db.add(_cgm_row(user_a.id))
    await db.flush()
    sid = pseudonymous_subject_id(user_a.id)

    # Simulace: tombstone zapsaný při dřívějším odvolání (u plné obnovy ho vrátí
    # až přehrání deníku odvolání) a user_consents je 'granted'.
    await suppress_subject(db, sid)
    await db.flush()

    # Primární brána (čte user_consents) by pustila — consents „lže" granted…
    assert user_a.id in await eligible_training_user_ids(db)
    # …ale suppression = 2. brána → subjekt VEN z datasetu.
    data = await build_deid_dataset(db)
    assert sid not in {s["subject_id"] for s in data["subjects"]}

    # EXPLICITNÍ re-consent → supersede tombstone → subjekt smí zpět.
    await ConsentService(db).grant(user_a.id, "model_training", source="test")
    data2 = await build_deid_dataset(db)
    assert sid in {s["subject_id"] for s in data2["subjects"]}

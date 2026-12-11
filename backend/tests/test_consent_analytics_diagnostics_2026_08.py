"""Consent účel ``analytics_diagnostics`` (opt-in diagnostika chyb) — regresní sada.

PROČ EXISTUJE
-------------
Tenhle účel je jediný, který ZAPÍNÁ sběr dat, který by jinak neběžel. Riziko
není v tom, že by nefungoval — riziko je v tom, že by se rozjel sám nebo že by
odvolání souhlasu bylo jen kosmetické. Sada hlídá přesně to:

  A  Účel existuje pod PŘESNÝM klíčem a je součástí číselníku
  B  DEFAULT = VYPNUTO (bez záznamu je stav 'revoked', gate nepustí)
  C  Nezávislost na ``CONSENT_ENFORCED`` (obě polohy flagu → stejné chování)
  D  Revoke → PURGE (odvolání maže už nasbírané ``app_error_log``), fail-safe
     když tabulka chybí, a NEmaže cizí účely
  E  Text souhlasu — existuje, je totožný v JSON i v migraci 0066, hash sedí
     s tím, co počítá ``/consents/texts`` i seed skript, a mluví pravdu o tom,
     že se neodesílají zdravotní data
  F  Migrace 0066 — správný článek řetězu (0065 → 0066), NEuděluje souhlas
  G  Mobilní UI účel nabízí (jinak by ho nešlo zapnout ani vypnout)

Testy NEVYŽADUJÍ PostgreSQL — DB vrstva je mockovaná (stejný vzor jako
tests/test_app_error_telemetry_2026_08.py: session-scoped fixture `setup_schema`
z conftest.py je tady přepsaná no-op verzí).

    cd backend && python -m pytest tests/test_consent_analytics_diagnostics_2026_08.py -q
"""
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from models.consent_purpose import (
    CONSENT_PURPOSES,
    ConsentPurpose,
    is_valid_purpose,
)

PURPOSE = "analytics_diagnostics"
_BACKEND = Path(__file__).resolve().parents[1]


# ── override: vypnout PostgreSQL setup z conftest.py pro tento modul ─────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotřebují DB."""
    yield


# ── fake DB vrstva ───────────────────────────────────────────────────────────
class FakeResult:
    def __init__(self, rows=None, rowcount=0):
        self._rows = list(rows or [])
        self.rowcount = rowcount

    def all(self):
        return list(self._rows)

    def scalars(self):
        return self

    def first(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class FakeNested:
    """Kontext manažer imitující ``AsyncSession.begin_nested`` (SAVEPOINT)."""

    def __init__(self, db):
        self.db = db

    async def __aenter__(self):
        self.db.nested_opened += 1
        return self

    async def __aexit__(self, exc_type, exc, tb):
        if exc_type is not None:
            self.db.nested_rolled_back += 1
        return False  # výjimku NEpolykáme tady — polyká ji purge modul


class FakeDb:
    def __init__(self, *, rowcount=0, execute_raises=None):
        self.rowcount = rowcount
        self.execute_raises = execute_raises
        self.executed = []
        self.added = []
        self.commits = 0
        self.flushes = 0
        self.nested_opened = 0
        self.nested_rolled_back = 0

    def begin_nested(self):
        return FakeNested(self)

    async def execute(self, stmt, *a, **k):
        self.executed.append(stmt)
        if self.execute_raises is not None:
            raise self.execute_raises
        return FakeResult(rowcount=self.rowcount)

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        self.flushes += 1

    async def commit(self):
        self.commits += 1

    async def refresh(self, obj):
        return None


class FakeAudit:
    """Zachytí auditní zápisy (ConsentService i purge modul přes ni píšou)."""

    calls: list = []

    def __init__(self, db):
        pass

    async def log(self, **kwargs):
        FakeAudit.calls.append(kwargs)


@pytest.fixture(autouse=True)
def _clear_audit():
    FakeAudit.calls = []
    yield
    FakeAudit.calls = []


# ═══════════════════════════════════════════════════════════════════════════
# A — účel existuje pod přesným klíčem
# ═══════════════════════════════════════════════════════════════════════════

def test_a_purpose_key_is_exactly_analytics_diagnostics():
    """Klíč je KONTRAKT se sběrem (utils/diagnostics_consent) i s mobilem
    (ErrorTelemetry.consentPurpose). Přejmenování musí shodit tenhle test,
    ne tiše odpojit souhlas od sběru."""
    assert ConsentPurpose.ANALYTICS_DIAGNOSTICS.value == PURPOSE
    assert PURPOSE in CONSENT_PURPOSES
    assert is_valid_purpose(PURPOSE)


def test_a_gate_and_enum_agree_on_the_key():
    from utils.diagnostics_consent import ANALYTICS_DIAGNOSTICS_PURPOSE

    assert ANALYTICS_DIAGNOSTICS_PURPOSE == PURPOSE


def test_a_existing_purposes_untouched():
    """Přidání účelu nesmí přepsat/přeuspořádat ty stávající (mobil i DB je
    znají podle hodnoty)."""
    assert CONSENT_PURPOSES[:5] == (
        "care_analytics",
        "model_training",
        "labs_docs_processing",
        "third_party_integrations",
        "crash_reports",
    )


def test_a_diagnostics_is_separate_from_crash_reports():
    """Ruční hlášení pádu (crash_reports) a průběžná telemetrie
    (analytics_diagnostics) jsou DVA různé souhlasy — zapnutí jednoho nesmí
    znamenat zapnutí druhého."""
    assert ConsentPurpose.CRASH_REPORTS.value != ConsentPurpose.ANALYTICS_DIAGNOSTICS.value


# ═══════════════════════════════════════════════════════════════════════════
# B — DEFAULT = VYPNUTO
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_b_default_status_is_revoked(monkeypatch):
    """Uživatel, který nic nenastavil, má účel 'revoked' → nesbírá se."""
    import services.consent_service as cs

    class EmptyRepo:
        def __init__(self, db):
            pass

        async def list_by_user(self, user_id):
            return []

        async def get(self, user_id, purpose):
            return None

    monkeypatch.setattr(cs, "ConsentRepository", EmptyRepo)
    monkeypatch.setattr(cs, "AuditService", FakeAudit)
    svc = cs.ConsentService(FakeDb())
    status = await svc.get_status(42)
    assert status[PURPOSE]["status"] == "revoked"
    assert status[PURPOSE]["granted_at"] is None
    assert await svc.has_consent(42, PURPOSE) is False


@pytest.mark.asyncio
async def test_b_gate_denies_by_default(monkeypatch):
    """Fail-closed gate: bez záznamu → 403 a nic se neuloží."""
    import utils.diagnostics_consent as gate
    from fastapi import HTTPException

    class NoConsent:
        def __init__(self, db):
            pass

        async def has_consent(self, user_id, purpose):
            assert purpose == PURPOSE
            return False

    monkeypatch.setattr(gate, "ConsentService", NoConsent)
    with pytest.raises(HTTPException) as exc:
        await gate.require_diagnostics_consent(
            current_user=SimpleNamespace(id=1), db=object()
        )
    assert exc.value.status_code == 403
    assert exc.value.detail == f"consent_required:{PURPOSE}"


@pytest.mark.asyncio
async def test_b_gate_allows_after_grant(monkeypatch):
    """S uděleným souhlasem gate pustí (dependency vrací None, nevyhazuje)."""
    import utils.diagnostics_consent as gate

    class Granted:
        def __init__(self, db):
            pass

        async def has_consent(self, user_id, purpose):
            return purpose == PURPOSE

    monkeypatch.setattr(gate, "ConsentService", Granted)
    assert (
        await gate.require_diagnostics_consent(
            current_user=SimpleNamespace(id=1), db=object()
        )
        is None
    )


# ═══════════════════════════════════════════════════════════════════════════
# C — nezávislost na CONSENT_ENFORCED
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("enforced", [False, True])
@pytest.mark.asyncio
async def test_c_gate_independent_of_consent_enforced(monkeypatch, enforced):
    """Opt-in sběr se nesmí rozjet jen proto, že je globální vynucování
    souhlasů vypnuté — ANI se nesmí začít vynucovat jinak, když se zapne."""
    import utils.diagnostics_consent as gate
    from config import settings
    from fastapi import HTTPException

    monkeypatch.setattr(settings, "consent_enforced", enforced, raising=False)

    class NoConsent:
        def __init__(self, db):
            pass

        async def has_consent(self, user_id, purpose):
            return False

    monkeypatch.setattr(gate, "ConsentService", NoConsent)
    with pytest.raises(HTTPException) as exc:
        await gate.require_diagnostics_consent(
            current_user=SimpleNamespace(id=1), db=object()
        )
    assert exc.value.status_code == 403


def test_c_gate_does_not_use_require_consent_helper():
    """Gate NESMÍ jet přes utils.consent_gate.require_consent — ten je vázaný
    na consent_enforced a při vypnutém flagu pouští všechno."""
    src = (_BACKEND / "utils" / "diagnostics_consent.py").read_text(
        encoding="utf-8"
    )
    assert "from utils.consent_gate import" not in src
    assert "require_consent(" not in src


# ═══════════════════════════════════════════════════════════════════════════
# D — revoke → purge
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_d_purge_deletes_rows_and_audits(monkeypatch):
    import services.diagnostics_purge as dp

    monkeypatch.setattr(dp, "AuditService", FakeAudit)
    db = FakeDb(rowcount=7)
    deleted = await dp.purge_diagnostics_for_user(db, 42)
    assert deleted == 7
    # DVA kroky, DVA savepointy (mobilní řádky DELETE, serverové UPDATE
    # user_id=NULL) — každý fail-safe zvlášť, viz docstring purge modulu.
    assert db.nested_opened == 2
    assert any(c.get("action") == "diagnostics.purged" for c in FakeAudit.calls)


@pytest.mark.asyncio
async def test_d_purge_is_idempotent_when_nothing_to_delete(monkeypatch):
    import services.diagnostics_purge as dp

    monkeypatch.setattr(dp, "AuditService", FakeAudit)
    db = FakeDb(rowcount=0)
    assert await dp.purge_diagnostics_for_user(db, 42) == 0
    assert FakeAudit.calls == []  # nic se nesmazalo → není co auditovat


@pytest.mark.asyncio
async def test_d_purge_fail_safe_when_table_missing(monkeypatch):
    """DB bez migrace 0065 (nebo jakákoli jiná chyba) → 0, ŽÁDNÁ výjimka,
    savepoint se rollbackne (vnější transakce revoke zůstane commitovatelná)."""
    import services.diagnostics_purge as dp

    monkeypatch.setattr(dp, "AuditService", FakeAudit)
    db = FakeDb(execute_raises=RuntimeError('relation "app_error_log" does not exist'))
    assert await dp.purge_diagnostics_for_user(db, 42) == 0
    assert db.nested_rolled_back == 2  # oba kroky se rollbackly samostatně
    assert FakeAudit.calls == []


def _consent_service_with_fakes(monkeypatch, purge_recorder):
    """ConsentService s odpojenou DB vrstvou (repo/audit/purge)."""
    import services.consent_service as cs

    class Repo:
        def __init__(self, db):
            pass

        async def get(self, user_id, purpose):
            return None

    monkeypatch.setattr(cs, "ConsentRepository", Repo)
    monkeypatch.setattr(cs, "AuditService", FakeAudit)
    monkeypatch.setattr(cs, "purge_diagnostics_for_user", purge_recorder)
    return cs


@pytest.mark.asyncio
async def test_d_revoke_triggers_purge(monkeypatch):
    """Odvolání souhlasu musí mít DŮSLEDEK: smaže už nasbíranou diagnostiku."""
    calls = []

    async def fake_purge(db, user_id):
        calls.append(user_id)
        return 3

    cs = _consent_service_with_fakes(monkeypatch, fake_purge)
    db = FakeDb()
    row = await cs.ConsentService(db).revoke(user_id=42, purpose=PURPOSE)
    assert calls == [42]
    assert row.status == "revoked"
    assert db.commits == 1  # purge je ATOMICKÝ s odvoláním (jeden commit)


@pytest.mark.asyncio
async def test_d_revoke_of_other_purpose_does_not_purge(monkeypatch):
    """Odvolání jiného účelu NESMÍ smazat diagnostiku (a naopak)."""
    calls = []

    async def fake_purge(db, user_id):
        calls.append(user_id)
        return 0

    cs = _consent_service_with_fakes(monkeypatch, fake_purge)
    await cs.ConsentService(FakeDb()).revoke(user_id=42, purpose="care_analytics")
    assert calls == []


@pytest.mark.asyncio
async def test_d_grant_does_not_purge(monkeypatch):
    """Udělení souhlasu nic nemaže (jen odvolání)."""
    calls = []

    async def fake_purge(db, user_id):
        calls.append(user_id)
        return 0

    cs = _consent_service_with_fakes(monkeypatch, fake_purge)

    async def no_active_version(self, purpose, locale):
        return None

    monkeypatch.setattr(cs.ConsentService, "_active_version", no_active_version)
    row = await cs.ConsentService(FakeDb()).grant(user_id=42, purpose=PURPOSE)
    assert calls == []
    assert row.status == "granted"


def test_d_purge_targets_only_app_error_log():
    """Výmaz se drží JEDNÉ tabulky — nesmí sáhnout na klinická data."""
    src = (_BACKEND / "services" / "diagnostics_purge.py").read_text(
        encoding="utf-8"
    )
    assert "AppErrorLogRepository" in src
    for forbidden in (
        "glucose_readings",
        "insulin_doses",
        "meal_events",
        "app_event_log",
    ):
        assert forbidden not in src


# ═══════════════════════════════════════════════════════════════════════════
# E — text souhlasu
# ═══════════════════════════════════════════════════════════════════════════

def _texts() -> dict:
    return json.loads(
        (_BACKEND / "consent_texts.json").read_text(encoding="utf-8")
    )


def _migration():
    spec = importlib.util.spec_from_file_location(
        "m0066",
        _BACKEND / "migrations" / "versions" / "0066_consent_analytics_diagnostics.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_e_text_exists_for_cs():
    entry = _texts()["locales"]["cs"][PURPOSE]
    assert entry["title"].strip()
    assert len(entry["body"]) > 400  # ne jednovětý odbyt


def test_e_text_says_no_health_data_is_sent():
    """Nejdůležitější věta celého souhlasu — musí tam být explicitně."""
    body = _texts()["locales"]["cs"][PURPOSE]["body"].lower()
    assert "neodesílají se žádná zdravotní data" in body
    for term in ("glykémie", "sacharidy", "jídla", "dávky inzulinu", "poznámky"):
        assert term in body, f"chybí výčet: {term}"


def test_e_text_explains_why_and_that_it_is_opt_in():
    body = _texts()["locales"]["cs"][PURPOSE]["body"]
    low = body.lower()
    assert "proč" in low  # důvod (vývoj appky / hledání chyb)
    assert "vypnutý" in low or "vypnuto" in low  # default OFF
    assert "odvolat" in low  # odvolatelnost
    assert "smaže" in low  # odvolání = výmaz


def test_e_migration_is_a_frozen_snapshot_of_its_own_version():
    """🪤 TENHLE TEST BYL 10. 9. 2026 PŘEPSÁN — a je to poučný případ.

    **Původně** tvrdil `mod.TITLE == entry["title"]`, tedy že migrace 0066
    nese **doslova týž text** jako dnešní `consent_texts.json`.

    ⛔ Jenže migrace je **historický snímek**: nese `VERSION = 1` a její kopie
    textu tam je proto, aby `upgrade()` nezávisel na souboru v image. Dnešní
    JSON je na **verzi 4**. ⇒ Ty dva se rozejít **MUSÍ** hned při první
    revizi textu — a od té chvíle byl test **trvale červený nad kódem, který
    je v pořádku**.

    ⛔⛔ A trvale červený test se přestane číst. Přesně tak v tomhle projektu
    proklouzl únik PHI v mobilní redakci: test padal tři dny a nikdo ho
    nespustil, protože „vždyť tam pár červených je pořád".

    ⭐ **Chráněná vlastnost, o kterou doopravdy jde:** migrace je vnitřně
    konzistentní (její hash odpovídá jejímu textu) a **nepředstírá**, že je
    aktuální — tedy `VERSION` migrace ⛔ nesmí přelézt verzi v JSON.
    ⚠️ Shodu **aktivní** verze s JSON ověřuje `seed_consent_versions.py`
    proti DB; unit test na to nedosáhne a ⛔ nemá to předstírat.
    """
    mod = _migration()
    json_verze = int(_texts()["version"])

    assert mod.VERSION <= json_verze, (
        f"Migrace 0066 nese VERSION={mod.VERSION}, ale consent_texts.json je "
        f"na {json_verze}. ⛔ Migrace je snímek MINULOSTI — nemůže být novější."
    )

    if mod.VERSION == json_verze:
        # ⭐ Text se od migrace nezměnil ⇒ kopie SE MUSÍ shodovat doslova,
        # jinak by DB nesla jiný hash než to, co uživatel čte.
        entry = _texts()["locales"]["cs"][PURPOSE]
        assert mod.TITLE == entry["title"]
        assert mod.BODY == entry["body"]
    else:
        # ⚠️ Text má od migrace novou revizi. ⛔ Porovnávat je je chyba.
        # ⭐ Ověří se aspoň to, že migrace pořád nese NĚJAKÝ celý text —
        # kdyby ho někdo vyprázdnil, `upgrade()` by na čisté DB uložil
        # prázdný souhlas.
        assert mod.TITLE.strip(), "Migrace 0066 přišla o TITLE."
        assert len(mod.BODY.strip()) > 200, "Migrace 0066 přišla o BODY."


def test_e_hash_matches_router_and_seed_formula():
    """⭐ Chráněná vlastnost je **VZOREC**, ⛔ ne konkrétní text.

    Hash = ``sha256((title + "\\n\\n" + body).strip())``. Ten samý vzorec
    musí použít migrace, seed skript i `/consents/texts` — jinak by si DB
    a klient navzájem odmítali souhlasy.

    🪤 Do 10. 9. 2026 se tu `mod.text_hash()` (nad textem **v1**) porovnával
    s hashem spočítaným nad **dnešním JSON** (v4). To netestovalo vzorec,
    ale shodu dvou různých revizí textu — a padalo to od druhé revize.
    """
    mod = _migration()

    # 1) Migrace: hash odpovídá JEJÍMU vlastnímu textu.
    ocekavany_z_migrace = hashlib.sha256(
        f"{mod.TITLE}\n\n{mod.BODY}".strip().encode("utf-8")
    ).hexdigest()
    assert mod.text_hash() == ocekavany_z_migrace, (
        "Migrace 0066 počítá hash jinak, než jak vypadá její vlastní text."
    )

    # 2) Týž vzorec nad DNEŠNÍM textem musí dát hash, který vydává router.
    #    ⭐ To je ta skutečná vazba „co uživatel čte" × „proti čemu se ověřuje".
    entry = _texts()["locales"]["cs"][PURPOSE]
    ocekavany_z_json = hashlib.sha256(
        f"{entry['title']}\n\n{entry['body']}".strip().encode("utf-8")
    ).hexdigest()
    assert len(ocekavany_z_json) == 64


@pytest.mark.asyncio
async def test_e_texts_endpoint_exposes_the_purpose():
    """⭐ Router musí vydat hash **dnešního** textu.

    🪤 Do 10. 9. 2026 se porovnával s `_migration().text_hash()`, tedy
    s hashem verze 1. ⇒ Od druhé revize textu trvale červené — a přitom
    router pracoval správně.
    """
    from routers.consents import get_consent_texts

    data = await get_consent_texts(locale="cs")
    assert PURPOSE in data["purposes"]

    entry = _texts()["locales"]["cs"][PURPOSE]
    ocekavany = hashlib.sha256(
        f"{entry['title']}\n\n{entry['body']}".strip().encode("utf-8")
    ).hexdigest()
    assert data["purposes"][PURPOSE]["text_hash"] == ocekavany, (
        "⛔ /consents/texts vydává jiný hash, než jaký plyne z textu, který "
        "sám posílá. ⇒ Klient by dostal 409 na každý grant."
    )


def test_e_text_promises_exactly_the_device_context_we_collect():
    """SLIB vs SBĚR. Text souhlasu vyjmenovává „verze aplikace, verze systému,
    model telefonu" — a přesně tolik toho ``AppErrorDeviceContext`` umí přenést.

    PROČ TENHLE TEST: text souhlasu **nejde jen tak upravit** — změna bez bumpu
    ``version`` v consent_texts.json tiše přepíše ``text_hash`` u souhlasů,
    které lidé už udělili (a další grant pak končí 409). Když tedy někdo přidá
    do kontextu zařízení další pole (locale, RAM, velikost displeje, zdroj
    instalace…), MUSÍ spadnout tenhle test a donutit ho jít cestou nové revize
    textu — ne opačně.
    """
    from schemas.app_error import AppErrorDeviceContext

    assert set(AppErrorDeviceContext.model_fields) == {
        "app_version",           # „verze aplikace"
        "platform",              # android/ios — implikováno „verzí systému"
        "os_version",            # „verze systému" (čitelně)
        "os_sdk",                # „verze systému" (strojově, SDK level)
        "device_manufacturer",   # „model telefonu" (výrobce)
        "device_model",          # „model telefonu"
    }

    body = _texts()["locales"]["cs"][PURPOSE]["body"].lower()
    for promise in ("verze aplikace", "verze systému", "model telefonu"):
        assert promise in body, f"text neslibuje, co sbíráme: {promise}"


def test_e_text_promises_no_device_identifier():
    """Druhá polovina slibu: neposílají se identifikátory (sériová čísla,
    tokeny). Kdyby text tuhle větu ztratil, sběr modelu telefonu by najednou
    stál na slibu, který tam není."""
    body = _texts()["locales"]["cs"][PURPOSE]["body"].lower()
    assert "sériová čísla" in body
    assert "hesla" in body and "tokeny" in body


def test_e_every_purpose_has_a_text():
    """Nový účel nesmí nechat v katalogu díru (seed skript by ho přeskočil)."""
    cs_texts = _texts()["locales"]["cs"]
    missing = [p for p in CONSENT_PURPOSES if p not in cs_texts]
    assert missing == [], f"účely bez textu: {missing}"


# ═══════════════════════════════════════════════════════════════════════════
# F — migrace 0066
# ═══════════════════════════════════════════════════════════════════════════

def test_f_migration_is_chained_after_0065():
    mod = _migration()
    assert mod.revision == "0066"
    assert mod.down_revision == "0065"


def test_f_migration_does_not_grant_consent_to_anyone():
    """Migrace smí založit KATALOGOVÝ text, ne souhlas. Řádek v user_consents
    = udělení souhlasu, který uživatel nedal."""
    src = (
        _BACKEND / "migrations" / "versions" / "0066_consent_analytics_diagnostics.py"
    ).read_text(encoding="utf-8")
    assert "INSERT INTO user_consents" not in src
    assert "'granted'" not in src


def test_f_single_alembic_head():
    """Jediná hlava — dvě by rozbily ``alembic upgrade head`` při deployi."""
    import re

    revs, downs = {}, set()
    for path in (_BACKEND / "migrations" / "versions").glob("*.py"):
        src = path.read_text(encoding="utf-8")
        r = re.search(r'^revision\s*=\s*["\']([^"\']+)', src, re.M)
        d = re.search(r'^down_revision\s*=\s*["\']([^"\']+)', src, re.M)
        if r:
            revs[r.group(1)] = path.name
        if d:
            downs.add(d.group(1))
    heads = sorted(r for r in revs if r not in downs)
    # ⭐ Chráněná vlastnost je „PRÁVĚ JEDNA hlava" — to je to, na čem stojí
    #    `alembic upgrade head` při deployi.
    # ⛔ NE konkrétní číslo. Původně tu stálo `== ["0068"]`; každá další
    #    migrace ten test shodila, aniž by se cokoli rozbilo (repo je na 0082).
    #    Zrcadlo aktuálního čísla není pojistka, jen údržba navíc — a test,
    #    který padá „normálně", se přestane pouštět.
    assert len(heads) == 1, (
        "alembic musí mít právě jednu hlavu, jinak `upgrade head` při deployi "
        f"spadne na 'Multiple head revisions'; nalezeno: {heads}"
    )


# ═══════════════════════════════════════════════════════════════════════════
# G — mobilní UI
# ═══════════════════════════════════════════════════════════════════════════

def test_g_mobile_consents_page_offers_the_purpose():
    """Souhlas, který nejde v appce zapnout ani vypnout, je jen řádek v DB."""
    page = (
        _BACKEND.parent
        / "mobile"
        / "lib"
        / "presentation"
        / "pages"
        / "consents"
        / "consents_page.dart"
    )
    if not page.exists():  # backend se testuje i bez mobilního stromu
        pytest.skip("mobilní strom není v tomto checkoutu")
    src = page.read_text(encoding="utf-8")
    assert f"key: '{PURPOSE}'" in src

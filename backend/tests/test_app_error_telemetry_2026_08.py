"""Diagnostická telemetrie chyb (app_error_log, 0065) — regresní sada.

PROČ EXISTUJE
-------------
Sbírat chyby z produkční zdravotnické appky je jednou nohou v PHI. Projekt má
čerstvou zkušenost (AUD8-024), že se do release logů dostávala sériová čísla
pera a CGM hodnoty. Tahle sada je gate, který to hlídá strojově:

  A  ŽÁDNÉ PHI — položka nacpaná glykémií / dávkou / sacharidy / e-mailem /
     sérií projde ingestem tak, že v uloženém řádku po nich není ani stopa
  B  Allowlist `detail` — cokoli mimo message/stack/response_excerpt/context
     se ZAHODÍ (klient nemá jak přidat vlastní pole)
  C  Normalizace endpointu — pryč query (tokeny!) a konkrétní ID
  D  Fingerprint — počítá SERVER, stabilně, a nedá se rozbít klientem
  E  Consent gate — FAIL-CLOSED na `analytics_diagnostics`
  F  Dávkování / idempotence / retry — duplicita není chyba, selhání dávky
     ji celou odmítne (klient ji pošle znovu = offline fronta)
  G  Šifrování — `detail` jde do DB přes encrypt_json (D-02)
  H  Rate limit — zacyklený klient nezaplaví DB

Testy NEVYŽADUJÍ PostgreSQL — DB vrstva je mockovaná (FakeDb) a session-scoped
PG fixture `setup_schema` z conftest.py je pro tento modul přepsána no-op verzí
(stejný vzor jako tests/test_audit_fixes_2026_06.py).

    cd backend && python -m pytest tests/test_app_error_telemetry_2026_08.py -q
"""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from middleware import rate_limit as rl
from repositories.app_error_log_repo import GROUP_COLUMNS, AppErrorLogRepository
from schemas.app_error import (
    AppErrorDeviceContext,
    AppErrorItem,
    AppErrorsBatchCreate,
)
from services.app_error_service import (
    AppErrorService,
    compute_fingerprint,
    normalize_endpoint,
    normalize_screen,
    sanitize_detail,
)
from utils.log_redaction import redact_technical

_BACKEND = Path(__file__).resolve().parents[1]
_MOBILE = _BACKEND.parent / "mobile"


# ── override: vypnout PostgreSQL setup z conftest.py pro tento modul ─────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotřebují DB."""
    yield


# ── fake DB vrstva ───────────────────────────────────────────────────────────
class FakeResult:
    def __init__(self, rows=None):
        self._rows = rows or []

    def fetchall(self):
        return list(self._rows)


class FakeDb:
    """Minimální náhrada AsyncSession pro ingest cestu."""

    def __init__(self, *, inserted=1, raise_on_execute=None):
        self.inserted = inserted
        self.raise_on_execute = raise_on_execute
        self.executed = []
        self.commits = 0
        self.rollbacks = 0

    async def execute(self, stmt):
        if self.raise_on_execute is not None:
            raise self.raise_on_execute
        self.executed.append(stmt)
        return FakeResult([(i,) for i in range(self.inserted)])

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


def _item(**over) -> AppErrorItem:
    base = dict(
        occurred_at=datetime.now(timezone.utc),
        source="http",
        severity="error",
        error_kind="DioException.badResponse",
        error_code="http_422",
        http_status=422,
        http_method="post",
        endpoint="/api/v1/insulin/doses/",
        screen="Bolus Calculator",
        app_version="1.0.0+1",
        platform="android",
        os_version="Android 15 (API 35)",
        device_model="Pixel 8",
        occurrence_count=1,
        detail={"message": "boom", "stack": "#0 foo (bar.dart:1:2)"},
        idempotency_key="idem-1",
    )
    base.update(over)
    return AppErrorItem(**base)


# ═══════════════════════════════════════════════════════════════════════════
# A — ŽÁDNÉ PHI
# ═══════════════════════════════════════════════════════════════════════════

# Řetězce, které NESMÍ přežít cestu do DB. Každý je reálný tvar, jaký se
# v appce vyskytuje (česká hláška ze serveru, tělo 422, log driveru pera).
PHI_NEEDLES = [
    "3.2",              # glykémie mmol/L
    "4,5",              # dávka inzulínu
    "45",               # sacharidy v gramech
    "pacient-a@example.test",
    "ABC123456789",     # sériové číslo pera
    "900101/1234",      # rodné číslo
    "776123456",        # telefon
]


def test_a_phi_never_reaches_the_stored_row():
    """Položka nacpaná PHI → v uloženém řádku po něm není stopa.

    KLINICKÝ/PRÁVNÍ VÝZNAM: tohle je celý slib „logujeme chyby, ne pacienta".
    Kontroluje se CELÝ serializovaný řádek, ne jen jedno pole — aby se PHI
    nemohlo schovat do error_kind, endpointu ani device_model.
    """
    svc = AppErrorService(FakeDb())
    row = svc.build_row(
        _item(
            error_kind="Exception: glykemie 3.2 mmol/L mimo rozsah",
            error_code="bg_3.2",
            endpoint="/api/v1/glucose/readings/?token=eyJabcdefghijkl.x.y&email=pacient-a@example.test",
            device_model="Pixel 8 serial=ABC123456789",
            os_version="Android 15",
            detail={
                "message": "Dávku 4,5 j. nelze uložit — sacharidy 45 g",
                "stack": "#0 InsulinRepo.save (package:mobile/insulin_repo.dart:120:5)",
                "response_excerpt": '{"detail":"Glykémii 3.2 nelze uložit"}',
                "context": "user pacient-a@example.test, rc 900101/1234, tel 776123456",
            },
        ),
        user_id=1,
    )
    assert row is not None
    # ⚠️ `occurred_at` (časové razítko) a `fingerprint` (sha256 hex) jsou
    # STROJOVĚ generované řady číslic — krátká jehla („45", „3.2") se v nich
    # potká náhodou (~1× z pěti běhů) a neznamenala by nic. Ze scanu je proto
    # vyřazujeme: PHI se může schovat jen do polí, která nesou text od klienta.
    scanned = {
        k: v for k, v in row.items() if k not in ("occurred_at", "fingerprint")
    }
    blob = json.dumps(scanned, default=str, ensure_ascii=False)
    # Totéž platí pro otisk sériového čísla `sn#a3f1c2d4` — je to VÝSLEDEK
    # redakce (série se do něj právě schovala), ne únik.
    blob = re.sub(r"sn#[0-9a-f]+", "sn#<hash>", blob)
    for needle in PHI_NEEDLES:
        assert needle not in blob, f"PHI uniklo do řádku: {needle!r} in {blob!r}"
    # …a přitom TECHNICKÁ hodnota (kvůli které to celé je) zůstala.
    assert "insulin_repo.dart:120:5" in blob
    assert row["endpoint"] == "/api/v1/glucose/readings/"


def test_a_stack_trace_survives_redaction():
    """Redakce nesmí zničit stack trace — to je to nejcennější, co posíláme.
    Čísla řádků u souborů s klinickým názvem (`insulin_dose…dart:120`) se
    NESMÍ splést s dávkou inzulínu."""
    stack = (
        "#0 InsulinDoseRepository.save "
        "(package:mobile/lib/data/insulin_dose_repository.dart:120:5)\n"
        "#1 GlucoseBloc._onLoad (package:mobile/lib/glucose_bloc.dart:42:11)"
    )
    out = redact_technical(stack)
    assert "insulin_dose_repository.dart:120:5" in out
    assert "glucose_bloc.dart:42:11" in out


def test_a_http_error_body_with_czech_message_is_kept_but_values_are_not():
    """Česká hláška z těla 422 je přesně to, kvůli čemu půl hodiny hádal —
    text si necháme, čísla (potenciální glykémie/dávka) ne."""
    detail = sanitize_detail(
        {"response_excerpt": '{"detail":"Glykémie 3.2 mmol/L je mimo povolený rozsah"}'}
    )
    assert detail is not None
    text = detail["response_excerpt"]
    assert "mimo povolený rozsah" in text  # důvod chyby zůstal čitelný
    assert "3.2" not in text


# ═══════════════════════════════════════════════════════════════════════════
# B — allowlist `detail`
# ═══════════════════════════════════════════════════════════════════════════

def test_b_detail_drops_everything_outside_allowlist():
    """Strukturální pojistka: klient NEMÁ JAK přidat vlastní pole. I kdyby
    poslal `{"glucose": "3.2"}`, do DB se to nedostane."""
    out = sanitize_detail(
        {
            "message": "ok",
            "glucose": "3.2",
            "meal_name": "Rizoto s kuřetem",
            "note": "cítím se blbě",
            "user_email": "pacient-a@example.test",
        }
    )
    assert out == {"message": "ok"}


def test_b_detail_values_are_coerced_and_capped():
    """Vnořená struktura ani nekonečný blob neprojdou (strop délky)."""
    out = sanitize_detail({"stack": "x" * 50_000, "message": {"nested": "value"}})
    assert len(out["stack"]) <= 4000
    assert isinstance(out["message"], str)


def test_b_empty_detail_becomes_none():
    assert sanitize_detail({}) is None
    assert sanitize_detail(None) is None
    assert sanitize_detail({"unknown": "x"}) is None


# ═══════════════════════════════════════════════════════════════════════════
# C — normalizace endpointu
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize(
    "raw,expected",
    [
        ("/api/v1/meal-events/8123", "/api/v1/meal-events/{id}"),
        ("https://glucobite.example/api/v1/glucose/readings/?since=2026-08-01",
         "/api/v1/glucose/readings/"),
        ("/api/v1/report/aa11bb22-cc33-dd44-ee55-ff6677889900",
         "/api/v1/report/{id}"),
        ("/report/deadbeefdeadbeefdeadbeef", "/report/{id}"),
        ("api/v1/foo", "/api/v1/foo"),
        (None, None),
        ("", None),
    ],
)
def test_c_endpoint_is_templated_and_query_is_dropped(raw, expected):
    """Query string veze tokeny a datumy (a tříští agregaci); konkrétní ID
    jsou identifikátory záznamů. Obojí ven."""
    assert normalize_endpoint(raw) == expected


def test_c_screen_is_slugified():
    assert normalize_screen("Bolus Calculator") == "bolus_calculator"
    assert normalize_screen("  Deník / jídla ") == "den_k_j_dla"
    assert normalize_screen(None) is None


# ═══════════════════════════════════════════════════════════════════════════
# D — fingerprint
# ═══════════════════════════════════════════════════════════════════════════

def test_d_fingerprint_groups_same_error_and_splits_different_one():
    a = compute_fingerprint("DioException", "http_422", 422, "/api/v1/x", "s")
    b = compute_fingerprint("DioException", "http_422", 422, "/api/v1/x", "s")
    c = compute_fingerprint("DioException", "http_500", 500, "/api/v1/x", "s")
    assert a == b and a != c
    assert len(a) == 32


def test_d_fingerprint_is_computed_by_server_not_client():
    """Klient fingerprint vůbec neposílá (schéma ho nemá) — kdyby ho poslal,
    server ho ignoruje. Jinak by starý/rozbitý APK rozbil skupiny v dohledu."""
    assert "fingerprint" not in AppErrorItem.model_fields
    svc = AppErrorService(FakeDb())
    row = svc.build_row(_item(), user_id=1)
    assert row["fingerprint"] == compute_fingerprint(
        row["error_kind"], row["error_code"], row["http_status"],
        row["endpoint"], row["screen"],
    )


# ═══════════════════════════════════════════════════════════════════════════
# E — consent gate (FAIL-CLOSED)
# ═══════════════════════════════════════════════════════════════════════════

def test_e_purpose_key_is_exactly_analytics_diagnostics():
    """Přesný klíč účelu — dohodnutý kontrakt s consent změnou. Kdyby se
    přejmenoval, sběr musí přestat fungovat (a tenhle test spadnout)."""
    from utils.diagnostics_consent import ANALYTICS_DIAGNOSTICS_PURPOSE

    assert ANALYTICS_DIAGNOSTICS_PURPOSE == "analytics_diagnostics"


@pytest.mark.asyncio
async def test_e_gate_blocks_when_consent_missing(monkeypatch):
    """Bez souhlasu 403 a NIC se neuloží."""
    import utils.diagnostics_consent as gate
    from fastapi import HTTPException

    class FakeConsentService:
        def __init__(self, db):
            pass

        async def has_consent(self, user_id, purpose):
            assert purpose == "analytics_diagnostics"
            return False

    monkeypatch.setattr(gate, "ConsentService", FakeConsentService)
    with pytest.raises(HTTPException) as exc:
        await gate.require_diagnostics_consent(
            current_user=SimpleNamespace(id=1), db=object()
        )
    assert exc.value.status_code == 403
    assert exc.value.detail == "consent_required:analytics_diagnostics"


@pytest.mark.asyncio
async def test_e_gate_is_fail_closed_when_consent_state_is_unknown(monkeypatch):
    """Když stav souhlasu NEJDE zjistit (výpadek DB, chybějící tabulka),
    NEODESÍLÁ se — soukromí má přednost před telemetrií."""
    import utils.diagnostics_consent as gate
    from fastapi import HTTPException

    class ExplodingConsentService:
        def __init__(self, db):
            pass

        async def has_consent(self, user_id, purpose):
            raise RuntimeError("db down")

    monkeypatch.setattr(gate, "ConsentService", ExplodingConsentService)
    assert await gate.has_diagnostics_consent(object(), 1) is False
    with pytest.raises(HTTPException):
        await gate.require_diagnostics_consent(
            current_user=SimpleNamespace(id=1), db=object()
        )


@pytest.mark.asyncio
async def test_e_gate_passes_when_consent_granted(monkeypatch):
    import utils.diagnostics_consent as gate

    class GrantedConsentService:
        def __init__(self, db):
            pass

        async def has_consent(self, user_id, purpose):
            return True

    monkeypatch.setattr(gate, "ConsentService", GrantedConsentService)
    assert (
        await gate.require_diagnostics_consent(
            current_user=SimpleNamespace(id=1), db=object()
        )
        is None
    )


def test_e_ingest_route_is_wired_to_the_gate():
    """Regrese: kdyby někdo dependency z routy odstranil, sběr by běžel bez
    souhlasu. Kontrolujeme to staticky na definici routy."""
    from routers.app_errors import router
    from utils.diagnostics_consent import require_diagnostics_consent

    post_routes = [
        r for r in router.routes
        if "POST" in getattr(r, "methods", set()) and r.path == "/app-errors"
    ]
    assert post_routes, "POST /app-errors route chybí"
    deps = [d.call for d in post_routes[0].dependant.dependencies]
    assert require_diagnostics_consent in deps


def test_e_gate_does_not_depend_on_consent_enforced_flag():
    """Diagnostika je opt-in NAD RÁMEC globálního `consent_enforced` — gate se
    na ten flag nesmí vůbec ptát (jinak by se sběr rozjel sám od sebe)."""
    import inspect

    import utils.diagnostics_consent as gate

    src = inspect.getsource(gate)
    assert "consent_enforced" not in src.split('"""', 2)[-1]


# ═══════════════════════════════════════════════════════════════════════════
# F — dávkování, idempotence, retry (offline fronta)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_f_batch_accepts_and_counts(monkeypatch):
    db = FakeDb(inserted=2)
    svc = AppErrorService(db)
    monkeypatch.setattr(
        AppErrorLogRepository, "create_batch_bulk",
        lambda self, rows: _async(len(rows)),
    )
    accepted, dup, rejected = await svc.create_batch(
        [_item(idempotency_key="a"), _item(idempotency_key="b")], user_id=1
    )
    assert (accepted, dup, rejected) == (2, 0, [])
    assert db.commits == 1


@pytest.mark.asyncio
async def test_f_duplicate_keys_are_duplicates_not_errors(monkeypatch):
    """Retry téže dávky (offline fronta poslala dvakrát) NESMÍ být chyba —
    jinak by klient frontu nikdy neuklidil."""
    monkeypatch.setattr(
        AppErrorLogRepository, "create_batch_bulk",
        lambda self, rows: _async(len(rows)),
    )
    svc = AppErrorService(FakeDb())
    accepted, dup, rejected = await svc.create_batch(
        [_item(idempotency_key="same"), _item(idempotency_key="same")], user_id=1
    )
    assert accepted == 1 and dup == 1 and rejected == []


@pytest.mark.asyncio
async def test_f_conflict_in_db_is_reported_as_duplicate(monkeypatch):
    """ON CONFLICT DO NOTHING vrátí míň řádků → rozdíl je duplicate."""
    monkeypatch.setattr(
        AppErrorLogRepository, "create_batch_bulk", lambda self, rows: _async(1)
    )
    svc = AppErrorService(FakeDb())
    accepted, dup, rejected = await svc.create_batch(
        [_item(idempotency_key="a"), _item(idempotency_key="b")], user_id=1
    )
    assert accepted == 1 and dup == 1 and rejected == []


@pytest.mark.asyncio
async def test_f_failed_batch_rolls_back_and_rejects_all(monkeypatch):
    """Selhání statementu (chybí šifrovací klíč / výpadek DB) → rollback,
    žádný commit a VŠECHNY položky odmítnuté → klient je pošle znovu."""
    def _boom(self, rows):
        raise RuntimeError("FieldCryptoError")

    monkeypatch.setattr(AppErrorLogRepository, "create_batch_bulk", _boom)
    db = FakeDb()
    svc = AppErrorService(db)
    accepted, dup, rejected = await svc.create_batch(
        [_item(idempotency_key="a"), _item(idempotency_key="b")], user_id=1
    )
    assert accepted == 0
    assert len(rejected) == 2
    assert db.rollbacks == 1 and db.commits == 0


def test_f_batch_size_is_capped():
    """Strop dávky — jeden request nesmí přivézt neomezený blob."""
    with pytest.raises(Exception):
        AppErrorsBatchCreate(errors=[_item(idempotency_key=str(i)) for i in range(201)])


def test_f_repeated_error_is_coalesced_by_occurrence_count():
    """Zacyklený retry nevyrobí tisíce řádků — klient opakování slučuje do
    `occurrence_count` a schéma i server hodnotu ostropují."""
    svc = AppErrorService(FakeDb())
    row = svc.build_row(_item(occurrence_count=10_000), user_id=1)
    assert row["occurrence_count"] == 10_000
    # Nad strop schéma nepustí vůbec (nafouknutí čísla = nafouknutí statistik).
    with pytest.raises(Exception):
        _item(occurrence_count=999_999)


def test_f_broken_clock_does_not_hide_the_row(monkeypatch):
    """Telefon s rozbitými hodinami (rok 2031) by se schoval mimo každé
    časové okno — přišpendlíme ho na „teď", ale řádek NEZAHODÍME."""
    svc = AppErrorService(FakeDb())
    future = datetime.now(timezone.utc) + timedelta(days=365)
    row = svc.build_row(_item(occurred_at=future), user_id=1)
    assert row["occurred_at"] <= datetime.now(timezone.utc) + timedelta(minutes=1)


def test_f_unknown_enums_fall_back_instead_of_500():
    """Neznámý zdroj/severita/platforma ze starého APK nesmí shodit ingest."""
    svc = AppErrorService(FakeDb())
    row = svc.build_row(
        _item(source="martian", severity="critical", platform="symbian",
              http_method="TRACE"),
        user_id=1,
    )
    assert row["source"] == "manual"
    assert row["severity"] == "error"
    assert row["platform"] == "unknown"
    assert row["http_method"] is None


def test_f_empty_error_kind_is_rejected_not_stored():
    svc = AppErrorService(FakeDb())
    assert svc.build_row(_item(error_kind="   "), user_id=1) is None


# ═══════════════════════════════════════════════════════════════════════════
# G — šifrování volného textu (D-02)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_g_detail_is_encrypted_before_insert(monkeypatch):
    """`detail` (zpráva/stack/tělo odpovědi) jde do DB šifrovaný — přesně jako
    app_event_log.payload. Typované sloupce zůstávají plaintext, jinak by
    nešla agregace „co se nejčastěji rozbíjí"."""
    import repositories.app_error_log_repo as repo_mod

    seen = []

    def fake_encrypt(value):
        seen.append(value)
        return None if value is None else {"_enc": "gAAAAA-token"}

    monkeypatch.setattr(repo_mod, "encrypt_json", fake_encrypt)
    db = FakeDb(inserted=1)
    repo = AppErrorLogRepository(db)
    svc = AppErrorService(db)
    row = svc.build_row(_item(), user_id=1)
    count = await repo.create_batch_bulk([row])

    assert count == 1
    assert seen and seen[0]["message"] == "boom"  # plaintext šel JEN do encryptu
    stmt = db.executed[0]
    compiled = str(stmt.compile(compile_kwargs={"literal_binds": False}))
    assert "app_error_log" in compiled
    assert "ON CONFLICT" in compiled.upper()


def test_g_field_crypto_roundtrip(monkeypatch):
    """Sanity: obálka {"_enc": token} se dešifruje zpět na původní dict."""
    from cryptography.fernet import Fernet

    import utils.field_crypto as fc

    fernet = Fernet(Fernet.generate_key())
    monkeypatch.setattr(fc, "_fernet", lambda: fernet)
    enc = fc.encrypt_json({"message": "boom", "stack": "#0 x"})
    assert set(enc.keys()) == {"_enc"} and enc["_enc"].startswith("gAAAAA")
    assert fc.decrypt_json(enc) == {"message": "boom", "stack": "#0 x"}


# ═══════════════════════════════════════════════════════════════════════════
# I — kontrakt s mobilem
# ═══════════════════════════════════════════════════════════════════════════

def test_i_payload_from_mobile_is_accepted_as_is():
    """Doslovný payload, jaký staví `ErrorTelemetry._buildEntry` na mobilu.

    Flutter v sandboxu není, takže tvar kontraktu hlídá aspoň tenhle test —
    kdyby se schéma rozešlo s klientem, celá featura tiše zmlkne (server by
    vracel 422 a fronta by se cyklila).
    """
    payload = {
        'errors': [
            {
                'occurred_at': '2026-08-03T10:00:00.000Z',
                'source': 'http',
                'severity': 'warning',
                'error_kind': 'DioException.badResponse.422',
                'error_code': 'http_422',
                'http_status': 422,
                'http_method': 'POST',
                'endpoint': '/api/v1/insulin/doses/',
                'screen': 'bolus_calculator',
                'app_version': '1.0.0+1',
                'platform': 'android',
                'os_version': 'Android 15 (API 35)',
                'occurrence_count': 3,
                'detail': {
                    'message': 'Http status error [422]',
                    'stack': '#0 foo (bar.dart:1:2)',
                    'response_excerpt': 'Neplatná hodnota',
                    'context': 'path=fgs',
                },
                'idempotency_key': '0f2a5c1e-1111-4222-8333-444455556666',
            }
        ]
    }
    batch = AppErrorsBatchCreate(**payload)
    svc = AppErrorService(FakeDb())
    row = svc.build_row(batch.errors[0], user_id=1)
    assert row is not None
    assert row["http_status"] == 422
    assert row["screen"] == "bolus_calculator"
    assert row["occurrence_count"] == 3
    assert row["detail"]["context"] == "path=fgs"


def test_i_payload_without_optional_fields_is_accepted():
    """Background isolát nezná obrazovku ani HTTP kontext — musí projít."""
    batch = AppErrorsBatchCreate(
        errors=[
            {
                'occurred_at': '2026-08-03T10:00:00.000Z',
                'source': 'background',
                'severity': 'error',
                'error_kind': 'llu_relogin_failed',
                'app_version': '1.0.0+1',
                'platform': 'android',
                'os_version': 'Android 15',
                'occurrence_count': 1,
                'idempotency_key': 'abc',
            }
        ]
    )
    row = AppErrorService(FakeDb()).build_row(batch.errors[0], user_id=1)
    assert row["screen"] is None and row["endpoint"] is None
    assert row["detail"] is None


# ═══════════════════════════════════════════════════════════════════════════
# H — rate limit
# ═══════════════════════════════════════════════════════════════════════════

def test_h_rate_limit_stops_a_looping_client(monkeypatch):
    """Zacyklený klient (retry smyčka hlásící vlastní selhání) narazí na 429
    dřív, než zaplaví DB. Legitimní naval z offline fronty se do 12 dávek
    (= až 2400 chyb) za minutu vejde."""
    from fastapi import HTTPException

    monkeypatch.setattr(rl, "_ENABLED", True)
    request = SimpleNamespace(
        headers={"x-forwarded-for": "203.0.113.77"},
        client=SimpleNamespace(host="203.0.113.77"),
    )
    for _ in range(12):
        rl.app_errors_rate_limit(request)
    with pytest.raises(HTTPException) as exc:
        rl.app_errors_rate_limit(request)
    assert exc.value.status_code == 429


# ═══════════════════════════════════════════════════════════════════════════
# J — KONTEXT ZAŘÍZENÍ (model / OS / verze APK) BEZ IDENTIFIKÁTORU
# ═══════════════════════════════════════════════════════════════════════════
#
# Bez modelu telefonu a verze systému nejde odpovědět na „padá to jen na
# Samsungu?" a „rozbilo se to od Androidu 15?" — a právě druhá otázka stála
# noci bez alarmů (Android 15 ořízl foreground službu). Kontext se proto sbírá.
#
# Riziko je zřejmé: „informace o zařízení" je zkratka k identifikátoru
# (androidId, IMEI, sériové číslo, hostname = často jméno majitele). Tahle
# sekce hlídá, že se posílají JEN kategorické údaje.

DEVICE_ID_NEEDLES = [
    "androidId",
    "serialNumber",
    "identifierForVendor",
    "localHostname",
    "advertisingId",
]

# API, která by sice identifikátor nebyla, ale text souhlasu je NESLIBUJE
# (viz test_e_text_promises_exactly_the_device_context_we_collect).
NOT_PROMISED_NEEDLES = [
    "installerStore",
    "isPhysicalDevice",
    "physicalRamSize",
    "availableRamSize",
    "securityPatch",
    "systemFeatures",
]


def _dart_code(path: Path) -> str:
    """Zdroják bez celořádkových komentářů — hledáme VOLÁNÍ, ne dokumentaci
    (v komentářích je naopak vysvětlené, proč se ta API číst nesmí)."""
    return "\n".join(
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if not line.strip().startswith("//")
    )


def _device(**over) -> AppErrorDeviceContext:
    base = dict(
        app_version="1.2.3+45",
        platform="android",
        os_version="Android 15 (SDK 35)",
        os_sdk=35,
        device_manufacturer="samsung",
        device_model="samsung SM-S911B",
    )
    base.update(over)
    return AppErrorDeviceContext(**base)


def test_j_batch_device_context_lands_in_every_row():
    """Kontext přijde JEDNOU za dávku (ne u každé chyby — opakování se slučuje),
    server ho rozkopíruje do řádků, aby šel použít v GROUP BY."""
    svc = AppErrorService(FakeDb())
    row = svc.build_row(
        _item(app_version="unknown", os_version=None, device_model=None),
        user_id=1,
        device=_device(),
    )
    assert row["device_model"] == "samsung SM-S911B"
    assert row["device_manufacturer"] == "samsung"
    assert row["os_version"] == "Android 15 (SDK 35)"
    assert row["os_sdk"] == 35
    assert row["app_version"] == "1.2.3+45"
    assert row["platform"] == "android"


def test_j_item_app_version_wins_over_batch_context():
    """Chyba zapsaná do fronty PŘED aktualizací APK se může odeslat až po ní.
    Kdyby ji přebila verze z dávky, odpověď na „od které verze se to rozbilo"
    by lhala — a to je jedna z hlavních otázek celé telemetrie."""
    svc = AppErrorService(FakeDb())
    row = svc.build_row(
        _item(app_version="1.0.0+1"), user_id=1, device=_device(app_version="1.2.3+45")
    )
    assert row["app_version"] == "1.0.0+1"


def test_j_missing_device_context_is_not_an_error():
    """Starý APK (ani nový, kterému se kontext nepodařilo zjistit) kontext
    neposílá. Chyba je cennější než její kontext → řádek musí projít."""
    svc = AppErrorService(FakeDb())
    row = svc.build_row(_item(device_model=None, os_version=None), user_id=1)
    assert row is not None
    assert row["device_model"] is None
    assert row["device_manufacturer"] is None
    assert row["os_sdk"] is None
    assert row["platform"] == "android"


def test_j_device_identifier_cannot_reach_the_row():
    """⛔ JÁDRO OCHRANY SOUKROMÍ. I kdyby klient (starý, rozbitý, cizí) poslal
    do kontextu identifikátor zařízení, schéma má PEVNÝ seznam polí — cokoli
    navíc se zahodí ještě před service vrstvou a do DB se nedostane."""
    hostile = {
        "app_version": "1.2.3+45",
        "platform": "android",
        "os_version": "Android 15 (SDK 35)",
        "os_sdk": 35,
        "device_manufacturer": "samsung",
        "device_model": "samsung SM-S911B",
        # ↓ nic z tohohle nesmí projít
        "android_id": "9774d56d682e549c",
        "androidId": "9774d56d682e549c",
        "serial_number": "R5CT30ABCDE",
        "imei": "490154203237518",
        "identifier_for_vendor": "6F3A2C1E-1111-4222-8333-444455556666",
        "hostname": "Janin-Pixel",
        "device_name": "Janičin telefon",
        "advertising_id": "38400000-8cf0-11bd-b23e-10b96e40000d",
    }
    device = AppErrorDeviceContext(**hostile)
    assert set(device.model_dump()) == {
        "app_version", "platform", "os_version", "os_sdk",
        "device_manufacturer", "device_model",
    }

    row = AppErrorService(FakeDb()).build_row(_item(), user_id=1, device=device)
    blob = json.dumps(row, default=str, ensure_ascii=False)
    for needle in (
        "9774d56d682e549c", "R5CT30ABCDE", "490154203237518",
        "6F3A2C1E", "Janin-Pixel", "Janičin", "38400000-8cf0",
    ):
        assert needle not in blob, f"identifikátor zařízení uniklo: {needle!r}"


def test_j_device_fields_go_through_redaction_and_caps():
    """Kontext zařízení není výjimka z redakce — projde stejnou vrstvou jako
    volný text (a tvrdým stropem délky sloupce)."""
    svc = AppErrorService(FakeDb())
    # `model_construct` OBCHÁZÍ validaci schématu schválně — dokazujeme, že
    # poslední obranná linie je service vrstva, ne max_length v Pydanticu
    # (starý/rozbitý klient si schéma nepřečte).
    hostile_device = AppErrorDeviceContext.model_construct(
        app_version="1.2.3+45",
        platform="android",
        os_version="Android 15 " + "x" * 200,
        os_sdk=35,
        device_manufacturer="GOOGLE",
        device_model="Pixel 8 serial=ABC123456789",
    )
    row = svc.build_row(_item(device_model=None), user_id=1, device=hostile_device)
    assert "ABC123456789" not in row["device_model"]
    # Výrobce se normalizuje na malá písmena, ať se skupiny netříští.
    assert row["device_manufacturer"] == "google"
    assert len(row["os_version"]) <= 60


def test_j_nonsense_sdk_is_dropped_not_stored():
    """SDK level je malé kladné číslo; nesmysl se zahodí místo pádu ingestu."""
    svc = AppErrorService(FakeDb())
    for bad in (0, -5, 100_000):
        device = _device().model_copy(update={"os_sdk": bad})
        row = svc.build_row(_item(), user_id=1, device=device)
        assert row["os_sdk"] is None, bad
    # A hodnota mimo rozsah schématu neprojde vůbec.
    with pytest.raises(Exception):
        AppErrorDeviceContext(os_sdk=100_000)


@pytest.mark.asyncio
async def test_j_create_batch_passes_device_to_every_row(monkeypatch):
    seen: list[dict] = []

    def _capture(self, rows):
        seen.extend(rows)
        return _async(len(rows))

    monkeypatch.setattr(AppErrorLogRepository, "create_batch_bulk", _capture)
    svc = AppErrorService(FakeDb())
    await svc.create_batch(
        [_item(idempotency_key="a"), _item(idempotency_key="b")],
        user_id=1,
        device=_device(),
    )
    assert len(seen) == 2
    assert all(r["device_manufacturer"] == "samsung" for r in seen)


def test_j_aggregation_keys_cover_device_questions():
    """Celý smysl kontextu je, že se podle něj dá AGREGOVAT. Kdyby chyběl
    grupovací klíč (nebo ho nepustil validátor v routě), data by se sbírala
    zbytečně."""
    for key in ("device", "manufacturer", "os", "os_sdk", "platform"):
        assert key in GROUP_COLUMNS

    src = (_BACKEND / "routers" / "app_errors.py").read_text(encoding="utf-8")
    for key in GROUP_COLUMNS:
        assert f"|{key}" in src or f"^({key}" in src, f"group_by={key} routa nepustí"


# ── J: kontrakt s mobilem (Flutter v sandboxu není → statická kontrola) ──────

def test_j_mobile_device_context_never_reads_an_identifier():
    """⛔ Na telefonu je nejjednodušší cesta k modelu zároveň cestou
    k identifikátoru. `Platform.localHostname` vrací jméno telefonu zadané
    uživatelem („Janin Pixel") — tedy identifikátor OSOBY. Tenhle test hlídá,
    že se žádné takové API v cestě telemetrie nevolá."""
    path = _MOBILE / "lib" / "core" / "services" / "device_context.dart"
    if not path.exists():
        pytest.skip("mobilní strom není v tomto checkoutu")
    code = _dart_code(path)
    for needle in DEVICE_ID_NEEDLES:
        assert needle not in code, f"identifikátor zařízení v kódu: {needle}"
    assert not re.search(r"\bimei\b", code, re.IGNORECASE)
    for needle in NOT_PROMISED_NEEDLES:
        assert needle not in code, (
            f"{needle} text souhlasu neslibuje — přidání vyžaduje NOVOU revizi "
            "textu (consent_texts.json → version), ne jen řádek v kódu"
        )


def test_j_mobile_sends_device_context_per_batch_not_per_error():
    """Kontrakt tvaru payloadu: `device` visí na DÁVCE, ne na položce (jinak by
    se u každého záznamu opakovalo totéž) a staví ho `DeviceContext`."""
    path = _MOBILE / "lib" / "core" / "services" / "error_telemetry.dart"
    if not path.exists():
        pytest.skip("mobilní strom není v tomto checkoutu")
    code = _dart_code(path)
    assert "'device': device" in code
    assert "DeviceContext" in code
    for needle in DEVICE_ID_NEEDLES:
        assert needle not in code, f"identifikátor zařízení v kódu: {needle}"


def test_j_mobile_payload_with_device_is_accepted_as_is():
    """Doslovný payload, jaký mobil odesílá po doplnění kontextu zařízení.
    Kdyby se schéma rozešlo s klientem, server by vracel 422 a fronta by se
    cyklila (featura tiše zmlkne)."""
    payload = {
        'errors': [
            {
                'occurred_at': '2026-08-03T10:00:00.000Z',
                'source': 'background',
                'severity': 'error',
                'error_kind': 'fgs_service_died',
                'error_code': 'bg_service_dead',
                'app_version': '1.0.0+1',
                'platform': 'android',
                'occurrence_count': 2,
                'idempotency_key': '0f2a5c1e-2222-4222-8333-444455556666',
            }
        ],
        'device': {
            'app_version': '1.0.0+1',
            'platform': 'android',
            'os_version': 'Android 15 (SDK 35)',
            'os_sdk': 35,
            'device_manufacturer': 'samsung',
            'device_model': 'samsung SM-S911B',
        },
    }
    batch = AppErrorsBatchCreate(**payload)
    row = AppErrorService(FakeDb()).build_row(
        batch.errors[0], user_id=1, device=batch.device
    )
    assert row["device_model"] == "samsung SM-S911B"
    assert row["os_sdk"] == 35
    assert row["app_version"] == "1.0.0+1"


# ── helpers ─────────────────────────────────────────────────────────────────
async def _async(value):
    return value

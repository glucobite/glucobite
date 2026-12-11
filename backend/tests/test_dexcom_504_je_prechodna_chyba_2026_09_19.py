"""⭐ Dexcom: HTTP 504 (a jeho sourozenci) je PŘECHODNÁ chyba — backlog #83.

PROČ EXISTUJE
-------------
13. 9. 2026 17:44 přišel z Dexcomu HTTP 504 s holým tělem ``error code: 504``
(⛔ ne JSON — odpověděla brána, ne Share API). Poller ho zapsal jako
``dexcom.fetch_failed … transient=False`` ⇒ ``logger.error`` ⇒ řádek v
``app_error_log`` ⇒ kandidát na poplach na telefon. Přitom jediné správné
chování je *počkat na další tik* — a to poller dělal, jen o tom křičel.

🪤 PAST, KVŮLI KTERÉ TO VZNIKLO: pydexcom (>= 0.5) ⛔ nikdy nepustí ven
``requests.HTTPError`` ani ``JSONDecodeError``. Obojí přebalí do vlastního
``ServerError`` (``dexcom.py::_post``), takže na výjimce, kterou chytíme,
⛔ NENÍ stavový kód — ten je o patro níž v ``__cause__``. Seznam „přechodných"
jmen výjimek v pollleru na ``ServerError`` nepamatoval a spadlo to do ERROR.

CO TAHLE SADA HLÍDÁ
-------------------
  A  Skutečná výjimka z pydexcomu pro 504/502/503/429 (holé tělo) → přechodná
  B  JSON chyba s 5xx (``{'status': 500}``, produkce 11. 9.) → přechodná
  C  Špatné heslo, neznámý kód, 403 na loginu → ⛔ ZŮSTÁVÁ trvalé (ERROR)
  D  Celá cesta ``sync_from_db``: warning + ``telemetry=False`` + ⛔ ne ERROR,
     spojení se ⛔ neodepisuje, návrat je pořád ``{"status": "error"}``

⭐ Výjimky se ⛔ NESKLÁDAJÍ ručně — vyrábí je opravdový ``Dexcom._post`` nad
podvrženou ``requests.Response``. Kdyby pydexcom změnil, jak chyby balí,
tenhle test to řekne (a přesně to má říct).

Testy NEVYŽADUJÍ PostgreSQL.

    cd backend && python -m pytest \
        tests/test_dexcom_504_je_prechodna_chyba_2026_09_19.py -q
"""
import json
from types import SimpleNamespace

import pytest
import requests
from cryptography.fernet import Fernet
from pydexcom import Dexcom
from pydexcom.errors import AccountError, ServerError

from services import dexcom_share_service as svc
from services.dexcom_share_service import DexcomShareService

# Doslovný tvar z produkčního logu 13. 9. 2026 („JSON decode error: error code: 504").
GATEWAY_BODY_504 = b"error code: 504"


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotřebují DB."""
    yield


# ── Výroba skutečné pydexcom výjimky ──────────────────────────────────────────

def _response(status: int, body: bytes) -> requests.Response:
    r = requests.Response()
    r.status_code = status
    r._content = body
    r.encoding = "utf-8"
    r.url = "https://shareous1.dexcom.com/ShareWebServices/Services/x"
    r.reason = "test"
    return r


def _pydexcom_error(status: int, body: bytes) -> BaseException:
    """Nechá opravdový ``Dexcom._post`` přebalit odpověď — ⛔ žádné ruční
    ``ServerError(...)``, jinak by test hlídal MOJI představu o pydexcomu."""
    client = object.__new__(Dexcom)  # bez __init__ = bez loginu
    client._session = SimpleNamespace(post=lambda *a, **k: _response(status, body))
    client._base_url = "https://shareous1.dexcom.com/ShareWebServices/Services"
    with pytest.raises(Exception) as info:
        client._post("/General/LoginPublisherAccountById")
    return info.value


# ═══════════════════════════════════════════════════════════════════════════
# A — brána odpověděla místo Share API (holé tělo, ⛔ ne JSON)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("status", [504, 502, 503, 429])
def test_a_hole_telo_od_brany_je_prechodne(status):
    e = _pydexcom_error(status, f"error code: {status}".encode())
    # Pojistka, že reprodukujeme produkci: pydexcom to opravdu balí do ServerError
    # a JSONDecodeError je jen příčina.
    assert isinstance(e, ServerError), type(e)
    assert isinstance(e.__cause__, requests.JSONDecodeError)
    assert svc._is_transient_fetch_error(e) is True
    assert svc._upstream_http_status(e) == status


def test_a_hole_telo_bez_rozpoznatelneho_stavu_je_porad_prechodne():
    """Údržbová HTML stránka: stav neumíme přečíst, ale Share API ⛔ neodpovědělo
    — aplikace, která by nám chtěla říct něco trvalého, mluví JSONem."""
    e = _pydexcom_error(503, b"<html><body>Service temporarily unavailable</body></html>")
    assert svc._upstream_http_status(e) is None
    assert svc._is_transient_fetch_error(e) is True


# ═══════════════════════════════════════════════════════════════════════════
# B — Share API odpovědělo JSONem s chybou a 5xx stavem
# ═══════════════════════════════════════════════════════════════════════════

def test_b_json_chyba_s_500_je_prechodna():
    # Tvar z app_error_log 11. 9. 2026 (test_error_log_is_a_measuring_device).
    body = json.dumps({
        "timestamp": 1757612345678,
        "path": "/ShareWebServices/Services/Publisher/ReadPublisherLatestGlucoseValues",
        "status": 500,
    }).encode()
    e = _pydexcom_error(500, body)
    assert isinstance(e, ServerError)
    assert isinstance(e.__cause__, requests.HTTPError)
    assert svc._upstream_http_status(e) == 500
    assert svc._is_transient_fetch_error(e) is True


# ═══════════════════════════════════════════════════════════════════════════
# C — co MUSÍ zůstat trvalé (ERROR): tady se dá na naší straně něco dělat
# ═══════════════════════════════════════════════════════════════════════════

def test_c_spatne_heslo_zustava_trvale():
    body = json.dumps({"Code": "AccountPasswordInvalid", "Message": "x"}).encode()
    e = _pydexcom_error(500, body)
    assert isinstance(e, AccountError)
    # ⚠️ Dexcom posílá 500 i u špatného hesla — stav sám o sobě nesmí přebít
    # to, že pydexcom rozpoznal chybu přihlášení.
    assert svc._is_transient_fetch_error(e) is False


def test_c_neznamy_kod_od_dexcomu_zustava_trvaly():
    body = json.dumps({"Code": "SSO_SomethingNew", "Message": "tell the humans"}).encode()
    e = _pydexcom_error(400, body)
    assert isinstance(e, ServerError)
    assert svc._is_transient_fetch_error(e) is False


def test_c_json_bez_kodu_s_403_zustava_trvale():
    """Produkce 11. 9.: ``{'status': 403}`` na ``LoginPublisherAccountById``.
    ⛔ Není to výpadek — 403 je rozhodnutí, ne počasí."""
    body = json.dumps({"timestamp": 1, "path": "/x", "status": 403}).encode()
    e = _pydexcom_error(403, body)
    assert svc._upstream_http_status(e) == 403
    assert svc._is_transient_fetch_error(e) is False


def test_c_obycejna_chyba_kodu_zustava_trvala():
    assert svc._is_transient_fetch_error(ValueError("bug v našem kódu")) is False
    assert svc._is_transient_fetch_error(KeyError("Value")) is False


# ═══════════════════════════════════════════════════════════════════════════
# D — celá cesta pollerem
# ═══════════════════════════════════════════════════════════════════════════

class _Logger:
    def __init__(self):
        self.calls: list[tuple[str, str, dict]] = []

    def _rec(self, level):
        def f(event, **kw):
            self.calls.append((level, event, kw))
        return f

    def __getattr__(self, name):
        if name in ("debug", "info", "warning", "error", "critical"):
            return self._rec(name)
        raise AttributeError(name)


def _service_and_conn(monkeypatch):
    key = Fernet.generate_key()
    service = DexcomShareService(db=object(), encryption_key=key)
    conn = SimpleNamespace(
        is_active=True, region="ous",
        enc_username=service._encrypt("user@example.com"),
        enc_password=service._encrypt("tajne"),
    )

    async def _get_connection(user_id):
        return conn

    monkeypatch.setattr(service, "_get_connection", _get_connection)
    return service, conn


@pytest.mark.asyncio
async def test_d_504_projde_pollerem_jako_warning_bez_telemetrie(monkeypatch):
    service, conn = _service_and_conn(monkeypatch)
    e = _pydexcom_error(504, GATEWAY_BODY_504)

    def _raise(*a, **k):
        raise e

    monkeypatch.setattr(DexcomShareService, "_fetch_readings", staticmethod(_raise))
    log = _Logger()
    monkeypatch.setattr(svc, "logger", log)

    res = await service.sync_from_db(user_id=7)

    # Návrat se ⛔ nemění — volající (`tasks/dexcom_sync.py`) na něm stojí.
    assert res == {"status": "error", "reason": "ServerError"}
    # Spojení se ⛔ neodepisuje (to backlog #83 ověřil 16. 9. a hlídáme to dál).
    assert conn.is_active is True

    fetch_failed = [c for c in log.calls if c[1] == "dexcom.fetch_failed"]
    assert len(fetch_failed) == 1, log.calls
    level, _, kw = fetch_failed[0]
    assert level == "warning", "504 ⛔ nesmí být ERROR — to je celý #83"
    assert kw["transient"] is True
    # `telemetry=False` je to, co drží řádek mimo `app_error_log`
    # (`utils/logging_telemetry.py`, sekce „výslovné odhlášení").
    assert kw["telemetry"] is False
    # Stav musí dojet pod klíčem, který telemetrie i allowlist znají.
    assert kw["http_status"] == 504
    assert kw["error"] == "ServerError"


@pytest.mark.asyncio
async def test_d_spatne_heslo_projde_pollerem_jako_error(monkeypatch):
    """Pojistka proti přestřelení: ztišení se ⛔ nesmí rozlézt na login."""
    service, _ = _service_and_conn(monkeypatch)
    e = _pydexcom_error(
        500, json.dumps({"Code": "AccountPasswordInvalid", "Message": "x"}).encode()
    )

    def _raise(*a, **k):
        raise e

    monkeypatch.setattr(DexcomShareService, "_fetch_readings", staticmethod(_raise))
    log = _Logger()
    monkeypatch.setattr(svc, "logger", log)

    await service.sync_from_db(user_id=7)

    fetch_failed = [c for c in log.calls if c[1] == "dexcom.fetch_failed"]
    assert len(fetch_failed) == 1
    level, _, kw = fetch_failed[0]
    assert level == "error"
    assert kw["transient"] is False
    assert "telemetry" not in kw, "trvalé selhání se z telemetrie ⛔ neodhlašuje"

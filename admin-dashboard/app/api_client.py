from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import Message
from http.cookies import SimpleCookie
import json
import re
import socket
from typing import Any, Protocol
import urllib.error
import urllib.parse
import urllib.request


SCHEMA_VERSION = "admin-dashboard-api-v1"
ALLOWED_STATES = {
    "ok", "degraded", "unknown", "suppressed", "stale", "conflict", "not_instrumented"
}
ALLOWED_FRESHNESS = {"fresh", "aging", "stale", "unknown"}
ALLOWED_WINDOWS = {"24h", "7d", "30d"}
ALLOWED_HISTORY_WINDOWS = {"7d", "30d", "60d", "90d"}
ALLOWED_AUDIT_ACTIONS = {
    "admin_dashboard.login",
    "admin_dashboard.login_failed",
    "admin_dashboard.logout",
    "admin_dashboard.view",
    "admin_dashboard.access_denied",
}
ALLOWED_AUDIT_SECTIONS = {
    "overview", "system", "models", "model_a", "shadow", "accounts_consents", "study",
    "patients",  # 2026-08 per-pacientský provozní dohled
    "foods",  # U7-7 (15. 10. 2026) — „Potraviny: co lidé nenajdou"
}

# ── ⭐ U7-7 (15. 10. 2026): „Potraviny: co lidé nenajdou" ─────────────────────
# Backend `GET /foods/not-found?top=N` vrací agregát `nenalezeno_prehled`
# (POTRAVINY-OFF): EAN / normalizovaný dotaz, počty a DNY. ⛔ Žádný člověk.
# Síto níž je stejně fail-closed jako u ostatních agregátů: neznámý klíč,
# špatný typ nebo cokoli, co vypadá jako e-mail ⇒ celý řez pryč ⇒ „nenačetlo se".
FOODS_NOT_FOUND_TOP = 20
_FOODS_TOP_KEYS = {
    "od", "celkem", "nenalezeno_unikatnich", "nenalezeno_vyskytu",
    "sken", "hledani", "strop_polozek", "poznamka",
}
_FOODS_ITEM_KEYS = {"pocet", "off_neodpovedel", "pocet_off_odpovedel", "prvni", "posledni"}
_FOODS_EAN = re.compile(r"^[0-9]{8,14}$")
_FOODS_DEN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")

# ── Per-pacientský provozní dohled (2026-08-31) ──────────────────────────────
# ⛔ Tenhle blok je POSLEDNÍ SÍTO mezi zdravotními daty a obrazovkou dohledu.
# Backend už garantuje, že řez neobsahuje glykémii (schéma bez float polí,
# čte se jen `glucose_readings.timestamp`) — ale dohled se na to NESPOLÉHÁ.
# Kdyby budoucí změna backendu do řezu pustila naměřenou hodnotu, dashboard ji
# odmítne a ukáže `unknown` místo toho, aby ji vykreslil.
#
# Pravidlo je jednoduché a proto se nedá obejít omylem: **v celém řezu nesmí
# být jediné desetinné číslo.** Glykémie, sacharidy i dávky jsou v aplikaci
# float; časy jsou řetězce, délky děr a počty jsou celá čísla, příznaky jsou
# boolean. Desetinné číslo tu tedy nemá legitimní důvod existovat.
PATIENT_OPS_CONTRACT = "patient-ops-v1"
PATIENT_OPS_MAX_PATIENTS = 50
_PATIENT_STATES = {"ok", "degraded", "critical", "unknown", "not_started"}
_PATIENT_TOP_KEYS = {
    "contract", "patients", "worst_state", "counts", "thresholds", "disabled",
    # 2026-08-31: kolik ÚČTŮ se vyloučilo jako servisní (dohled, integrace).
    # Jen počet — žádný e-mail ani štítek. Jde ven proto, aby vyloučení bylo
    # na obrazovce vidět a nemohlo „tiše zmizet" celého pacienta.
    "service_accounts_excluded",
}
_PATIENT_KEYS = {
    "label", "state", "reasons", "cgm", "night_window", "heartbeat",
    "permissions", "watchdog", "app",
    # 👁️ 2026-09-23: per-pacientské „očekávané zdroje" (backend
    # `services/patient_sources_service`). Jen klíče zdrojů, stavy, časy a
    # celé sekundy — ⛔ žádná hodnota; `_assert_no_floats` platí i tady.
    "sources",
}
_PATIENT_LABEL = re.compile(r"^P-[0-9a-f]{6}$")

# ── ⭐⭐ ANONYMIZACE AGREGÁTŮ — NÁHRADA ZA SUNDANÝ PRÁH k≥5 (2026-09-18) ──────
#
# 🗣️ Majitel: *„tuhle ochranu bych sundal z celého dohledového centra a udělal
# to stejně jako u stránky s pacienty."* ⇒ Agregáty se už neschovávají pod
# `K_THRESHOLD` (backend: `admin_dashboard_service.AGGREGATE_K_SUPPRESSION`),
# ⛔ ale ochrana ⛔ nezmizela — ⭐ VYMĚNILA SE ZA JINOU PODOBU, a tohle je její
# poslední síto, přesně jako `_assert_no_floats` u `/patients`.
#
# ⭐ PROČ SÍTO NA STRANĚ DOHLEDU, KDYŽ TO GARANTUJE BACKEND: protože přesně
# tohle byla chyba 7. 9. (karta tvrdila „připojeno None") — jedna strana
# kontraktu si myslela něco jiného než druhá. Dohled je pozorovatel a
# ⛔ nesmí spoléhat na to, že pozorovaný zůstane hodný.
#
# DVĚ PRAVIDLA, obě STRUKTURNÍ (⛔ nedají se obejít přejmenováním pole):
#   1. ⛔ Nikde v agregátu ⛔ nesmí být řetězec, který vypadá jako e-mail.
#   2. ⛔ Nikde v agregátu ⛔ nesmí být klíč, který z něj dělá drill-down na
#      osobu (`user_id`, `email`, `username`, `label`, `pseudonym`, …).
#      ⭐ Ano, i `label` (pseudonym `P-xxxxxx`): na stránce Pacienti je na
#      místě, ⛔ v AGREGÁTU ⛔ ne — agregát je z definice tvrzení o skupině.
# ⛔ Porušení ⇒ celý řez se zahodí a vykreslí se `unknown`. ⭐ Radši „nevím"
# než identifikátor na obrazovce.
#
# ⛔ `/patients/ops` sem NEPATŘÍ (má vlastní, přísnější síto `get_patient_ops`)
# a `/study/invites` taky ne (ten má `get_study_invites`).
_AGGREGATE_ENDPOINTS = {
    "/overview",
    "/accounts-consents",
    "/system/ingest-health",
    "/model-a/shadow-aggregate",
    "/history/accounts",
    "/history/model-a-shadow-aggregate",
}
_AGGREGATE_FORBIDDEN_KEYS = frozenset({
    "user_id", "userid", "user", "users", "email", "e_mail", "mail",
    "username", "name", "full_name", "label", "labels", "pseudonym",
    "subject_id", "patient_id", "account_id", "device_id", "token",
})
_EMAIL_LIKE = re.compile(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}")


def _assert_aggregate_anonymous(value: Any, depth: int = 0) -> None:
    """⛔ Síto: v agregátu ⛔ nesmí být identifikátor osoby (viz blok výš).

    ⚠️ Kontroluje se KLÍČ i HODNOTA. Klíč proto, že `{"user_id": 1}` je
    drill-down, i když je hodnota „nevinné" číslo; hodnota proto, že
    přejmenovaný klíč (`{"kdo": "pacient@…"}`) by jinak prošel.
    """
    if depth > 8:
        raise ApiError("aggregate_contract_mismatch")
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str) and key.strip().lower() in _AGGREGATE_FORBIDDEN_KEYS:
                raise ApiError("aggregate_identifier_leak")
            _assert_aggregate_anonymous(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _assert_aggregate_anonymous(item, depth + 1)
    elif isinstance(value, str) and _EMAIL_LIKE.search(value):
        raise ApiError("aggregate_identifier_leak")


def _assert_no_floats(value: Any, depth: int = 0) -> None:
    """⛔ Bezpečnostní síto: v provozním řezu nesmí být desetinné číslo.

    Glykémie (mmol/L), sacharidy i dávky jsou v aplikaci ``float``. Časy jsou
    řetězce, délky děr a počty celá čísla, příznaky boolean — desetinné číslo
    tu tedy nemá legitimní důvod existovat. Jedno pravidlo místo seznamu
    zakázaných názvů polí; nedá se obejít přejmenováním.
    """
    if depth > 8:
        raise ApiError("patient_ops_contract_mismatch")
    if isinstance(value, bool):
        return
    if isinstance(value, float):
        raise ApiError("patient_ops_health_data_leak")
    if isinstance(value, dict):
        for item in value.values():
            _assert_no_floats(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _assert_no_floats(item, depth + 1)


class ApiError(Exception):
    """Sanitized error safe for UI/tests; never contains response bodies or credentials."""

    def __init__(self, code: str, http_status: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.http_status = http_status


@dataclass(frozen=True)
class TransportResponse:
    status: int
    headers: Message
    body: bytes


class Transport(Protocol):
    def request(
        self, method: str, url: str, *, headers: dict[str, str], body: bytes | None, timeout: float
    ) -> TransportResponse: ...


class UrllibTransport:
    def request(
        self, method: str, url: str, *, headers: dict[str, str], body: bytes | None, timeout: float
    ) -> TransportResponse:
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return TransportResponse(response.status, response.headers, response.read())
        except urllib.error.HTTPError as exc:
            # Deliberately discard body and headers: upstream may include sensitive detail.
            raise ApiError(_http_code(exc.code), exc.code) from None
        except (TimeoutError, socket.timeout):
            raise ApiError("timeout") from None
        except (urllib.error.URLError, OSError):
            raise ApiError("source_unavailable") from None


def _http_code(status: int) -> str:
    return {
        401: "unauthenticated",
        403: "admin_required",
        422: "contract_rejected",
        429: "rate_limited",
        503: "source_unavailable",
    }.get(status, "upstream_error")


@dataclass(frozen=True)
class BackendCredentials:
    access_token: str
    refresh_cookie: str | None


class DashboardApiClient:
    def __init__(
        self,
        *,
        base_url: str,
        service_key: str,
        transport: Transport | None = None,
        timeout_seconds: float = 4.0,
        stale_after_seconds: int = 900,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._service_key = service_key
        self._transport = transport or UrllibTransport()
        self._timeout = timeout_seconds
        self._stale_after = stale_after_seconds

    def login(self, email: str, password: str) -> BackendCredentials:
        response = self._json_request(
            "POST",
            "/api/v1/auth/login",
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            payload={"email": email, "password": password},
            authenticated=False,
        )
        token = response["json"].get("access_token")
        token_type = response["json"].get("token_type")
        if not isinstance(token, str) or not token or token_type != "bearer":
            raise ApiError("login_contract_mismatch")
        cookie = SimpleCookie()
        for value in response["headers"].get_all("Set-Cookie", []):
            try:
                cookie.load(value)
            except Exception:
                raise ApiError("login_contract_mismatch") from None
        refresh = next((m.value for k, m in cookie.items() if "refresh" in k.lower()), None)
        if not refresh:
            raise ApiError("login_contract_mismatch")
        return BackendCredentials(access_token=token, refresh_cookie=refresh)

    def refresh(self, refresh_cookie: str | None) -> str:
        """AUD8-016: vymeni refresh cookie za NOVY access token.

        Backend /api/v1/auth/refresh vraci jen novy access_token (refresh token
        NEROTUJE — to je vlastnost backendu, dashboard ji nemuze zmenit).
        Rotujeme tedy access token, ktery jediny opousti tenhle proces smerem
        k backendu. Selhani = ApiError → volajici session ZAHODI (fail-closed),
        nikdy nepokracuje se starym tokenem.
        """
        if not refresh_cookie:
            raise ApiError("refresh_unavailable")
        response = self._json_request(
            "POST",
            "/api/v1/auth/refresh",
            headers={
                "Accept": "application/json",
                "Cookie": "refresh_token=" + refresh_cookie,
            },
            payload=None,
            authenticated=False,
        )
        token = response["json"].get("access_token")
        token_type = response["json"].get("token_type")
        if not isinstance(token, str) or not token or token_type != "bearer":
            raise ApiError("refresh_contract_mismatch")
        return token

    def get(self, endpoint: str, access_token: str, *, window: str | None = None) -> dict[str, Any]:
        # ⭐ Zapamatovat si HOLOU cestu: níž se k `endpoint` přilepí query
        # (`?window=7d`) a síto agregátů by pak svoji množinu nenašlo.
        base_endpoint = endpoint
        if endpoint in {"/model-a/shadow", "/model-a/shadow-aggregate", "/history/model-a-shadow", "/history/model-a-shadow-aggregate", "/history/ingest", "/history/accounts", "/errors/top"}:
            # /errors/top (0065 diagnostika chyb) bere stejná okna jako historie.
            allowed = (
                ALLOWED_HISTORY_WINDOWS
                if endpoint.startswith("/history/") or endpoint == "/errors/top"
                else ALLOWED_WINDOWS
            )
            if window not in allowed:
                raise ApiError("invalid_window")
            query = {"window": window}
            if endpoint in {"/history/model-a-shadow", "/history/model-a-shadow-aggregate"}:
                query["bucket"] = "day"
            endpoint += "?" + urllib.parse.urlencode(query)
        elif window is not None:
            raise ApiError("invalid_window")
        try:
            response = self._json_request(
                "GET", self._api_path(endpoint), headers=self._auth_headers(access_token), authenticated=True
            )["json"]
            envelope = self._validate_envelope(response)
            # ⭐ 2026-09-18: náhrada za sundaný práh k≥5 — agregát se vykreslí,
            # ⛔ ale JEN když v něm není identifikátor osoby (viz blok
            # `_assert_aggregate_anonymous` nahoře).
            if base_endpoint in _AGGREGATE_ENDPOINTS:
                _assert_aggregate_anonymous(envelope.get("data"))
            return envelope
        except ApiError as exc:
            return self._unknown_envelope(exc.code)

    def get_study_invites(self, access_token: str) -> dict[str, Any]:
        """Načte provozní metadata pozvánek; plaintext/hash fail-closed odmítne."""
        try:
            response = self._request(
                "GET",
                "/api/v1/auth/study/invites",
                headers={"Accept": "application/json", "Authorization": "Bearer " + access_token},
                body=None,
            )
            try:
                parsed = json.loads(response.body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ApiError("invalid_json") from None
            if not isinstance(parsed, list) or len(parsed) > 500:
                raise ApiError("study_invites_contract_mismatch")
            allowed = {"id", "note", "used", "used_at", "expires_at", "created_at"}
            normalized = []
            now = datetime.now(timezone.utc)
            for item in parsed:
                if not isinstance(item, dict):
                    raise ApiError("study_invites_contract_mismatch")
                if "code" in item or "code_hash" in item:
                    raise ApiError("study_invites_sensitive_field")
                if set(item) - allowed:
                    raise ApiError("study_invites_contract_mismatch")
                if not isinstance(item.get("id"), int) or not isinstance(item.get("used"), bool):
                    raise ApiError("study_invites_contract_mismatch")
                note = item.get("note")
                if note is not None and (not isinstance(note, str) or len(note) > 120):
                    raise ApiError("study_invites_contract_mismatch")
                dates: dict[str, str | None] = {}
                for key in ("used_at", "expires_at", "created_at"):
                    value = item.get(key)
                    if value is not None and not isinstance(value, str):
                        raise ApiError("study_invites_contract_mismatch")
                    if value is not None:
                        try:
                            parsed_date = datetime.fromisoformat(value.replace("Z", "+00:00"))
                        except ValueError:
                            raise ApiError("study_invites_contract_mismatch") from None
                        if parsed_date.tzinfo is None:
                            raise ApiError("study_invites_contract_mismatch")
                    dates[key] = value
                expired = False
                if not item["used"] and dates["expires_at"]:
                    expires = datetime.fromisoformat(dates["expires_at"].replace("Z", "+00:00"))
                    expired = expires.astimezone(timezone.utc) <= now
                normalized.append({
                    "note": note,
                    "status": "used" if item["used"] else ("expired" if expired else "unused"),
                    **dates,
                })
            counts = {
                "issued": len(normalized),
                "used": sum(item["status"] == "used" for item in normalized),
                "unused": sum(item["status"] == "unused" for item in normalized),
                "expired": sum(item["status"] == "expired" for item in normalized),
            }
            stamp = now.isoformat().replace("+00:00", "Z")
            return {
                "schema_version": SCHEMA_VERSION,
                "generated_at": stamp,
                "as_of": stamp,
                "state": "ok",
                "source_kind": "runtime",
                "freshness": "fresh",
                "data": {"invites": normalized, "counts": counts},
            }
        except ApiError as exc:
            return self._unknown_envelope(exc.code)

    def get_study_summary(self, access_token: str) -> dict[str, Any]:
        """Validuje pouze agregátní study kontrakt a fail-closed odmítne per-user data."""
        envelope = self.get("/study/summary", access_token)
        if envelope.get("state") != "ok":
            return envelope
        try:
            data = envelope.get("data")
            if not isinstance(data, dict) or set(data) - {"accounts", "registrations_series"}:
                raise ApiError("study_summary_contract_mismatch")
            accounts = data.get("accounts")
            if not isinstance(accounts, dict):
                raise ApiError("study_summary_contract_mismatch")
            allowed_accounts = {"total", "active", "inactive", "active_last_7d"}
            if set(accounts) - allowed_accounts or not {"total", "active", "inactive"} <= set(accounts):
                raise ApiError("study_summary_contract_mismatch")
            for key in ("total", "active", "inactive"):
                if not isinstance(accounts[key], int) or isinstance(accounts[key], bool) or accounts[key] < 0:
                    raise ApiError("study_summary_contract_mismatch")
            recent = accounts.get("active_last_7d")
            if recent is not None and (
                not isinstance(recent, int) or isinstance(recent, bool) or recent < 0
            ):
                raise ApiError("study_summary_contract_mismatch")
            if accounts["active"] + accounts["inactive"] != accounts["total"]:
                raise ApiError("study_summary_contract_mismatch")
            if recent is not None and recent > accounts["total"]:
                raise ApiError("study_summary_contract_mismatch")
            series = data.get("registrations_series")
            if not isinstance(series, list) or len(series) > 200:
                raise ApiError("study_summary_contract_mismatch")
            previous_date = ""
            previous_cumulative = -1
            normalized_series = []
            for point in series:
                if not isinstance(point, dict) or set(point) != {
                    "as_of", "registered_count", "cumulative_count"
                }:
                    raise ApiError("study_summary_contract_mismatch")
                as_of = point["as_of"]
                try:
                    datetime.strptime(as_of, "%Y-%m-%d")
                except (TypeError, ValueError):
                    raise ApiError("study_summary_contract_mismatch") from None
                registered, cumulative = point["registered_count"], point["cumulative_count"]
                if any(
                    not isinstance(value, int) or isinstance(value, bool) or value < 0
                    for value in (registered, cumulative)
                ):
                    raise ApiError("study_summary_contract_mismatch")
                if as_of <= previous_date or cumulative < previous_cumulative:
                    raise ApiError("study_summary_contract_mismatch")
                previous_date, previous_cumulative = as_of, cumulative
                normalized_series.append({
                    "as_of": as_of,
                    "registered_count": registered,
                    "cumulative_count": cumulative,
                })
            if normalized_series and normalized_series[-1]["cumulative_count"] != accounts["total"]:
                raise ApiError("study_summary_contract_mismatch")
            if not normalized_series and accounts["total"] != 0:
                raise ApiError("study_summary_contract_mismatch")
            result = dict(envelope)
            result["data"] = {
                "accounts": {key: accounts.get(key) for key in allowed_accounts},
                "registrations_series": normalized_series,
            }
            return result
        except ApiError as exc:
            return self._unknown_envelope(exc.code)

    def get_foods_not_found(self, access_token: str, top: int = FOODS_NOT_FOUND_TOP) -> dict[str, Any]:
        """⭐ U7-7: top N nenalezených skenů a hledání, FAIL-CLOSED kontrola tvaru.

        Cokoli navíc (neznámý klíč, ne-celé číslo, neplatný EAN, e-mail-like
        řetězec) ⇒ ``unknown`` envelope ⇒ stránka řekne „nenačetlo se"
        (⛔ ne prázdnou tabulku — to by vypadalo jako „nic nechybí", DK11)."""
        if not isinstance(top, int) or isinstance(top, bool) or not 1 <= top <= 100:
            return self._unknown_envelope("invalid_top")
        envelope = self.get(f"/foods/not-found?top={top}", access_token)
        if envelope.get("state") not in {"ok", "stale"} or envelope.get("data") is None:
            return envelope
        try:
            data = envelope["data"]
            if not isinstance(data, dict) or set(data) - _FOODS_TOP_KEYS:
                raise ApiError("foods_not_found_contract_mismatch")
            for druh, pole in (("sken", "ean"), ("hledani", "dotaz")):
                polozky = data.get(druh)
                if not isinstance(polozky, list) or len(polozky) > 100:
                    raise ApiError("foods_not_found_contract_mismatch")
                for p in polozky:
                    if not isinstance(p, dict) or set(p) - _FOODS_ITEM_KEYS - {pole}:
                        raise ApiError("foods_not_found_contract_mismatch")
                    klic = p.get(pole)
                    if not isinstance(klic, str) or not klic or len(klic) > 60:
                        raise ApiError("foods_not_found_contract_mismatch")
                    if pole == "ean" and not _FOODS_EAN.match(klic):
                        raise ApiError("foods_not_found_contract_mismatch")
                    for cislo in ("pocet", "off_neodpovedel"):
                        hodnota = p.get(cislo)
                        if not isinstance(hodnota, int) or isinstance(hodnota, bool) or hodnota < 0:
                            raise ApiError("foods_not_found_contract_mismatch")
                    for den in ("prvni", "posledni"):
                        if not isinstance(p.get(den), str) or not _FOODS_DEN.match(p[den]):
                            raise ApiError("foods_not_found_contract_mismatch")
            _assert_aggregate_anonymous(data)
            return envelope
        except ApiError as exc:
            return self._unknown_envelope(exc.code)

    def get_patient_ops(self, access_token: str) -> dict[str, Any]:
        """Per-pacientský provozní stav s FAIL-CLOSED kontrolou soukromí.

        Když odpověď obsahuje cokoli, co v provozním řezu nemá co dělat
        (desetinné číslo, neznámý klíč, e-mail-like štítek), vrátí se
        ``unknown`` envelope a **nevykreslí se nic**. Dohled radši přizná
        „nevím", než aby ukázal zdravotní údaj cizího člověka.
        """
        envelope = self.get("/patients/ops", access_token)
        if envelope.get("state") not in {"ok", "degraded", "not_instrumented"}:
            return envelope
        try:
            data = envelope.get("data")
            if not isinstance(data, dict) or set(data) - _PATIENT_TOP_KEYS:
                raise ApiError("patient_ops_contract_mismatch")
            if data.get("contract") != PATIENT_OPS_CONTRACT:
                raise ApiError("patient_ops_contract_mismatch")
            patients = data.get("patients")
            if not isinstance(patients, list) or len(patients) > PATIENT_OPS_MAX_PATIENTS:
                raise ApiError("patient_ops_contract_mismatch")
            for patient in patients:
                if not isinstance(patient, dict) or set(patient) - _PATIENT_KEYS:
                    raise ApiError("patient_ops_contract_mismatch")
                if patient.get("state") not in _PATIENT_STATES:
                    raise ApiError("patient_ops_contract_mismatch")
                label = patient.get("label")
                if not isinstance(label, str) or not _PATIENT_LABEL.match(label):
                    # Štítek musí být pseudonym. E-mail ani jméno tudy neprojde.
                    raise ApiError("patient_ops_identifier_leak")
                reasons = patient.get("reasons")
                if not isinstance(reasons, list) or any(
                    not isinstance(reason, str) or len(reason) > 48 for reason in reasons
                ):
                    raise ApiError("patient_ops_contract_mismatch")
            _assert_no_floats(data)
            return envelope
        except ApiError as exc:
            return self._unknown_envelope(exc.code)

    def audit(self, access_token: str, *, action: str, section: str, occurred_at: str) -> bool:
        if action not in ALLOWED_AUDIT_ACTIONS or section not in ALLOWED_AUDIT_SECTIONS:
            return False
        payload = {"action": action, "section": section, "occurred_at": occurred_at}
        try:
            result = self._request(
                "POST",
                self._api_path("/audit-events"),
                headers={**self._auth_headers(access_token), "Content-Type": "application/json"},
                body=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
            )
            return result.status == 204
        except ApiError:
            return False

    def _auth_headers(self, access_token: str) -> dict[str, str]:
        return {
            "Accept": "application/json",
            "Authorization": "Bearer " + access_token,
            "X-Dashboard-Service-Key": self._service_key,
        }

    def _api_path(self, endpoint: str) -> str:
        return "/api/internal/admin-dashboard/v1" + endpoint

    def _request(self, method: str, path: str, *, headers: dict[str, str], body: bytes | None) -> TransportResponse:
        response = self._transport.request(
            method, self._base + path, headers=headers, body=body, timeout=self._timeout
        )
        if response.status >= 400:
            raise ApiError(_http_code(response.status), response.status)
        return response

    def _json_request(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str],
        payload: dict[str, Any] | None = None,
        authenticated: bool,
    ) -> dict[str, Any]:
        del authenticated  # Makes the security boundary explicit at call sites.
        body = None if payload is None else json.dumps(payload, separators=(",", ":")).encode("utf-8")
        response = self._request(method, path, headers=headers, body=body)
        try:
            parsed = json.loads(response.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError("invalid_json") from None
        if not isinstance(parsed, dict):
            raise ApiError("invalid_json_shape")
        return {"json": parsed, "headers": response.headers}

    def _validate_envelope(self, value: dict[str, Any]) -> dict[str, Any]:
        if value.get("schema_version") != SCHEMA_VERSION:
            raise ApiError("schema_mismatch")
        if value.get("state") not in ALLOWED_STATES:
            raise ApiError("invalid_state")
        if value.get("freshness") not in ALLOWED_FRESHNESS:
            raise ApiError("invalid_freshness")
        for key in ("generated_at", "as_of", "source_kind"):
            if not isinstance(value.get(key), str):
                raise ApiError("schema_mismatch")
        if value.get("data") is not None and not isinstance(value.get("data"), dict):
            raise ApiError("schema_mismatch")
        result = dict(value)
        if self._is_stale(result):
            # ⚠️ `suppressed` PŘEŽIJE zestarání: „neukazujeme to" a „ukazujeme
            # to, ale je to staré" jsou dvě různé věci a záměna by z chráněného
            # souhrnu udělala souhrn s daty.
            # ⭐ 2026-09-18: `suppressed` se v provozu už nevyrábí (práh sundán,
            # `admin_dashboard_service.AGGREGATE_K_SUPPRESSION`), ⛔ ale větev
            # zůstává — starší backend ho posílat umí a je to cesta zpátky.
            if result["state"] != "suppressed":
                result["state"] = "stale"
            result["freshness"] = "stale"
        return result

    def _is_stale(self, envelope: dict[str, Any]) -> bool:
        if envelope["freshness"] == "stale" or envelope["state"] == "stale":
            return True
        try:
            as_of = datetime.fromisoformat(envelope["as_of"].replace("Z", "+00:00"))
            return (datetime.now(timezone.utc) - as_of).total_seconds() > self._stale_after
        except (TypeError, ValueError):
            return True

    @staticmethod
    def _unknown_envelope(error_code: str) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        return {
            "schema_version": SCHEMA_VERSION,
            "generated_at": now,
            "as_of": now,
            "state": "unknown",
            "source_kind": "not_instrumented",
            "freshness": "unknown",
            "data": None,
            "error_code": error_code,
        }


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................

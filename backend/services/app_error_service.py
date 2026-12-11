"""Diagnostická telemetrie chyb — normalizace, ochrana proti PHI, agregace.

TOHLE JE MÍSTO, KDE SE VYNUCUJE „ŽÁDNÉ PHI".
--------------------------------------------
Klient (mobil) redaguje jako první — ale klient je nedůvěryhodná strana (starý
APK, rozbitý build, chyba v regexu). Server proto každou položku přestaví od
nuly:

  1. **Allowlist místo blocklistu.** ``source`` / ``severity`` / ``platform`` /
     ``http_method`` se mapují na povolené hodnoty; cokoli mimo → bezpečný
     fallback. ``detail`` přijme JEN klíče ``message``/``stack``/
     ``response_excerpt``/``context`` — všechno ostatní se ZAHODÍ (i kdyby
     klient poslal ``{"glucose": 3.2}``).
  2. **Coercion + strop.** Všechny hodnoty ``detail`` jdou přes ``str()`` a
     tvrdý limit délky → do DB se nedá propašovat vnořená struktura s daty.
  3. **Redakce** ``utils/log_redaction.redact_technical`` na KAŽDÝ volný text
     (tajemství, e-maily, sériová čísla, glykémie/dávky/sacharidy).
  4. **Normalizace endpointu** — pryč query string (``?token=…``,
     ``?date=…``) a konkrétní ID (``/meal-events/8123`` → ``/meal-events/{id}``).
     Kromě soukromí to drží agregaci pohromadě.

Fingerprint (grupovací klíč) počítá **server**, ne klient — jinak by starý nebo
rozbitý klient rozbil skupiny v dohledu.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from repositories.app_error_log_repo import GROUP_COLUMNS, AppErrorLogRepository
from schemas.app_error import (
    AppErrorDeviceContext,
    AppErrorItem,
    RejectedItem,
)
from utils.log_redaction import (
    merge_dropped_text,
    normalize_error_kind,
    sanitize_technical_text,
)
from utils.logging import get_logger

logger = get_logger(__name__)

# ── Allowlisty ──────────────────────────────────────────────────────────────
SOURCES = {
    "flutter_error",      # FlutterError.onError
    "zone_error",         # runZonedGuarded
    "platform_dispatcher",  # PlatformDispatcher.instance.onError
    "http",               # Dio interceptor (4xx/5xx)
    "background",         # CGM pull / sync / NFC / notifikace (FGS, WM)
    "isolate",            # background isolate mimo konkrétní cestu
    "manual",             # ruční report z kódu
}
# ⛔ SERVEROVÉ zdroje (`server_exception` / `server_log` / `server_task`, viz
# utils/logging_telemetry.py) tady ZÁMĚRNĚ NEJSOU. Tenhle allowlist se
# aplikuje na to, co pošle KLIENT — kdyby v něm serverové hodnoty byly, mohl
# by přihlášený mobil vydávat vlastní chyby za serverové a filtr „mobil vs.
# server" v dohledu by přestal být důvěryhodný. Neznámá hodnota spadne na
# `manual`, takže se klient serverovým zdrojem nikdy neoznačí.
SEVERITIES = {"warning", "error", "fatal"}
PLATFORMS = {"android", "ios", "web", "linux", "macos", "windows", "unknown"}
HTTP_METHODS = {
    "GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS",
}

# Allowlist klíčů volného textu + jejich strop (znaky).
DETAIL_FIELDS: dict[str, int] = {
    "message": 600,
    "stack": 4000,
    "response_excerpt": 600,
    "context": 300,
}

# Strop pro celý dešifrovaný detail (pojistka proti nafouknutí řádku).
MAX_DETAIL_CHARS = 6000

# Kolik dní zpět smí summary koukat (strop dotazu).
MAX_SUMMARY_DAYS = 90
# Kolik dní do budoucnosti tolerujeme u occurred_at (hodiny na telefonu jdou
# špatně) — víc = přišpendlíme na „teď", ať se řádek neschová mimo okno.
FUTURE_TOLERANCE = timedelta(hours=2)

_RE_SCREEN = re.compile(r"[^a-z0-9_\-]+")
_RE_UUID = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_RE_HEXISH = re.compile(r"^[0-9a-f]{16,}$", re.IGNORECASE)
# AUD8-020 (2026-08): neprůhledný segment, který VYPADÁ jako tajemství.
# `_RE_HEXISH` chytal jen hexadecimální ID, jenže veřejný report token je
# `secrets.token_urlsafe(32)` = 43 znaků base64url (velká písmena, `-`, `_`),
# takže mu prošel CELÝ a uložil se do `app_error_log.endpoint` v DB.
# Podmínky (≥20 znaků, jen base64url abeceda, ZÁROVEŇ písmeno i číslice) jsou
# schválně úzké, aby netrefily normální části cest — nejdelší reálný segment
# v tomhle API má 18 znaků (`bolus-suggestions`, `sensor-sessions`) a číslici
# neobsahuje ani jeden. Tohle je DRUHÁ obranná linie; primární redakce je
# `utils.access_log.redact_url_path` volaná už v `main.py`.
_RE_OPAQUE_SECRET = re.compile(
    r"^(?=.{20,}$)(?=[A-Za-z0-9_-]+$)(?=.*[A-Za-z])(?=.*[0-9]).+$"
)


def _norm_enum(value: Optional[str], allowed: set[str], fallback: str) -> str:
    if not value:
        return fallback
    v = str(value).strip().lower()
    return v if v in allowed else fallback


def _first_text(*candidates: Optional[str], max_len: int) -> Optional[str]:
    """První neprázdná hodnota po sanitizaci. Pořadí = priorita.

    Používá se pro sloučení „hodnota u ZÁZNAMU" (přesnější — platila v okamžiku
    chyby) a „hodnota z KONTEXTU DÁVKY" (společná pro celé zařízení).
    """
    for raw in candidates:
        cleaned = sanitize_technical_text(raw, max_len, collapse_ws=True)
        if cleaned and cleaned.lower() != "unknown":
            return cleaned
    return None


def normalize_endpoint(raw: Optional[str]) -> Optional[str]:
    """URL/cesta → ŠABLONA cesty bez query a bez konkrétních ID.

    ``https://host/api/v1/meal-events/8123?token=abc`` →
    ``/api/v1/meal-events/{id}``. Vrací ``None``, když z toho nejde udělat
    rozumná cesta (radši nic než zbytek URL s parametry).
    """
    if not raw:
        return None
    s = str(raw).strip()
    if not s:
        return None
    # Absolutní URL → jen cesta (schéma i host jsou pro agregaci šum).
    if "://" in s:
        rest = s.split("://", 1)[1]
        slash = rest.find("/")
        s = rest[slash:] if slash >= 0 else "/"
    # Pryč query i fragment (tam bývají tokeny a datumy).
    s = s.split("?", 1)[0].split("#", 1)[0]
    if not s.startswith("/"):
        s = "/" + s
    parts = []
    for seg in s.split("/"):
        if not seg:
            parts.append(seg)
            continue
        if (seg.isdigit() or _RE_UUID.match(seg) or _RE_HEXISH.match(seg)
                or _RE_OPAQUE_SECRET.match(seg)):
            parts.append("{id}")
        else:
            parts.append(seg)
    out = "/".join(parts)
    # Bezpečnostní síto na znaky (nic exotického do sloupce nepustíme).
    out = re.sub(r"[^A-Za-z0-9/_\-.{}]", "", out)
    return out[:120] or None


def normalize_screen(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    s = _RE_SCREEN.sub("_", str(raw).strip().lower()).strip("_")
    return s[:60] or None


def sanitize_detail(raw: Optional[dict[str, Any]]) -> Optional[dict[str, str]]:
    """Allowlist klíčů + coercion na string + redakce + strop délky.

    Cokoli mimo ``DETAIL_FIELDS`` se ZAHODÍ — tohle je hlavní strukturální
    pojistka proti PHI (klient nemá jak přidat vlastní pole).
    """
    if not raw or not isinstance(raw, dict):
        return None
    out: dict[str, str] = {}
    budget = MAX_DETAIL_CHARS
    for key, limit in DETAIL_FIELDS.items():
        if key not in raw:
            continue
        value = raw.get(key)
        if value is None:
            continue
        cleaned = sanitize_technical_text(str(value), min(limit, max(budget, 0)))
        if cleaned:
            out[key] = cleaned
            budget -= len(cleaned)
    return out or None


def compute_fingerprint(
    error_kind: str,
    error_code: Optional[str],
    http_status: Optional[int],
    endpoint: Optional[str],
    screen: Optional[str],
    *,
    scope: str = "",
) -> str:
    """Stabilní grupovací otisk. Počítá SERVER (klientu se nevěří).

    ``scope`` (2026-08) odděluje jmenný prostor SERVEROVÝCH řádků od mobilních,
    aby se ``AttributeError`` z backendu neslil do jedné skupiny s
    ``AttributeError`` z mobilu. Připojuje se JEN když je neprázdný — jinak by
    se změnily otisky všech už uložených řádků a historické skupiny by se
    rozpadly vejpůl.
    """
    parts = [
        error_kind or "",
        error_code or "",
        str(http_status or ""),
        endpoint or "",
        screen or "",
    ]
    if scope:
        parts.append(scope)
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()[:32]


class AppErrorService:
    """Ingest + agregace diagnostické telemetrie chyb."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = AppErrorLogRepository(db)

    # ── Ingest ──────────────────────────────────────────────────────────────
    def build_row(
        self,
        item: AppErrorItem,
        user_id: int,
        device: Optional[AppErrorDeviceContext] = None,
    ) -> Optional[dict]:
        """Jedna položka → řádek do DB (už zcela sanitizovaný).
        ``None`` = položka je nepoužitelná (prázdný typ chyby).

        [device] je kontext ZAŘÍZENÍ společný pro celou dávku (model telefonu,
        výrobce, verze systému). Rozkopíruje se do každého řádku, aby se podle
        něj dalo agregovat v SQL („padá to jen na Samsungu?").

        PRAVIDLO SLOUČENÍ: hodnota **u záznamu má přednost** před kontextem
        dávky. Týká se to hlavně ``app_version`` — chyba zapsaná do fronty před
        aktualizací APK se může odeslat až po ní a nesmí se pak vydávat za
        chybu nové verze (jinak by odpověď na „od které verze se to rozbilo"
        lhala). ``device_manufacturer`` a ``os_sdk`` u záznamu vůbec nejsou —
        ty chodí jen v kontextu dávky.
        """
        endpoint = normalize_endpoint(item.endpoint)
        screen = normalize_screen(item.screen)

        # ── Druh chyby = KRÁTKÝ IDENTIFIKÁTOR (2026-09-11) ──────────────────
        # ⭐ Táž normalizace jako u serverové cesty
        # (`utils/log_redaction.normalize_error_kind`) — jinak by se táž vada
        # („do grupovacího sloupce se dostal volný text / payload") musela
        # opravovat dvakrát a jednou by se na to zapomnělo.
        # ⛔ Klient je nedůvěryhodná strana: APK je zamrzlé, opravit se to dá
        # jen TADY.
        bucket = f"unstructured_log.{screen}"[:80] if screen else "unstructured_log"
        kind_raw = sanitize_technical_text(
            (item.error_kind or "").split("\n", 1)[0],
            DETAIL_FIELDS["message"],
            collapse_ws=True,
        )
        error_kind = normalize_error_kind(kind_raw, max_len=80, fallback=bucket)
        if not error_kind:
            return None

        code_raw = sanitize_technical_text(
            item.error_code, DETAIL_FIELDS["message"], collapse_ws=True
        )
        error_code = normalize_error_kind(code_raw, max_len=60, fallback=None)
        http_status = item.http_status if item.http_status else None
        method = (item.http_method or "").strip().upper()
        http_method = method if method in HTTP_METHODS else None

        occurred = item.occurred_at
        now = datetime.now(timezone.utc)
        if occurred > now + FUTURE_TOLERANCE:
            # Rozbité hodiny na telefonu — přišpendli na „teď", ať řádek
            # nezmizí z každého časového okna (ale nezahazuj ho).
            occurred = now

        # ── Kontext zařízení: záznam > dávka > "unknown" ────────────────────
        dev_app_version = getattr(device, "app_version", None)
        dev_platform = getattr(device, "platform", None)
        dev_os_version = getattr(device, "os_version", None)
        dev_os_sdk = getattr(device, "os_sdk", None)
        dev_manufacturer = getattr(device, "device_manufacturer", None)
        dev_model = getattr(device, "device_model", None)

        platform = _norm_enum(item.platform, PLATFORMS, "")
        if not platform:
            platform = _norm_enum(dev_platform, PLATFORMS, "unknown")

        try:
            os_sdk = int(dev_os_sdk) if dev_os_sdk is not None else None
        except (TypeError, ValueError):
            os_sdk = None
        if os_sdk is not None and not (0 < os_sdk < 1000):
            os_sdk = None

        manufacturer = _first_text(dev_manufacturer, max_len=40)

        # ⛔ Co normalizace uřízla z klíčů, NESMÍ zmizet — patří do `detail`
        # (to se ukládá Fernetem zašifrované, takže je to i lepší místo pro
        # volný text než plaintext grupovací sloupec).
        detail_src = dict(item.detail) if isinstance(item.detail, dict) else {}
        existing_message = detail_src.get("message")
        preserved = merge_dropped_text(
            str(existing_message) if existing_message is not None else None,
            (kind_raw, error_kind),
            (code_raw, error_code),
        )
        if preserved:
            detail_src["message"] = preserved

        return {
            "user_id": user_id,
            "occurred_at": occurred,
            "source": _norm_enum(item.source, SOURCES, "manual"),
            "severity": _norm_enum(item.severity, SEVERITIES, "error"),
            "error_kind": error_kind,
            "error_code": error_code,
            "http_status": http_status,
            "http_method": http_method,
            "endpoint": endpoint,
            "screen": screen,
            "app_version": (
                _first_text(item.app_version, dev_app_version, max_len=30)
                or "unknown"
            ),
            "platform": platform,
            "os_version": _first_text(
                item.os_version, dev_os_version, max_len=60
            ),
            "os_sdk": os_sdk,
            "device_manufacturer": manufacturer.lower() if manufacturer else None,
            "device_model": _first_text(
                item.device_model, dev_model, max_len=60
            ),
            "fingerprint": compute_fingerprint(
                error_kind, error_code, http_status, endpoint, screen
            ),
            "occurrence_count": max(1, min(int(item.occurrence_count or 1), 10000)),
            "detail": sanitize_detail(detail_src or None),
            "idempotency_key": item.idempotency_key[:64],
        }

    async def create_batch(
        self,
        items: list[AppErrorItem],
        user_id: int,
        device: Optional[AppErrorDeviceContext] = None,
    ) -> tuple[int, int, list[RejectedItem]]:
        """Dávkový zápis s idempotencí. Vrací (accepted, duplicate, rejected).

        Kontrakt i chování zrcadlí ``AppEventService.create_batch`` (mobil na
        něj má stejnou frontovou logiku): duplicita NENÍ chyba, selhání celého
        statementu odmítne celou dávku a klient ji pošle znovu.
        """
        duplicates = 0
        rejected: list[RejectedItem] = []
        pending: list[tuple[int, dict]] = []
        seen_keys: set[str] = set()

        for idx, item in enumerate(items):
            if item.idempotency_key in seen_keys:
                duplicates += 1
                continue
            row = self.build_row(item, user_id, device)
            if row is None:
                rejected.append(RejectedItem(index=idx, reason="empty_error_kind"))
                continue
            seen_keys.add(item.idempotency_key)
            pending.append((idx, row))

        accepted = 0
        try:
            accepted = await self.repo.create_batch_bulk(
                [row for _, row in pending]
            )
            duplicates += len(pending) - accepted
        except Exception as exc:
            # Typicky FieldCryptoError (chybí DATA_ENCRYPTION_KEY → fail-fast,
            # žádný plaintext do DB) nebo výpadek DB. Session může být otrávená.
            await self.db.rollback()
            logger.warning(
                "app_error.bulk_insert_failed",
                user_id=user_id,
                items=len(pending),
                error=type(exc).__name__,
            )
            rejected += [
                RejectedItem(index=idx, reason=type(exc).__name__)
                for idx, _ in pending
            ]

        if accepted > 0:
            await self.db.commit()

        logger.info(
            "app_error.batch_processed",
            user_id=user_id,
            accepted=accepted,
            duplicates=duplicates,
            rejected=len(rejected),
        )
        return accepted, duplicates, rejected

    # ── Vyhodnocování ───────────────────────────────────────────────────────
    async def summary(
        self,
        *,
        days: int,
        group_by: str,
        user_id: Optional[int],
        limit: int = 25,
    ) -> dict:
        """„Co se nejčastěji rozbíjí" — agregace za posledních ``days`` dní."""
        if group_by not in GROUP_COLUMNS:
            group_by = "kind"
        days = max(1, min(int(days), MAX_SUMMARY_DAYS))
        since = datetime.now(timezone.utc) - timedelta(days=days)

        # ⚠️ UŽIVATELSKÝ pohled (user_id != None) NIKDY neukazuje serverové
        # řádky — ty jsou provozní log infrastruktury a od 2026-08 můžou nést
        # ``user_id`` (podmíněně souhlasem, viz utils/logging_telemetry).
        # Bez tohohle filtru by se uživateli do „mých chyb" začaly míchat
        # poruchy backendu. Admin pohled (user_id=None) je má vidět.
        from utils.logging_telemetry import SERVER_SOURCES

        exclude = set(SERVER_SOURCES) if user_id is not None else None
        rows = await self.repo.aggregate(
            group_by, since, user_id=user_id, limit=limit, exclude_sources=exclude
        )
        total_rows, total_events = await self.repo.totals(
            since, user_id=user_id, exclude_sources=exclude
        )

        groups = []
        for r in rows:
            key = r[0]
            groups.append(
                {
                    "key": "—" if key is None else str(key),
                    "count": int(r[1] or 0),
                    "events": int(r[2] or 0),
                    "first_seen": r[3],
                    "last_seen": r[4],
                    "sample_kind": r[5],
                    "sample_endpoint": r[6],
                    "sample_http_status": r[7],
                    "sample_screen": r[8],
                    "sample_device_model": r[9],
                    "sample_app_version": r[10],
                    "device_variants": int(r[11] or 0),
                }
            )
        return {
            "days": days,
            "group_by": group_by,
            "total_events": total_events,
            "total_rows": total_rows,
            "groups": groups,
            "generated_at": datetime.now(timezone.utc),
        }

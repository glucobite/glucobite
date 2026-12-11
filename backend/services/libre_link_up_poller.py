"""
LibreLinkUp (LLU) serverový poller — redundance pro Libre CGM (2026-07).

CO TO DĚLÁ
----------
Python port mobilního LLU flow (``mobile/lib/core/services/libre_link_up_service.dart``).
Čte glukózu z **LibreLinkUp cloudu** (Abbott) přes maskovaný follower API a ukládá
ji do ``glucose_readings`` se ``source='libre_api'`` — paralelně k telefonní cestě.
Server tak sbírá Libre 24/7 NEZÁVISLE na telefonu → žádné díry v datech pro model.

Datový tok::

    Libre senzor -> LibreLinkUp cloud -> (LLU API) -> TENTO poller (server, 24/7)
                 -> glucose_readings (source='libre_api')

Telefon má vlastní real-time cestu (Dart) pro alarmy; server je **redundantní
24/7 záloha** (dorovná díry). Obě používají STEJNÝ ``idempotency_key =
libre_api_{epoch}`` → server duplicity zahodí, žádné zdvojení dat.

MASKOVÁNÍ (KRITICKÉ)
--------------------
User-Agent NESMÍ obsahovat „Dart"/„python" — Abbott by request odmítl (403).
Posíláme se jako iOS LibreLinkUp app (viz :func:`_base_headers`).

BEZPEČNOST
----------
- Creds (email+heslo) posílá MOBIL (POST /libre/connect) nebo seed skript; držíme
  je **Fernet-šifrované** (``settings.cred_encryption_key``). NIKDY se nelogují
  (chyby jen typem výjimky). Fail-closed bez šifrovacího klíče (řeší volající).

ODCHYLKY OD DEXCOM VZORU (a proč)
---------------------------------
1. **Token cache** (in-memory, per-user): LLU vydává expirující bearer token a
   je citlivější na rate-limit loginu než Dexcom Share (pydexcom re-autentizuje
   každé volání). Cachujeme token do jeho expirace (mirror mobilu, který token
   drží a re-loginuje jen na 401) → 60s kadence je Abbott-safe. Cache je
   procesní; restart = čerstvý login.
2. **SENSOR-ACTIVE GUARD**: Libre jako jediný zdroj umí říct, jestli je senzor
   nalepený (``/connections`` → objekt ``sensor``). Od 8/2026 tahle logika žije
   ve SDÍLENÉ vrstvě :mod:`services.cgm_ingest_guard` (registr CGM zdrojů), aby
   Libre a Dexcom neměly dvě různé pravdy — a **už neblokuje ingest**: hodnoty
   bez aktivního senzoru se ULOŽÍ a jen OZNAČÍ (``quality_flag``). Blokace dřív
   vytvářela tichou díru v datech (a tím i v alarmech), aniž by chránila bolus —
   telefonní cesta žádný guard nemá. Detail: docstring guardu.
3. **Časové pásmo**: Abbottův ``Timestamp`` je lokální čas účtu → lokalizujeme
   ho přes ``settings.tz`` a převedeme na UTC. Epoch (a tím idempotency_key) tak
   sedí s mobilem, pokud telefon běží ve stejné tz jako ``settings.tz``.

CO JE CHYBA A CO NORMÁLNÍ STAV (2026-08-16)
-------------------------------------------
Změna z 8/2026 (bod 2 výš) přinesla jeden GET na ``/graph`` navíc: sáhneme na
graf i tehdy, když Abbott v ``/connections`` říká, že senzor NENÍ. Je to záměr
(fail-open kvůli alarmům), ale Abbott takový dotaz může odmítnout 4xx. To NENÍ
vada appky — ptáme se na data pacienta, který zrovna nic neměří.

Proto:

* ``sensor NENÍ ∧ selhal /graph ∧ 4xx`` → ``status="no_sensor_no_graph"``,
  log ``INFO``. Nic dalšího se neztišuje — 5xx, síť, auth i jakékoli selhání
  se ŽIVÝM senzorem zůstávají ``logger.error("libre.fetch_failed")``.
* Že se data reálně sbírají, hlídá POZITIVNÍ detekce v
  :mod:`tasks.libre_sync` (``libre.ingest_stale``): kouká na „kdy naposledy
  sync prošel", ne na „přišla chyba". Bez ní by ztišení mohlo zakrýt výpadek.
* Chyby nesou ``stage`` + ``status`` (viz :class:`_LluError`) → v logu je vidět,
  KDE a s JAKÝM kódem to spadlo (dřív jen ``_LluError``, což neřeklo nic).

KOHO SLEDUJEME (INT01, Q16 B, 2026-09-25)
-----------------------------------------
Jeden LLU účet může sledovat víc lidí. ``connect`` se při > 1 člověku zeptá
(``LLU_MULTIPLE_PATIENTS``), poller pak bere VŽDY jen uložené ``patient_id``
(nikdy ho nepřepíše) a když člověk ze seznamu zmizí, nebere nic a vrátí
``patient_missing`` (vidět v ``GET /libre/status``). Detail u
:data:`LLU_MULTIPLE_PATIENTS`.
"""
import hashlib
import re
import time
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.libre_connection import LibreConnection
from schemas.glucose import GlucoseReadingItem
from schemas.libre import LLU_HOST_PATTERN
from services import cgm_ingest_guard as cgm_guard
from services.glucose_service import GlucoseService
from utils.logging import get_logger

logger = get_logger(__name__)

# --- Konstanty -------------------------------------------------------------
LLU_VERSION = "4.16.0"  # Abbott minimumVersion; jediná konstanta, bumpni při změně
_DEFAULT_HOST = "api-eu.libreview.io"
# Jediný zdroj pravdy o povoleném tvaru hostu je schemas/libre.py (tam ho vidí
# i validace požadavku) — tady se jen zkompiluje.
_LLU_HOST_RE = re.compile(LLU_HOST_PATTERN)


def _safe_host(host: Optional[str]) -> str:
    """⛔ ANTI-SSRF (2026-08-28): host, na který se smí volat, musí být Abbott.

    Tři místa, odkud sem host teče, a všechna byla dřív bez kontroly:
      1. ``connect(region=...)`` — přímo z požadavku klienta (schéma už má
         pattern, tohle je druhá vrstva pro seed skripty a přímé volání),
      2. ``_login`` region redirect — host se skládá z ``data["region"]``,
         tedy z ODPOVĚDI vzdálené strany,
      3. ``libre_connections.region`` z DB — to, co se tam kdysi uložilo,
         se používá při KAŽDÉM tiknutí polleru (i s creds uživatele).

    Nevalidní host se nezvedne jako chyba (nechceme kvůli tomu shodit sběr CGM),
    ale spadne na výchozí EU host + zaloguje se.
    """
    h = (host or "").strip().lower()
    if _LLU_HOST_RE.match(h):
        return h
    if h:
        logger.warning("libre.host_rejected", host=h[:64])
    return _DEFAULT_HOST
# ⭐ Jedna konstanta převodu (majitel 27. 10. 2026) — zdroj pravdy glucose_stats.
from services.glucose_stats import MGDL_PER_MMOL  # noqa: E402
MIN_MMOL = 0.5
MAX_MMOL = 40.0

# ⚠️ ZDROJ PRAVDY SE PŘESUNUL (2026-08): životnost i celé vyhodnocení senzoru
# žije v `services/cgm_ingest_guard.py` (LIBRE_SENSOR_LIFETIME_DAYS). Tahle
# konstanta je jen re-export kvůli zpětné kompatibilitě volajících; NEMĚŇ ji
# tady, změna by se nikde neprojevila.
SENSOR_LIFETIME_DAYS = cgm_guard.LIBRE_SENSOR_LIFETIME_DAYS

# Původní odůvodnění hodnoty (platí dál). Permisivní hodnota
# (pokrývá Libre 2 / 2 Plus / 3 / 3 Plus = 14–15 d) → guard odmítne až JASNĚ po
# konci životnosti, nikdy falešně nezablokuje platný senzor (to by vytvořilo
# přesně ty díry, kvůli kterým poller existuje). Zbytkové fantomové hodnoty po
# expiraci řeší dedup (zamrzlý Timestamp → stejný idempotency_key → duplicita).
# Pozn.: pole ``sensor.w`` z /connections ZÁMĚRNĚ nebereme jako životnost —
# mobil ho pozoroval jako w=60 (= warm-up minuty, ne dny) a taky ho ignoruje.

_HTTP_TIMEOUT = httpx.Timeout(20.0)

# Bezpečnostní rezerva před expirací tokenu (s) — re-login s předstihem.
_AUTH_SAFETY_MARGIN_S = 120
# Fallback TTL tokenu, když LLU nevrátí authTicket.expires (s).
_AUTH_FALLBACK_TTL_S = 50 * 60

# Přípustný náskok razítka do budoucna (hodinový posun / drobný clock skew).
_FUTURE_SKEW = timedelta(minutes=5)


class _LluError(Exception):
    """Obecná LLU chyba (síť / 5xx / neočekávaný payload).

    Nese ``stage`` (login/connections/graph) a ``status`` (HTTP kód, když je).
    Bez toho se do logu dostal jen ``type(e).__name__`` = ``_LluError``, což
    o příčině neřeklo NIC — přesně proto se 8/2026 nedalo z hlášky
    ``libre.fetch_failed`` poznat, jestli jde o síť, Abbottův 400, nebo náš bug.
    Řetězce jsou stavěné VÝHRADNĚ z konstant a HTTP kódu → do logu se jimi
    nemůže dostat e-mail, token ani hodnota glykémie.
    """

    def __init__(self, code: str, *, stage: str = "", status: Optional[int] = None):
        super().__init__(code)
        self.code = code
        self.stage = stage
        self.status = status


class _LluAuthError(_LluError):
    """Auth chyba (401/403 nebo login bez tokenu = špatné creds)."""


# ── VÝBĚR ČLOVĚKA (INT01, Q16 B, 25. 9. 2026) ──────────────────────────────
# Jeden LLU účet umí sledovat VÍC lidí (rodič → dítě, kamarád …). Do 25. 9.
# se bral vždy ``data[0]`` z /connections a KAŽDÝ tik tím přepsal uložené
# ``patient_id`` ⇒ stačilo, aby Abbott prohodil pořadí, a do glukózy (i alarmů)
# tekla CIZÍ glykémie. Majitel (Q16 🔁 B): *„při připojení se zeptat ‚koho
# sledovat?', pak brát vždy jen toho (uložené patient_id se nikdy nepřepíše
# jiným); zmizí-li ze seznamu ⇒ data se přestanou brát a appka to řekne."*
#
# Kontrakt pro mobil je v docs/audit-realizace-2026-09-25/vlny/zaznamy/V1-G1.md.
LLU_MULTIPLE_PATIENTS = "LLU_MULTIPLE_PATIENTS"
LLU_PATIENT_NOT_FOUND = "LLU_PATIENT_NOT_FOUND"

PATIENT_STATUS_OK = "ok"
PATIENT_STATUS_MISSING = "patient_missing"
PATIENT_STATUS_SELECTION_REQUIRED = "patient_selection_required"

#: Stav výběru člověka z posledního tiku polleru / připojení, per user_id.
#: ⚠️ Procesní paměť (scheduler běží ve stejném procesu jako API, single
#: instance) — bez migrace (sloupec pro stav neexistuje, zadání: „migrace ne").
#: Po restartu je stav „neznámý" (None), dokud neproběhne první tik (~60 s).
_patient_state: dict[int, dict] = {}


def patient_state(user_id: int) -> Optional[dict]:
    """``{"status", "patients_count", "checked_at"}`` nebo ``None`` (nevím)."""
    st = _patient_state.get(user_id)
    return dict(st) if st else None


def _set_patient_state(user_id: int, status: str, count: Optional[int]) -> None:
    _patient_state[user_id] = {
        "status": status,
        "patients_count": count,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


class LluPatientChoiceError(ValueError):
    """Připojení nejde dokončit bez (platné) volby člověka.

    ``code`` = :data:`LLU_MULTIPLE_PATIENTS` / :data:`LLU_PATIENT_NOT_FOUND`,
    ``patients`` = ``[{"patient_id", "initials"}]`` (jen iniciály — celé jméno
    z Abbottu serverem neprochází ven ani do logu).
    """

    def __init__(self, code: str, patients: list[dict]):
        super().__init__(code)
        self.code = code
        self.patients = patients


def _patient_id_of(connection: object) -> Optional[str]:
    if not isinstance(connection, dict):
        return None
    pid = connection.get("patientId")
    if pid is None or pid == "":
        return None
    return str(pid)


def _initials(connection: dict) -> str:
    parts = []
    for key in ("firstName", "lastName"):
        v = connection.get(key)
        if isinstance(v, str) and v.strip():
            parts.append(v.strip()[0].upper() + ".")
    return " ".join(parts) or "?"


def _patients_summary(connections: list) -> list[dict]:
    """``[{"patient_id", "initials"}]`` v pořadí, jak je vrátil Abbott."""
    out = []
    for c in connections:
        pid = _patient_id_of(c)
        if pid is not None:
            out.append({"patient_id": pid, "initials": _initials(c)})
    return out


def status_patient_fields(user_id: int, stored_patient_id: Optional[str]) -> dict:
    """Pole výběru člověka pro ``GET /libre/status`` (kontrakt V1-B)."""
    st = _patient_state.get(user_id) or {}
    return {
        "patient_id": stored_patient_id,
        "patient_status": st.get("status"),
        "patients_count": st.get("patients_count"),
    }


def _as_connection_list(raw: object) -> list:
    """Zpětná kompatibilita: dřív ``_get_connections`` vracel jeden dict."""
    if isinstance(raw, dict):
        return [raw]
    return list(raw) if isinstance(raw, list) else []


@dataclass
class _LluSession:
    token: str
    account_id: str  # sha256(userId) — Abbott account-id hlavička
    host: str        # api-XX.libreview.io (po případném region redirectu)
    patient_id: Optional[str]
    expires_at: float  # epoch s


# Procesní token cache (per user_id). NENÍ persistovaná — restart = čerstvý login
# (mirror mobilu). Scheduler běží single-instance pod advisory lockem a uživatele
# zpracovává sériově → žádný souběžný přístup ke stejnému klíči.
_auth_cache: dict[int, _LluSession] = {}


def _base_headers() -> dict:
    """Hlavičky maskující iOS LibreLinkUp app. User-Agent NESMÍ obsahovat 'Dart'
    ani 'python' — Abbott by request odmítl (403)."""
    return {
        "User-Agent": f"LibreLinkUp/{LLU_VERSION} (iPhone; iOS 17.4.1; Scale/3.00)",
        "product": "llu.ios",
        "version": LLU_VERSION,
        "content-type": "application/json",
        # 'br' záměrně vynecháno — bez brotli závislosti by nešel dekódovat.
        "accept-encoding": "gzip, deflate",
        "cache-control": "no-cache",
        "connection": "Keep-Alive",
    }


def _is_num(x: object) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _parse_glucose_value(measurement: dict, unit_fallback: object = None):
    """Port ``LibreLinkUpGlucoseParser`` (GB-005). Vrací (mmol, mgdl) nebo None.
    Jednotka a odpovídající pole jsou POVINNÉ; nejednoznačný payload fail-closed.

    GlucoseUnits: 0 = mmol/L (pole ``Value``), 1 = mg/dL (pole ``ValueInMgPerDl``).
    """
    raw_unit = measurement.get("GlucoseUnits")
    if raw_unit is None:
        raw_unit = unit_fallback
    if not _is_num(raw_unit):
        return None
    unit_code = int(raw_unit)
    if float(raw_unit) != float(unit_code):
        return None

    if unit_code == 0:
        raw_mmol = measurement.get("Value")
        if not _is_num(raw_mmol):
            return None
        value_mmol = float(raw_mmol)
        raw_mgdl = measurement.get("ValueInMgPerDl")
        value_mgdl = float(raw_mgdl) if _is_num(raw_mgdl) else value_mmol * MGDL_PER_MMOL
        # ⭐ Jedna konstanta (majitel 27. 10. 2026): když Abbott poslal i mg/dL,
        # mmol počítáme NAŠÍM faktorem — stejně jako Dexcom a Syai. Bez mg/dL
        # zůstává mmol od Abbottu (nic se nevymýšlí).
        if _is_num(raw_mgdl):
            value_mmol = value_mgdl / MGDL_PER_MMOL
    elif unit_code == 1:
        raw_mgdl = measurement.get("ValueInMgPerDl")
        if not _is_num(raw_mgdl):
            return None
        value_mgdl = float(raw_mgdl)
        value_mmol = value_mgdl / MGDL_PER_MMOL
    else:
        return None

    if not (MIN_MMOL <= value_mmol <= MAX_MMOL):
        return None
    return value_mmol, value_mgdl


def _parse_abbott_timestamp_utc(ts: str, tz: ZoneInfo) -> Optional[datetime]:
    """Port ``_parseAbbottTimestamp`` → aware UTC datetime nebo None.

    Abbott formát: "M/d/yyyy h:mm:ss a" (US locale, 12h). Je to LOKÁLNÍ čas účtu →
    lokalizujeme přes ``tz`` (settings.tz) a převedeme na UTC. Tím epoch (a
    idempotency_key) sedí s mobilem, pokud telefon běží ve stejné tz.
    """
    if not ts or not isinstance(ts, str):
        return None
    # 1) ISO 8601 (některé odpovědi)
    try:
        iso = datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
        if iso.tzinfo is not None:
            return iso.astimezone(timezone.utc)
        return iso.replace(tzinfo=tz).astimezone(timezone.utc)
    except (ValueError, TypeError):
        pass
    # 2) "M/d/yyyy h:mm:ss a"
    try:
        parts = ts.strip().split(" ")
        if len(parts) >= 2:
            date_parts = parts[0].split("/")
            time_parts = parts[1].split(":")
            ampm = parts[2].upper() if len(parts) > 2 else ""
            if len(date_parts) == 3 and len(time_parts) == 3:
                month = int(date_parts[0])
                day = int(date_parts[1])
                year = int(date_parts[2])
                hour = int(time_parts[0])
                minute = int(time_parts[1])
                second = int(time_parts[2])
                if ampm == "PM" and hour < 12:
                    hour += 12
                if ampm == "AM" and hour == 12:
                    hour = 0
                local = datetime(year, month, day, hour, minute, second, tzinfo=tz)
                return local.astimezone(timezone.utc)
    except (ValueError, TypeError):
        pass
    return None


class LibreLinkUpPoller:
    """Server-side LibreLinkUp: připojení (šifrované creds) + 24/7 poller."""

    def __init__(self, db: AsyncSession, encryption_key: str) -> None:
        self.db = db
        self._fernet = Fernet(
            encryption_key.encode() if isinstance(encryption_key, str) else encryption_key
        )

    # -- šifrování ------------------------------------------------------------

    def _encrypt(self, plain: str) -> str:
        return self._fernet.encrypt(plain.encode()).decode()

    def _decrypt(self, enc: str) -> str:
        try:
            return self._fernet.decrypt(enc.encode()).decode()
        except InvalidToken as e:
            logger.error("libre.creds.decrypt_failed")
            raise ValueError("Failed to decrypt Libre credentials") from e

    async def _get_connection(self, user_id: int) -> Optional[LibreConnection]:
        result = await self.db.execute(
            select(LibreConnection).where(LibreConnection.user_id == user_id)
        )
        return result.scalar_one_or_none()

    @staticmethod
    def _tz() -> ZoneInfo:
        from config import settings
        try:
            return ZoneInfo(settings.tz or "Europe/Prague")
        except Exception:  # neznámá tz → bezpečný default
            return ZoneInfo("Europe/Prague")

    async def _user_tz(self, user_id: int) -> ZoneInfo:
        """AUD8-M3-001: per-user IANA tz (P-04, `user_profiles.timezone`).

        Abbottův Timestamp je LOKÁLNÍ čas účtu bez offsetu → musíme ho lokalizovat
        stejnou tz jako mobil (ten používá tz zařízení). Dřív se použila GLOBÁLNÍ
        `settings.tz` (Praha) → u ne-pražského účtu se epoch (a tím idempotency_key
        + uložený UTC) rozešel s mobilem → dvojí zápis + posun času. Teď časujeme
        dle tz uživatele; fallback = settings.tz/Praha, když profil tz nemá.
        """
        try:
            from models.user_profile import UserProfile
            res = await self.db.execute(
                select(UserProfile.timezone).where(
                    UserProfile.user_id == user_id
                )
            )
            tzname = res.scalar_one_or_none()
            if tzname:
                return ZoneInfo(tzname)
        except Exception:  # neznámá/chybějící tz → bezpečný fallback
            pass
        return self._tz()

    # -- LLU HTTP flow -------------------------------------------------------

    @staticmethod
    def _auth_headers(sess: _LluSession, email: str) -> dict:
        h = _base_headers()
        h["authorization"] = f"Bearer {sess.token}"
        if sess.account_id:
            h["account-id"] = sess.account_id
        h["login-id"] = email
        return h

    async def _login(
        self, client: httpx.AsyncClient, email: str, password: str,
        host: str, redirects: int = 0,
    ) -> _LluSession:
        """POST /llu/auth/login (+ region redirect). Nikdy neloguje creds/token."""
        url = f"https://{host}/llu/auth/login"
        resp = await client.post(
            url, json={"email": email, "password": password}, headers=_base_headers()
        )
        if resp.status_code in (401, 403):
            raise _LluAuthError(
                f"login_http_{resp.status_code}", stage="login",
                status=resp.status_code,
            )
        if resp.status_code != 200:
            raise _LluError(
                f"login_http_{resp.status_code}", stage="login",
                status=resp.status_code,
            )

        data = (resp.json() or {}).get("data") or {}

        # Region redirect (JSON pole, ne HTTP redirect) → retry na novém hostu.
        if data.get("redirect") is True and data.get("region") and redirects < 3:
            # ⛔ ANTI-SSRF: region přichází z ODPOVĚDI vzdálené strany → přes
            # _safe_host (nevalidní tvar spadne na výchozí EU host).
            new_host = _safe_host(f"api-{data['region']}.libreview.io")
            return await self._login(client, email, password, new_host, redirects + 1)

        ticket = data.get("authTicket") or {}
        token = ticket.get("token")
        if not token:
            # 200 bez tokenu = typicky špatné creds.
            raise _LluAuthError("login_no_token", stage="login")

        user = data.get("user") or {}
        user_id_raw = user.get("id")
        account_id = (
            hashlib.sha256(str(user_id_raw).encode()).hexdigest()
            if user_id_raw not in (None, "")
            else ""
        )
        expires = ticket.get("expires")
        expires_at = (
            float(expires) if _is_num(expires) else time.time() + _AUTH_FALLBACK_TTL_S
        )
        return _LluSession(
            token=token, account_id=account_id, host=host,
            patient_id=None, expires_at=expires_at,
        )

    async def _get_connections(
        self, client: httpx.AsyncClient, sess: _LluSession, email: str
    ) -> list:
        """GET /llu/connections → CELÝ seznam sledovaných lidí (INT01, Q16 B).

        ⛔ Do 25. 9. 2026 vracel jen ``data[0]`` — a volající si toho „prvního"
        uložili jako pacienta. Kterého člověka brát, rozhoduje VOLAJÍCÍ podle
        uloženého ``patient_id`` (poller) nebo volby uživatele (``connect``).
        """
        url = f"https://{sess.host}/llu/connections"
        resp = await client.get(url, headers=self._auth_headers(sess, email))
        if resp.status_code in (401, 403):
            raise _LluAuthError(
                f"connections_http_{resp.status_code}", stage="connections",
                status=resp.status_code,
            )
        if resp.status_code != 200:
            raise _LluError(
                f"connections_http_{resp.status_code}", stage="connections",
                status=resp.status_code,
            )
        data = (resp.json() or {}).get("data")
        if not isinstance(data, list) or not data:
            raise _LluError("no_connections", stage="connections")
        people = [c for c in data if isinstance(c, dict)]
        if not people:
            raise _LluError("bad_connection", stage="connections")
        return people

    async def _get_graph(
        self, client: httpx.AsyncClient, sess: _LluSession,
        patient_id: str, email: str,
    ) -> dict:
        """GET /llu/connections/{patientId}/graph → connection + graphData."""
        url = f"https://{sess.host}/llu/connections/{patient_id}/graph"
        resp = await client.get(url, headers=self._auth_headers(sess, email))
        if resp.status_code in (401, 403):
            raise _LluAuthError(
                f"graph_http_{resp.status_code}", stage="graph",
                status=resp.status_code,
            )
        if resp.status_code != 200:
            raise _LluError(
                f"graph_http_{resp.status_code}", stage="graph",
                status=resp.status_code,
            )
        data = (resp.json() or {}).get("data")
        return data if isinstance(data, dict) else {}

    # -- SENSOR-ACTIVE GUARD -------------------------------------------------

    @staticmethod
    def _sensor_state(connection: dict, now: datetime):
        """Stav senzoru z ``/connections`` — deleguje na SDÍLENOU vrstvu.

        Logika se od 8/2026 nežije tady, ale v
        :func:`services.cgm_ingest_guard.libre_sensor_state`, aby Libre a Dexcom
        (a příští zdroje) měly JEDNU pravdu. Sémantika se nezměnila.
        """
        return cgm_guard.libre_sensor_state(connection, now)

    @staticmethod
    def _with_absence(conn, state, now: datetime):
        """O112 B (V4-20): doplní do stavu okamžik PRVNÍHO „senzor není".

        * „není" a v DB nic ⇒ zapíše ``conn.sensor_absent_since = now``
          (vrací ``first=True``, volající commitne),
        * „není" a v DB čas je ⇒ ⛔ neposouvá ho (první zůstává první),
        * „je" ⇒ čas smaže (senzor se vrátil / nový senzor),
        * „nevíme" (``known=False``) ⇒ beze změny.

        Vrací ``(stav s absent_since, first)``. ⛔ Nic se nezahazuje; guard
        podle toho jen označuje (hypo nikdy — ``cgm_ingest_guard`` krok 5).
        """
        if not state.known:
            return state, False
        since = getattr(conn, "sensor_absent_since", None)
        if state.present is False:
            first = since is None
            if first:
                since = now
                conn.sensor_absent_since = now
            return replace(state, absent_since=since), first
        if state.present is True and since is not None:
            conn.sensor_absent_since = None
        return state, False

    @classmethod
    def _sensor_active(cls, connection: dict, now: datetime):
        """Zpětně kompatibilní obal: (is_active, sensor_info).

        Používá ``scripts/seed_libre_connection.py`` k výpisu stavu. Poller sám
        už pracuje se ``SensorState`` (viz :meth:`_sensor_state`).
        """
        state = cls._sensor_state(connection, now)
        info = {
            "serial": state.serial,
            "activated_at": state.activated_at,
            "expires_at": state.expires_at,
        }
        is_active = bool(state.present) and state.expired is not True
        return is_active, info

    # -- parsování bodů → GlucoseReadingItem ---------------------------------

    def _append_item(self, items: list, measurement: dict, unit_fallback,
                     sensor_serial, tz: ZoneInfo, now: datetime) -> None:
        if not isinstance(measurement, dict):
            return
        parsed = _parse_glucose_value(measurement, unit_fallback)
        if parsed is None:
            return
        value_mmol, value_mgdl = parsed
        ts_str = measurement.get("Timestamp")
        ts_utc = _parse_abbott_timestamp_utc(ts_str, tz) if isinstance(ts_str, str) else None
        if ts_utc is None:
            return
        if ts_utc > now + _FUTURE_SKEW:  # razítko z budoucna → zahoď (mirror mobilu)
            return
        epoch_s = int(ts_utc.timestamp())
        try:
            items.append(GlucoseReadingItem(
                value=round(value_mmol, 2),
                timestamp=ts_utc,
                source="libre_api",
                sensor_serial=sensor_serial,
                raw_value=int(round(value_mgdl)),
                is_calibration=False,
                idempotency_key=f"libre_api_{epoch_s}",
            ))
        except Exception:  # validace schématu selhala → přeskoč bod (nikdy neshoď)
            return

    def _graph_to_items(self, graph: dict, sensor_serial, tz: ZoneInfo,
                        now: datetime) -> list:
        """Aktuální hodnota (connection.glucoseMeasurement, ~1min kadence) +
        graphData[] (zacelení děr). Dedup v rámci batche přes idempotency_key."""
        items: list = []
        connection = graph.get("connection") or {}
        current = connection.get("glucoseMeasurement") or {}
        unit_fallback = current.get("GlucoseUnits") if isinstance(current, dict) else None

        # Aktuální hodnota — kvůli ~1min kadenci (projde i 10min label práh).
        self._append_item(items, current, unit_fallback, sensor_serial, tz, now)

        # Historie graphData[] — na zacelení děr po výpadku.
        graph_data = graph.get("graphData")
        if isinstance(graph_data, list):
            for item in graph_data:
                if isinstance(item, dict):
                    self._append_item(items, item, unit_fallback, sensor_serial, tz, now)

        # Dedup v rámci batche (drží první výskyt klíče).
        seen: set = set()
        out: list = []
        for it in items:
            if it.idempotency_key in seen:
                continue
            seen.add(it.idempotency_key)
            out.append(it)
        return out[:1440]  # bezpečnostní strop (schéma batche = max 1440)

    # -- připojení / odpojení / stav -----------------------------------------

    async def connect(self, user_id: int, email: str, password: str,
                      region: str = _DEFAULT_HOST,
                      patient_id: Optional[str] = None) -> bool:
        """Ověří creds testovacím loginem + connections, pak je uloží šifrovaně
        (upsert). ValueError("BAD_CREDENTIALS") / ValueError("LIBRE_UNAVAILABLE").

        VÝBĚR ČLOVĚKA (INT01, Q16 B):
          * ``patient_id`` zadané ⇒ musí být v seznamu účtu, jinak
            :class:`LluPatientChoiceError` (``LLU_PATIENT_NOT_FOUND``),
          * nezadané + účet sleduje 1 člověka ⇒ ten (beze změny proti dřívějšku),
          * nezadané + účet sleduje víc lidí ⇒ :class:`LluPatientChoiceError`
            (``LLU_MULTIPLE_PATIENTS``) se seznamem; NIC se neuloží.
        """
        host = _safe_host(region)  # ⛔ ANTI-SSRF (2. vrstva za pydantic patternem)
        try:
            async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
                sess = await self._login(client, email, password, host)
                connections = _as_connection_list(
                    await self._get_connections(client, sess, email)
                )
        except _LluAuthError as e:
            logger.warning("libre.connect.failed", user_id=user_id, error=type(e).__name__)
            raise ValueError("BAD_CREDENTIALS") from e
        except Exception as e:  # síť / 5xx / no_connections
            logger.warning("libre.connect.failed", user_id=user_id, error=type(e).__name__)
            raise ValueError("LIBRE_UNAVAILABLE") from e

        patients = _patients_summary(connections)
        ids = [p["patient_id"] for p in patients]
        if patient_id is not None:
            patient_id = str(patient_id)
            if patient_id not in ids:
                logger.warning("libre.connect.patient_not_found", user_id=user_id,
                               patients_count=len(ids))
                raise LluPatientChoiceError(LLU_PATIENT_NOT_FOUND, patients)
        elif len(ids) > 1:
            # ⛔ Nehádat `data[0]` — zeptat se uživatele (Q16 B).
            logger.info("libre.connect.multiple_patients", user_id=user_id,
                        patients_count=len(ids))
            raise LluPatientChoiceError(LLU_MULTIPLE_PATIENTS, patients)
        else:
            patient_id = ids[0] if ids else None

        enc_e = self._encrypt(email)
        enc_p = self._encrypt(password)
        existing = await self._get_connection(user_id)
        if existing:
            existing.enc_email = enc_e
            existing.enc_password = enc_p
            existing.region = sess.host or host
            existing.patient_id = patient_id
            existing.is_active = True
            existing.updated_at = datetime.now(timezone.utc)
        else:
            self.db.add(LibreConnection(
                user_id=user_id, enc_email=enc_e, enc_password=enc_p,
                region=sess.host or host, patient_id=patient_id, is_active=True,
            ))
        await self.db.commit()
        _auth_cache[user_id] = sess  # warm cache (ušetří hned první re-login)
        if patient_id:
            _set_patient_state(user_id, PATIENT_STATUS_OK, len(ids))
        else:
            _patient_state.pop(user_id, None)
        logger.info("libre.connected", user_id=user_id)  # NIKDY neloguj creds
        return True

    async def disconnect(self, user_id: int) -> bool:
        conn = await self._get_connection(user_id)
        if not conn:
            return False
        conn.is_active = False
        conn.enc_email = ""
        conn.enc_password = ""
        conn.patient_id = None
        conn.updated_at = datetime.now(timezone.utc)
        await self.db.commit()
        _auth_cache.pop(user_id, None)
        _patient_state.pop(user_id, None)
        logger.info("libre.disconnected", user_id=user_id)
        return True

    async def get_status(self, user_id: int) -> dict:
        conn = await self._get_connection(user_id)
        if not conn or not conn.is_active:
            return {"connected": False}
        return {
            "connected": True,
            "region": conn.region,
            "last_sync": conn.last_sync_at.isoformat() if conn.last_sync_at else None,
            "sensor_serial": conn.sensor_serial,
            "sensor_activated_at": (
                conn.sensor_activated_at.isoformat() if conn.sensor_activated_at else None
            ),
            "sensor_expires_at": (
                conn.sensor_expires_at.isoformat() if conn.sensor_expires_at else None
            ),
            **status_patient_fields(user_id, conn.patient_id),
        }

    # -- 24/7 poller (creds z DB) --------------------------------------------

    async def sync_from_db(self, user_id: int) -> dict:
        """Jeden sync: creds z DB → (token cache / login) → connections →
        SENSOR-ACTIVE GUARD → graph → dedup insert do glucose_readings."""
        conn = await self._get_connection(user_id)
        if not conn or not conn.is_active or not conn.enc_email:
            return {"status": "disabled", "reason": "not_connected"}

        try:
            email = self._decrypt(conn.enc_email)
            password = self._decrypt(conn.enc_password)
        except ValueError:
            return {"status": "error", "reason": "decrypt_failed"}

        # ⛔ ANTI-SSRF: region z DB (mohl tam být uložen před zavedením patternu).
        host = _safe_host(conn.region)
        tz = await self._user_tz(user_id)  # AUD8-M3-001: per-user tz (ne globální Praha)
        now = datetime.now(timezone.utc)
        # Předinicializace: kdyby se stav senzoru nepodařilo zjistit, guard
        # dostane „nevím" → nic neoznačí (fail-open směr).
        sensor_state = cgm_guard.SensorState.unknown()

        try:
            async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
                # Token cache — re-login jen když chybí / (skoro) expiroval.
                sess = _auth_cache.get(user_id)
                if sess is None or sess.expires_at - _AUTH_SAFETY_MARGIN_S <= time.time():
                    sess = await self._login(client, email, password, host)
                    _auth_cache[user_id] = sess

                # /connections (+ jeden re-login retry na 401/403)
                try:
                    raw_connections = await self._get_connections(client, sess, email)
                except _LluAuthError:
                    sess = await self._login(client, email, password, host)
                    _auth_cache[user_id] = sess
                    raw_connections = await self._get_connections(client, sess, email)
                connections = _as_connection_list(raw_connections)

                # Persist host (po redirectu).
                if sess.host and sess.host != conn.region:
                    conn.region = sess.host

                # ── VÝBĚR ČLOVĚKA (INT01, Q16 B) ─────────────────────────────
                # ⛔ Uložené `conn.patient_id` se NIKDY nepřepíše jiným. Dřív
                # se tady každý tik bral `data[0]` a přepisoval se jím ⇒ při
                # prohozeném pořadí u Abbotta tekla do DB cizí glykémie.
                ids = [pid for pid in map(_patient_id_of, connections) if pid]
                stored = conn.patient_id
                if stored:
                    connection = next(
                        (c for c in connections if _patient_id_of(c) == stored), None
                    )
                    if connection is None:
                        # Zmizel ze seznamu ⇒ data se přestanou brát a appka
                        # to řekne (/libre/status → patient_status).
                        _set_patient_state(user_id, PATIENT_STATUS_MISSING, len(ids))
                        await self.db.commit()  # jen host; patient_id beze změny
                        logger.warning("libre.patient_missing", user_id=user_id,
                                       patients_count=len(ids))
                        return {"status": PATIENT_STATUS_MISSING,
                                "reason": "stored_patient_not_in_connections",
                                "stage": "connections", "reached_provider": True,
                                "patients_count": len(ids), "sensor_present": None}
                elif len(ids) > 1:
                    # Legacy řádek bez uloženého ID + víc lidí ⇒ NEHÁDAT.
                    _set_patient_state(
                        user_id, PATIENT_STATUS_SELECTION_REQUIRED, len(ids)
                    )
                    await self.db.commit()
                    logger.warning("libre.patient_selection_required",
                                   user_id=user_id, patients_count=len(ids))
                    return {"status": PATIENT_STATUS_SELECTION_REQUIRED,
                            "reason": "multiple_patients_no_choice",
                            "stage": "connections", "reached_provider": True,
                            "patients_count": len(ids), "sensor_present": None}
                else:
                    # 0–1 člověk a nic uloženého ⇒ jediná možnost (nic se
                    # nepřepisuje — nebylo co).
                    connection = connections[0] if connections else {}
                    if ids:
                        conn.patient_id = ids[0]

                patient_id = _patient_id_of(connection)
                sess.patient_id = patient_id
                if patient_id:
                    _set_patient_state(user_id, PATIENT_STATUS_OK, len(ids))

                # SENSOR-ACTIVE GUARD (od 8/2026 přes sdílenou vrstvu) —
                # sensor info persistujeme vždy (pro /status).
                sensor_state = self._sensor_state(connection, now)
                conn.sensor_serial = sensor_state.serial
                conn.sensor_activated_at = sensor_state.activated_at
                conn.sensor_expires_at = sensor_state.expires_at

                # ⛔ ZMĚNA 2026-08: dřív jsme se tady OTOČILI a neingestovali NIC.
                # Teď data stáhneme i bez aktivního senzoru a jen je OZNAČÍME
                # (`quality_flag`). Důvody:
                #   1) ALARMY: kdyby se Abbott o senzoru spletl (nebo uživatel
                #      nasadil nový a `/connections` ještě neaktualizoval), dřív
                #      vznikla tichá díra v datech — i pro noční hypoglykémii.
                #      Fail-open je tady bezpečnostní požadavek, ne pohodlí.
                #   2) Pravidlo projektu „ukládáme VŠE".
                #   3) Guard stejně nikdy nechránil bolus ani IOB — telefonní
                #      cesta (libre_link_up_service.dart) žádný guard nemá a
                #      tytéž hodnoty do DB posílá.
                # Statistiky/dataset si označené hodnoty vyloučí, hypo hodnoty
                # se neoznačují nikdy.

                if not patient_id:
                    await self.db.commit()
                    return {"status": "error", "reason": "no_patient_id",
                            "stage": "connections", "reached_provider": True,
                            "sensor_present": (
                                bool(sensor_state.present)
                                if sensor_state.known else None
                            )}

                # ⭐ O112 → B (V4-20): okamžik PRVNÍHO „senzor není" se drží
                # v DB a guard značí jen měření od něj (⛔ ne zpětně ~12 h
                # z /graph). Nově zapsaný okamžik se COMMITne hned — Abbott bez
                # senzoru často odmítne /graph 4xx a `except` níž dělá rollback;
                # bez commitu by se „první" posouval s každým tikem.
                sensor_state, first_absent = self._with_absence(conn, sensor_state, now)
                if first_absent:
                    await self.db.commit()

                # /graph (+ jeden re-login retry na 401/403)
                try:
                    graph = await self._get_graph(client, sess, patient_id, email)
                except _LluAuthError:
                    sess = await self._login(client, email, password, host)
                    _auth_cache[user_id] = sess
                    graph = await self._get_graph(client, sess, patient_id, email)
        except Exception as e:
            # ⚠️ Cache zneplatňuj JEN u AUTH chyb. Do 8/2026 se zahazovala při
            # KAŽDÉ chybě — takže třeba trvalý 400 na /graph nutil poller
            # k plnému loginu každých 60 s. Abbott login rate-limituje, takže
            # z jednoho neškodného stavu vyrostla skutečná porucha (429/430).
            if isinstance(e, _LluAuthError):
                _auth_cache.pop(user_id, None)
            await self.db.rollback()

            stage = getattr(e, "stage", "") or "unknown"
            reason = getattr(e, "code", None) or type(e).__name__
            status = getattr(e, "status", None)

            # ── NORMÁLNÍ STAV vs. VADA ──────────────────────────────────────
            # Od 8/2026 (guard přes cgm_ingest_guard) sahá poller na /graph
            # I TEHDY, když Abbott v /connections hlásí, že senzor NENÍ — dřív
            # se v tom místě otočil. Ten GET navíc je ZÁMĚR (fail-open kvůli
            # alarmům), ale když ho Abbott odmítne 4xx, není to porucha appky:
            # ptáme se na graf pacienta, který nemá co měřit.
            #
            # Ztišujeme proto jen průnik: Abbott SÁM řekl „senzor není/expiroval"
            # ∧ selhal až /graph ∧ návratový kód je 4xx (ne 5xx, ne síť, ne auth).
            # Cokoli jiného zůstává ERROR.
            no_sensor = bool(sensor_state.known) and (
                sensor_state.present is False or sensor_state.expired is True
            )
            expected_no_sensor = (
                no_sensor
                and stage == "graph"
                and not isinstance(e, _LluAuthError)
                and isinstance(status, int)
                and 400 <= status < 500
            )
            if expected_no_sensor:
                # Pozor: tohle NENÍ „vše v pořádku". Že se data reálně sbírají,
                # hlídá POZITIVNÍ detekce v tasks/libre_sync.py (libre.ingest_stale),
                # která tenhle stav vidí přes `sensor_present` níž.
                logger.info(
                    "libre.sync.no_sensor_no_graph", user_id=user_id,
                    reason=reason, status=status,
                )
                return {
                    "status": "no_sensor_no_graph", "reason": reason,
                    "stage": stage, "fetched": 0, "accepted": 0,
                    "sensor_present": False, "reached_provider": True,
                }

            # 2026-08-16: PŘECHODNÁ síťová chyba (ReadTimeout, ConnectTimeout,
            # ConnectError…) NENÍ důvod budit majitele notifikací.
            #
            # Reálná data: za 48 h dva `ReadTimeout`, a přitom se za tři dny
            # uložilo 4458 měření souvisle — Abbott byl prostě chvíli pomalý
            # a další tik to dohnal. Poplach na telefon z toho dělá jen šum
            # a otupuje pozornost vůči poplachům, na kterých záleží.
            #
            # ⚠️ NEZTIŠUJEME tím detekci — přesně naopak. Že data reálně chodí,
            # hlídá POZITIVNÍ detekce `libre.ingest_stale` v tasks/libre_sync.py
            # („kdy naposledy sync prošel"), ne absence chybové hlášky.
            # Když timeouty přestanou být přechodné, data zestárnou a watchdog
            # zakřičí — a to je ta informace, kterou majitel potřebuje.
            #
            # ERROR zůstává pro: auth (creds/účet), 5xx (Abbott je rozbitý)
            # a cokoli neočekávaného.
            _transient = isinstance(e, httpx.TransportError) and not isinstance(
                e, _LluAuthError
            )
            if _transient:
                # `telemetry=False` → řádek zůstane v docker logu k dohledání,
                # ale nezaloží se z něj chyba v `app_error_log` a tím ani
                # poplach do Home Assistantu. Pojistkou je `libre.ingest_stale`.
                logger.warning(
                    "libre.fetch_failed", user_id=user_id,
                    error=type(e).__name__, reason=reason, stage=stage,
                    status=status, transient=True, telemetry=False,
                )
            else:
                logger.error(
                    "libre.fetch_failed", user_id=user_id,
                    error=type(e).__name__, reason=reason, stage=stage,
                    status=status, transient=False,
                )
            return {
                "status": "error", "reason": reason, "stage": stage,
                # `reached_provider` = došli jsme aspoň k /connections (tedy
                # Abbott odpovídá a creds platí) → pro pozitivní detekci.
                "reached_provider": stage == "graph",
                "sensor_present": (
                    bool(sensor_state.present) if sensor_state.known else None
                ),
            }

        # Jen pro logy/observabilitu: co si o senzoru myslel Abbott při tomhle
        # tiku. NEROZHODUJE o tom, jestli se data uloží (to je vždy ano).
        sensor_active = bool(sensor_state.present) and sensor_state.expired is not True

        items = self._graph_to_items(graph, conn.sensor_serial, tz, now)
        if not items:
            conn.last_sync_at = datetime.now(timezone.utc)
            await self.db.commit()
            return {"status": "ok", "fetched": 0, "accepted": 0, "duplicates": 0,
                    "flagged": 0, "sensor_active": sensor_active,
                    "sensor_present": (
                        bool(sensor_state.present) if sensor_state.known else None
                    ),
                    "reached_provider": True}

        # GUARD KVALITY — jen označí, nikdy nezahodí (viz cgm_ingest_guard).
        guard = cgm_guard.get_guard_by_id("libre_linkup")
        flags: Optional[list] = None
        quality: dict = {}
        if guard is not None:
            try:
                verdict = cgm_guard.evaluate(
                    guard, items, sensor_state=sensor_state, now=now
                )
                flags, quality = verdict.flags, verdict.counts
            except Exception as e:  # guard NESMÍ zdržet ani shodit CGM cestu
                logger.warning("libre.guard.failed", user_id=user_id,
                               error=type(e).__name__)
                flags = None

        accepted, duplicates, rejected = await GlucoseService(self.db).create_batch(
            items, user_id, quality_flags=flags
        )
        conn.last_sync_at = datetime.now(timezone.utc)
        await self.db.commit()
        flagged = sum(1 for f in (flags or []) if f is not None)
        logger.info("libre.sync.done", user_id=user_id, fetched=len(items),
                    accepted=accepted, duplicates=duplicates, rejected=len(rejected),
                    flagged=flagged, sensor_active=sensor_active,
                    quality=quality or None)
        return {
            "status": "ok", "fetched": len(items), "accepted": accepted,
            "duplicates": duplicates, "rejected": len(rejected),
            "flagged": flagged, "quality": quality, "sensor_active": sensor_active,
            "sensor_present": (
                bool(sensor_state.present) if sensor_state.known else None
            ),
            "reached_provider": True,
        }

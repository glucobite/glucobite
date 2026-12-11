"""
Dexcom Share integrace — druhý CGM zdroj vedle Libre (2026-07).

CO TO DĚLÁ
----------
Čte hodnoty z **Dexcom Share cloudu** (NE ze senzoru přímo!) přes neoficiální
follower API (knihovna ``pydexcom``) a ukládá je do ``glucose_readings`` se
``source='dexcom_share'`` — paralelně k Libre, NEdeduplikuje napříč zdroji.

Datový tok::

    G7 senzor -> oficiální Dexcom apka v telefonu -> Dexcom Share cloud
              -> (Share API) -> TATO služba (server, 24/7 ZÁLOHA) -> glucose_readings

Telefon má vlastní real-time cestu (Dart, mirror LLU) pro alarmy; server je
**redundantní 24/7 záloha** (dorovná díry, když byla apka vypnutá). Obě používají
stejný ``idempotency_key = dexcom_{epoch}`` → server duplicity zahodí, žádné
zdvojení dat.

BEZPEČNOST
----------
- Přihlašovací údaje posílá MOBIL (POST /dexcom/connect) přes HTTPS; ukládáme je
  **Fernet-šifrované** (``DEXCOM_ENCRYPTION_KEY``). Heslo se NIKDY neloguje
  (chyby jen typem výjimky). Dexcom Share re-autentizuje každým voláním, proto
  musíme držet i (šifrované) heslo, ne jen token.

GUARD KVALITY (2026-08)
-----------------------
Libre má od 7/2026 SENSOR-ACTIVE GUARD; Dexcom ho mít **nemohl ve stejné podobě**,
protože Share API o stavu senzoru NEŘÍKÁ NIC. Endpoint
``ReadPublisherLatestGlucoseValues`` vrací na hodnotu jen ``Value`` (mg/dL),
razítka ``WT``/``ST``/``DT`` a ``Trend`` — žádnou session, žádný warm-up, žádnou
expiraci, žádné „senzor je na těle". pydexcom z toho vystaví ``value / mg_dl /
mmol_l / datetime / trend / trend_direction / trend_description / trend_arrow``.

Náhrada je proto heuristická a žije ve sdílené vrstvě
:mod:`services.cgm_ingest_guard` (společné s Libre, registr zdrojů):
  * ``Trend = NotComputable / RateOutOfRange`` → senzor si sám není jistý,
  * dlouhá řada naprosto identických hodnot → „zamrzlá" hodnota / senzor mimo tělo.

Podezřelá hodnota se **uloží a označí** (``glucose_readings.quality_flag``),
NIKDY nezahodí. Hypo hodnoty se neoznačují vůbec — alarmy mají přednost.

POZOR (ověřit při prvním reálném senzoru)
-----------------------------------------
pydexcom vrací naive ``datetime``. Bereme ji jako UTC (viz ``_to_utc``). Kdyby
šlo o lokální čas, uprav ``_to_utc`` — jinak se Dexcom vs Libre rozjedou o hodiny.
Idempotency na tom nezávisí (klíč je deterministický z timestampu).
"""
import asyncio
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.dexcom_connection import DexcomConnection
from schemas.glucose import GlucoseReadingItem
from services import cgm_ingest_guard as cgm_guard
from services.glucose_service import GlucoseService
from services.glucose_stats import MGDL_PER_MMOL
from utils.logging import get_logger

logger = get_logger(__name__)

# Account ID z uam2.dexcom.com (Evropa) / uam1.dexcom.com (USA). Uživatel ho
# zadává MÍSTO uživatelského jména — viz `_build_client`.
_ACCOUNT_ID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


#: Kolik smí být razítko Dexcomu napřed proti serveru, než ho zahodíme.
#:
#: ⚠️ MUSÍ BÝT PŘÍSNĚJŠÍ (nebo rovné) než ``schemas.glucose.
#: MAX_FUTURE_GLUCOSE_SKEW`` (15 min). Od 2026-08-28 má ``GlucoseReadingItem``
#: schémový validátor „razítko nesmí být víc než 15 min v budoucnu"; ten při
#: porušení vyhodí ``ValidationError``. Bez tohoto předfiltru by taková hodnota
#: shodila celé ``_readings_to_items`` a s ním CELÝ POLLER TICK — tedy i všechna
#: OSTATNÍ (validní) čtení daného uživatele. U Dexcom-only uživatele je serverový
#: poller JEDINÝ zdroj dat pro noční alarmy na pozadí (mobil bez LLU creds jen
#: stahuje ze serveru, viz `background_cgm_service._bgSyncCGM`), takže tichý pád
#: tiku = tichá ztráta nočních alarmů. Libre poller má tuhle pojistku od začátku
#: (``libre_link_up_poller._FUTURE_SKEW``), Dexcom ji neměl.
_FUTURE_SKEW = timedelta(minutes=5)


#: HTTP stavy, po kterých má smysl JEN počkat na další tik (5 min).
#: 429 = Dexcom nás brzdí, 500/502/503/504 = výpadek/přetížení na JEJICH
#: straně. ⛔ 401/403 tu NEJSOU — to je věc přihlášení, ne počasí.
_TRANSIENT_HTTP_STATUSES = frozenset({429, 500, 502, 503, 504})

#: Tělo odpovědi, když místo Share API odpoví brána/CDN: doslova
#: ``error code: 504`` (z produkčního logu 13. 9. 2026, ⛔ žádný JSON).
_RE_GATEWAY_ERROR_CODE = re.compile(r"error code:\s*(\d{3})")

#: Kam nejdál se v řetězu ``__cause__``/``__context__`` hrabeme. pydexcom
#: balí chybu jednou (``ServerError from HTTPError|JSONDecodeError``); víc
#: vrstev je jen ochrana proti cyklu.
_CAUSE_CHAIN_MAX = 5


def _upstream_http_status(e: BaseException) -> Optional[int]:
    """HTTP stav Dexcomu vytažený z řetězu příčin výjimky, nebo ``None``.

    🪤 PAST: pydexcom (>= 0.5) ⛔ nikdy nepustí ven ``requests.HTTPError``.
    V ``Dexcom._post`` dělá ``response.json()`` DŘÍV než ``raise_for_status()``
    a obojí přebalí do vlastního ``ServerError`` — takže stav není na výjimce,
    kterou chytíme, ale o patro níž:

    * JSON s chybou (např. 500 → ``{'status': 500, …}``): ``__cause__`` je
      ``requests.HTTPError`` a ten má ``.response.status_code``.
    * ⛔ NE-JSON tělo (brána/CDN, náš případ 504): ``__cause__`` je
      ``requests.JSONDecodeError`` — ⛔ BEZ ``.response`` (requests ho při
      přebalení zahodí), zato ``.doc`` je celé tělo: ``"error code: 504"``.
    """
    cur: Optional[BaseException] = e
    for _ in range(_CAUSE_CHAIN_MAX):
        if cur is None:
            break
        status = getattr(getattr(cur, "response", None), "status_code", None)
        if isinstance(status, int):
            return status
        doc = getattr(cur, "doc", None)
        if isinstance(doc, str):
            m = _RE_GATEWAY_ERROR_CODE.search(doc)
            if m:
                return int(m.group(1))
        cur = cur.__cause__ or cur.__context__
    return None


def _is_transient_fetch_error(e: BaseException) -> bool:
    """Je selhání fetche PŘECHODNÉ (další tik to dožene) — tj. warning, ne ERROR?

    ⭐ Kritérium: *dá se s tím na naší straně něco dělat?* Síť, timeout,
    brána, 5xx, 429 → ⛔ ne, jen čekat. Špatné heslo, neznámý kód od
    Dexcomu → ano, a proto to MUSÍ zůstat ERROR (viz ``sync_from_db``).

    Tři vrstvy, od nejlevnější:

    1. Typ/jméno výjimky — síťová vrstva (``requests``/``socket``), stejný
       seznam jako u Libre.
    2. ``ServerError(INVALID_JSON)`` z pydexcomu — tělo odpovědi ⛔ není JSON,
       tedy Share API vůbec ⛔ neodpovědělo (odpověděla brána/CDN/údržbová
       stránka). Bereme jako přechodné i bez rozpoznaného stavu: aplikace,
       která by nám chtěla říct něco trvalého, mluví JSONem.
       (Kontrola přes ``.enum.name``, ⛔ ne přes ``isinstance`` — pydexcom se
       importuje líně až v ``_build_client`` a tenhle klasifikátor nesmí
       stáhnout knihovnu jen kvůli triedění chyb.)
    3. pydexcom chybě ROZUMÍ (``AccountError``, ``ArgumentError``,
       ``ServerError(UNKNOWN_CODE)`` = Dexcom poslal ``Code``+``Message``)
       → trvalé, ⛔ bez ohledu na HTTP stav.
       🪤 PAST: Share API vrací **HTTP 500 i na špatné heslo**
       (``{"Code": "AccountPasswordInvalid"}``). Kdyby se stav zkoumal dřív
       než význam, ztišili bychom chybu přihlášení jako „výpadek" — a test
       ``test_c_spatne_heslo_zustava_trvale`` to při prvním běhu 19. 9. 2026
       opravdu chytil.
    4. Teprve u JSONu bez významu (``ServerError(UNEXPECTED)``, JSON bez
       ``Code``) rozhoduje HTTP stav z řetězu příčin
       ∈ :data:`_TRANSIENT_HTTP_STATUSES`. 500 → přechodné; 403 na loginu
       (produkce 11. 9. 2026) → trvalé: 403 je rozhodnutí, ⛔ ne počasí.
    """
    if isinstance(e, (ConnectionError, TimeoutError, OSError)):
        return True
    if type(e).__name__ in {
        "ConnectionError", "ReadTimeout", "ConnectTimeout",
        "ConnectionResetError", "RemoteDisconnected",
        "SessionError",  # pydexcom: síťová vrstva
    }:
        return True
    enum_name = getattr(getattr(e, "enum", None), "name", None)
    if enum_name == "INVALID_JSON":
        return True
    if enum_name is not None and enum_name != "UNEXPECTED":
        return False
    return _upstream_http_status(e) in _TRANSIENT_HTTP_STATUSES


def _reading_epoch_s(dt: datetime) -> int:
    """UTC epoch v sekundách z pydexcom timestampu.

    pydexcom vrací ``datetime`` z ``datetime.fromtimestamp(WT)`` → naive v
    LOKÁLNÍM čase procesu. ``.timestamp()`` ho převede zpět na správný UTC epoch
    NEZÁVISLE na tz serveru (round-trip). Aware vstup zvládne taky.

    ⚠️ TENTO EPOCH = kanonický základ pro ``idempotency_key = dexcom_{epoch}``.
    MOBIL MUSÍ použít TOTÉŽ (WT epoch v sekundách), jinak by se stejné čtení
    uložilo 2× (telefon + server). Ověřit na prvním reálném senzoru.
    """
    return int(dt.timestamp())


class DexcomShareService:
    """Server-side Dexcom Share: připojení (šifrované creds) + 24/7 poller."""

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
            logger.error("dexcom.creds.decrypt_failed")
            raise ValueError("Failed to decrypt Dexcom credentials") from e

    async def _get_connection(self, user_id: int) -> Optional[DexcomConnection]:
        result = await self.db.execute(
            select(DexcomConnection).where(DexcomConnection.user_id == user_id)
        )
        return result.scalar_one_or_none()

    # -- pydexcom klient (synchronní → běží v threadu) -----------------------

    @staticmethod
    def _build_client(username: str, password: str, region: str):
        """Vytvoří pydexcom klienta; ošetřuje různé verze API (region kwarg vs
        starší ``ous`` bool). Volat jen z threadu (pydexcom je synchronní).

        ``username`` může být i **Account ID** (UUID z ``uam2.dexcom.com``).
        Účty založené e-mailem nebo telefonem (běžné u G7) jinak přihlásit
        NELZE — jméno pro ně neexistuje. pydexcom >=0.4 na to má ``account_id``;
        posílat UUID jako ``username`` by skončilo na ``AuthenticatePublisher-
        Account`` (ten pracuje s názvem účtu), proto ho rozlišujeme tady.
        """
        from pydexcom import Dexcom

        user_kwarg = "account_id" if _ACCOUNT_ID_RE.match(username or "") else "username"
        try:
            return Dexcom(
                **{user_kwarg: username},
                password=password,
                region=region or "ous",
            )
        except TypeError:
            # pydexcom <0.5 nezná `region`; <0.4 navíc nezná `account_id`.
            try:
                return Dexcom(
                    **{user_kwarg: username},
                    password=password,
                    ous=((region or "ous") != "us"),
                )
            except TypeError:
                return Dexcom(username, password, ous=((region or "ous") != "us"))

    @classmethod
    def _fetch_readings(cls, username: str, password: str, region: str,
                        minutes: int, max_count: int):
        client = cls._build_client(username, password, region)
        return client.get_glucose_readings(minutes=minutes, max_count=max_count)

    @staticmethod
    def _readings_to_items(raw) -> tuple[list[GlucoseReadingItem], list[dict]]:
        """Vrací (položky, metadata pro guard) — obojí zarovnané index k indexu.

        Metadata dnes nesou jediné, co Share API o kvalitě říká: ``trend``.
        """
        items: list[GlucoseReadingItem] = []
        extras: list[dict] = []
        now = datetime.now(timezone.utc)
        for r in raw or []:
            ts = getattr(r, "datetime", None)
            mmol = getattr(r, "mmol_l", None)
            mgdl = getattr(r, "value", None)
            if mgdl is None:
                mgdl = getattr(r, "mg_dl", None)
            if ts is None or (mmol is None and mgdl is None):
                continue
            try:
                epoch_s = _reading_epoch_s(ts)
                ts_utc = datetime.fromtimestamp(epoch_s, tz=timezone.utc)
                # ⭐ Jedna konstanta převodu (majitel 27. 10. 2026, 18,0):
                # knihovna pydexcom dává `mmol_l` = round(mg/dL × 0.0555, 1)
                # (≈ ÷ 18,018 a zaokrouhleno na desetinu). Share posílá
                # celé mg/dL ⇒ počítáme z nich naším faktorem jako Libre
                # a Syai, BEZ zaokrouhlení (stejně jako mobil — parita
                # hodnot telefon × server); `mmol_l` jen když mg/dL chybí.
                if mgdl is not None:
                    value = float(mgdl) / MGDL_PER_MMOL
                else:
                    value = round(float(mmol), 2)
            except (TypeError, ValueError, OSError):
                continue
            if value < 0.5 or value > 40.0:  # validní rozsah schématu
                continue
            if ts_utc > now + _FUTURE_SKEW:
                # Razítko z budoucna (posunuté hodiny přijímače / jiný výklad
                # Share `DT`). Zahoď JEN tenhle bod — mirror Libre polleru.
                logger.warning("dexcom.reading.future_timestamp",
                               skew_s=int((ts_utc - now).total_seconds()))
                continue
            try:
                items.append(
                    GlucoseReadingItem(
                        value=value,
                        timestamp=ts_utc,
                        source="dexcom_share",
                        raw_value=int(mgdl) if mgdl is not None else None,
                        is_calibration=False,
                        idempotency_key=f"dexcom_{epoch_s}",
                    )
                )
            except Exception:
                # Validace schématu selhala → přeskoč bod, NIKDY neshoď tick.
                # (Jediné čtení jinak zabije celý tik a s ním i všechna ostatní
                # validní data uživatele — viz komentář u `_FUTURE_SKEW`.)
                logger.warning("dexcom.reading.schema_rejected")
                continue
            extras.append(cgm_guard.dexcom_reading_extras(r))
        return items, extras

    # -- připojení / odpojení / stav -----------------------------------------

    async def connect(self, user_id: int, username: str, password: str,
                      region: str = "ous") -> bool:
        """Ověří creds testovacím fetchem, pak je uloží šifrovaně (upsert).

        Vyvolá ValueError("BAD_CREDENTIALS") při špatných údajích,
        ValueError("DEXCOM_UNAVAILABLE") při jiné chybě sítě/API.
        """
        try:
            # Testovací login+fetch (1 hodnota) — ověří, že creds fungují.
            await asyncio.to_thread(self._fetch_readings, username, password,
                                    region, 60, 1)
        except Exception as e:
            name = type(e).__name__
            logger.warning("dexcom.connect.failed", user_id=user_id, error=name)
            # pydexcom hlásí AccountError/SessionError/ArgumentError pro špatné
            # creds; síťové chyby jinak. Bez jistoty verze mapujeme konzervativně.
            if any(k in name for k in ("Account", "Argument", "Credential", "Session")):
                raise ValueError("BAD_CREDENTIALS") from e
            raise ValueError("DEXCOM_UNAVAILABLE") from e

        enc_u = self._encrypt(username)
        enc_p = self._encrypt(password)
        existing = await self._get_connection(user_id)
        if existing:
            existing.enc_username = enc_u
            existing.enc_password = enc_p
            existing.region = region or "ous"
            existing.is_active = True
            existing.updated_at = datetime.now(timezone.utc)
        else:
            self.db.add(DexcomConnection(
                user_id=user_id, enc_username=enc_u, enc_password=enc_p,
                region=region or "ous", is_active=True,
            ))
        await self.db.commit()
        logger.info("dexcom.connected", user_id=user_id)  # NIKDY neloguj creds
        return True

    async def disconnect(self, user_id: int) -> bool:
        conn = await self._get_connection(user_id)
        if not conn:
            return False
        conn.is_active = False
        conn.enc_username = ""
        conn.enc_password = ""
        conn.updated_at = datetime.now(timezone.utc)
        await self.db.commit()
        logger.info("dexcom.disconnected", user_id=user_id)
        return True

    async def get_status(self, user_id: int) -> dict:
        conn = await self._get_connection(user_id)
        if not conn or not conn.is_active:
            return {"connected": False, "region": None, "last_sync": None}
        return {
            "connected": True,
            "region": conn.region,
            "last_sync": conn.last_sync_at.isoformat() if conn.last_sync_at else None,
        }

    # -- 24/7 poller (creds z DB) --------------------------------------------

    async def sync_from_db(self, user_id: int, minutes: int = 1440,
                           max_count: int = 288) -> dict:
        """Stáhne posledních ~24h z Dexcom Share (creds z DB) → glucose_readings.

        Dexcom Share drží max ~24h historie → delší backfill jen přes oficiální
        Dexcom API (Fáze 4). Dedup přes idempotency_key.
        """
        conn = await self._get_connection(user_id)
        if not conn or not conn.is_active or not conn.enc_username:
            return {"status": "disabled", "reason": "not_connected"}

        try:
            username = self._decrypt(conn.enc_username)
            password = self._decrypt(conn.enc_password)
        except ValueError:
            return {"status": "error", "reason": "decrypt_failed"}

        try:
            raw = await asyncio.to_thread(self._fetch_readings, username, password,
                                          conn.region, minutes, max_count)
        except Exception as e:
            # 2026-08-24: PŘECHODNÁ síťová chyba nebudí. Stejné pravidlo jako
            # u Libre (`services/libre_link_up_poller.py`) — jen tam se to
            # udělalo 16. 8. a na Dexcom se zapomnělo.
            #
            # Reálná data: 21. 8. 07:43–08:35 vypadla síť a přišlo 8× ERROR
            # `ConnectionError` + 16 mobilních `No route to host`. Nic z toho
            # nebyla chyba aplikace a poplach na telefon z toho dělá jen šum.
            #
            # ⚠️ NEZTIŠUJEME detekci — od toho je stavová kontrola stárnutí dat.
            # 🪤 2026-09-19: dřív tu stálo, že ji má `tasks/dexcom_sync.py`
            # jako obdobu `libre.ingest_stale`. ⛔ NEMÁ (nikdy neměl). Stárnutí
            # Dexcom dat hlídá platformní sonda dohledu
            # (`admin_dashboard_service.py`, klíč `dexcom`, práh 15/30 min z
            # `_REALTIME_THRESH`) a z ní poplach `alerting._apply_ingest_flow`
            # v admin-dashboardu. Tedy hlídá se STAV DAT, ⛔ ne absence hlášky.
            # ERROR zůstává pro chyby přihlášení a cokoli neočekávaného.
            #
            # 2026-09-19 (backlog #83): HTTP 504 od Dexcomu padal do ERROR.
            # pydexcom ho přebalí do `ServerError(INVALID_JSON)` (tělo je holé
            # „error code: 504", ⛔ ne JSON) a to jméno v seznamu výše nebylo.
            # Klasifikace je teď v `_is_transient_fetch_error` — i s 5xx/429
            # vytaženými z řetězu příčin, protože na samotné výjimce stav není.
            # 🪤 Klíč se jmenuje `http_status` ZÁMĚRNĚ: telemetrie ho čte rovnou
            # do sloupce `http_status` a je na `LOG_CONTEXT_ALLOWLIST`; jiný
            # název by se v ERROR větvi tiše zahodil jako `dropped_keys+1`.
            http_status = _upstream_http_status(e)
            if _is_transient_fetch_error(e):
                logger.warning(
                    "dexcom.fetch_failed", user_id=user_id,
                    error=type(e).__name__, transient=True, telemetry=False,
                    http_status=http_status,
                )
            else:
                logger.error(
                    "dexcom.fetch_failed", user_id=user_id,
                    error=type(e).__name__, transient=False,
                    http_status=http_status,
                )
            return {"status": "error", "reason": type(e).__name__}

        items, extras = self._readings_to_items(raw)
        if not items:
            return {"status": "ok", "fetched": 0, "accepted": 0, "duplicates": 0,
                    "flagged": 0}

        # GUARD KVALITY — jen OZNAČÍ podezřelé hodnoty, nikdy nic nezahodí.
        # Share API stav senzoru nedává → SensorState.unknown() + heuristiky
        # (trend / zamrzlá řada). Hypo hodnoty guard neoznačuje nikdy.
        guard = cgm_guard.get_guard_by_id("dexcom_share")
        flags: Optional[list[Optional[str]]] = None
        quality: dict = {}
        if guard is not None:
            try:
                verdict = cgm_guard.evaluate(
                    guard, items,
                    sensor_state=cgm_guard.SensorState.unknown(),
                    extras=extras,
                    now=datetime.now(timezone.utc),
                )
                flags, quality = verdict.flags, verdict.counts
            except Exception as e:  # guard NESMÍ zdržet ani shodit CGM cestu
                logger.warning("dexcom.guard.failed", user_id=user_id,
                               error=type(e).__name__)
                flags = None

        accepted, duplicates, rejected = await GlucoseService(self.db).create_batch(
            items, user_id, quality_flags=flags
        )
        conn.last_sync_at = datetime.now(timezone.utc)
        await self.db.commit()
        flagged = sum(1 for f in (flags or []) if f is not None)
        logger.info("dexcom.sync.done", user_id=user_id, fetched=len(items),
                    accepted=accepted, duplicates=duplicates, rejected=len(rejected),
                    flagged=flagged, quality=quality or None)
        return {
            "status": "ok", "fetched": len(items), "accepted": accepted,
            "duplicates": duplicates, "rejected": len(rejected),
            "flagged": flagged, "quality": quality,
        }

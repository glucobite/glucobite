"""
Garmin Connect integration service.

Handles login, token encryption/storage, daily data fetch.

SECURITY:
- Plain Garmin password is used ONLY during initial login to obtain OAuth tokens.
- Password is NEVER stored in DB — only the encrypted OAuth session token.
- Token encryption uses Fernet (AES-128-CBC) with key from GARMIN_ENCRYPTION_KEY env var.
- garmin_email and token values are NEVER logged.
"""
import asyncio
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken
from garminconnect import (
    Garmin,
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)
from garth.exc import GarthHTTPError
from sqlalchemy import func, or_, select, text as sa_text
from sqlalchemy.ext.asyncio import AsyncSession

from models.garmin_ciq_agg_state import GarminCiqAggState
from models.garmin_connection import GarminConnection
from models.garmin_daily_data import GarminDailyData
from utils.logging import get_logger
from utils.time_utils import resolve_user_timezone, today_prague

logger = get_logger(__name__)

# AUD8-029: strop NOVĚ stažených dní na JEDNO volání backfillu. Přeskočené
# (už uložené) dny se do stropu nepočítají, takže resumable běh normálně
# postupuje. 60 dní × ~6 HTTP volání × 1 s pauza ≈ pár minut — vejde se do
# rozumného HTTP timeoutu a nevyprovokuje Garmin 429 hned na první volání.
MAX_BACKFILL_FETCH_PER_CALL = 60

# AUD8-028: bezpečnostní zpětný posun watermarku. `created_at` se nastaví
# v okamžiku INSERTu, ale transakce může commitnout AŽ POTOM — bez rezervy by
# takový řádek propadl mezi dvěma běhy agregace.
AGG_WATERMARK_SAFETY_MINUTES = 10

#: 🗣️ ROZHODNUTÍ MAJITELE 22. 9. 2026: „zóna pacienta na VŠE". Od 23. 9. se
#: denní agregace Garminu (kroky, stres, body battery, …) láme podle
#: KALENDÁŘNÍHO DNE PACIENTA, ne natvrdo podle Prahy. ``:tz`` = IANA název
#: z ``services.patient_ops_service.resolve_patient_zones`` (⭐ TENTÝŽ
#: mechanismus jako noční okno dohledu a report — ⛔ žádný nový).
#: ⭐⭐ FAIL-SAFE: profil bez zóny / s nesmyslem ⇒ ``'Europe/Prague'`` ⇒
#: SQL je bit-identické s původním literálem ``timezone('Europe/Prague', …)``.
#: ⚠️ Sesterský cleanup (``cleanup_tasks.GARMIN_REALTIME_CLEANUP_SQL``) MUSÍ
#: používat tentýž výraz — maže syrová data jen tam, kde je rollup se STEJNÝM
#: klíčem dne. Test to hlídá.
AGG_LOCAL_DAY_SQL = "(timezone(CAST(:tz AS text), timestamp))::date"


#: INT09: kolik volání Garmin API dělá `_fetch_summary` na jeden den. Když
#: selžou VŠECHNA, den se v backfillu ⛔ neuloží (jinak by prázdný řádek den
#: navždy „odškrtl" jako stažený).
FETCH_SUMMARY_CALLS = 7

#: INT09: sloupce `garmin_daily_data`, podle kterých backfill pozná, že den
#: UŽ MÁ data (i z CIQ agregace) a ⛔ nemá se znovu stahovat/přepisovat.
_BACKFILL_METRIC_COLUMNS = (
    "steps", "body_battery_high", "body_battery_low", "avg_stress",
    "max_stress", "sleep_duration_seconds", "sleep_score",
    "deep_sleep_seconds", "light_sleep_seconds", "rem_sleep_seconds",
    "resting_heart_rate", "avg_spo2", "calories", "avg_respiration_rate",
    "min_respiration_rate", "min_spo2", "floors_climbed", "active_minutes",
    "distance_meters",
)


def _is_rate_limit_or_auth(exc: Exception) -> bool:
    """INT09: chyby, které se v `_fetch_summary` ⛔ nesmí spolknout per metrika.

    429 (limit dotazů) a auth (401/403, neplatná session) nejsou „chybějící
    metrika" — týkají se celého účtu a volající na ně musí reagovat.
    """
    if isinstance(exc, (GarminConnectTooManyRequestsError, GarminConnectAuthenticationError)):
        return True
    if isinstance(exc, GarthHTTPError):
        msg = str(exc)
        return "429" in msg or "401" in msg or "403" in msg
    return False


@dataclass
class GarminDailySummary:
    """Structured daily summary from Garmin Connect."""
    date: str
    steps: Optional[int] = None
    step_goal: Optional[int] = None
    body_battery_charged: Optional[int] = None
    body_battery_drained: Optional[int] = None
    body_battery_highest: Optional[int] = None
    body_battery_lowest: Optional[int] = None
    avg_stress: Optional[int] = None
    max_stress: Optional[int] = None
    sleep_duration_seconds: Optional[int] = None
    sleep_score: Optional[int] = None
    sleep_deep_seconds: Optional[int] = None
    sleep_light_seconds: Optional[int] = None
    sleep_rem_seconds: Optional[int] = None
    sleep_awake_seconds: Optional[int] = None
    avg_spo2: Optional[float] = None
    avg_heart_rate: Optional[int] = None
    resting_heart_rate: Optional[int] = None
    last_sync: Optional[str] = None


class GarminService:
    """Service for Garmin Connect API interactions and data storage."""

    def __init__(self, db: AsyncSession, encryption_key: str):
        self.db = db
        self._fernet = Fernet(encryption_key.encode() if isinstance(encryption_key, str) else encryption_key)

    def _encrypt_token(self, token_data: dict) -> str:
        """Encrypt OAuth token JSON with Fernet."""
        return self._fernet.encrypt(json.dumps(token_data).encode()).decode()

    def _decrypt_token(self, encrypted: str) -> dict:
        """Decrypt OAuth token JSON from Fernet."""
        try:
            return json.loads(self._fernet.decrypt(encrypted.encode()).decode())
        except (InvalidToken, json.JSONDecodeError) as e:
            logger.error("garmin.token.decrypt_failed")
            raise ValueError("Failed to decrypt Garmin token") from e

    async def _get_connection(self, user_id: int) -> Optional[GarminConnection]:
        """Get active Garmin connection for user."""
        result = await self.db.execute(
            select(GarminConnection).where(
                GarminConnection.user_id == user_id,
            )
        )
        return result.scalar_one_or_none()

    def _create_api_client(self, email: str = "", password: str = ""):
        """Create a new Garmin Connect API client.

        garminconnect >=0.2.40: credentials go into Garmin() constructor,
        then login() is called with no arguments.
        """
        return Garmin(email=email, password=password)

    def _restore_session(self, api, token_data: dict):
        """Restore a Garmin API session from saved token data."""
        # garminconnect uses garth internally; restore session via garth
        api.garth.loads(token_data.get("garth_session", ""))

    async def _check_rate_limit(self, conn: Optional[GarminConnection]) -> None:
        """Check if Garmin API is rate-limited. Raises ValueError if so."""
        if conn and conn.rate_limited_until:
            now = datetime.now(timezone.utc)
            if now < conn.rate_limited_until:
                remaining = int((conn.rate_limited_until - now).total_seconds())
                raise ValueError(f"RATE_LIMITED:{remaining}")

    async def _set_rate_limit(self, user_id: int, hours: int = 24) -> None:
        """Set rate limit cooldown on the garmin_connections row."""
        conn = await self._get_connection(user_id)
        if conn:
            conn.rate_limited_until = datetime.now(timezone.utc) + timedelta(hours=hours)
            conn.updated_at = datetime.now(timezone.utc)
            await self.db.commit()
            logger.warning("garmin.rate_limit_set", user_id=user_id, hours=hours)

    async def _clear_rate_limit(self, conn: GarminConnection) -> None:
        """Clear rate limit cooldown after successful login."""
        if conn.rate_limited_until:
            conn.rate_limited_until = None
            conn.updated_at = datetime.now(timezone.utc)

    async def get_rate_limit_until(self, user_id: int) -> Optional[str]:
        """Get rate_limited_until ISO string for status endpoint."""
        conn = await self._get_connection(user_id)
        if conn and conn.rate_limited_until:
            now = datetime.now(timezone.utc)
            if now < conn.rate_limited_until:
                return conn.rate_limited_until.isoformat()
        return None

    async def connect(self, user_id: int, email: str, password: str) -> bool:
        """
        Login to Garmin Connect and store encrypted OAuth token.

        The plain password is used ONLY for this initial login call.
        After login, only the OAuth session token is kept (encrypted).

        Returns True on success, raises on failure.
        """
        # Check if already connected
        existing = await self._get_connection(user_id)
        if existing and existing.is_active:
            raise ValueError("ALREADY_CONNECTED")

        # M113: Check rate limit before calling Garmin API
        await self._check_rate_limit(existing)

        # Login to Garmin Connect
        # garminconnect >=0.2.40: credentials in constructor, login() no args.
        api = self._create_api_client(email=email, password=password)
        try:
            # AUD8-029 (2026-08): garminconnect je SYNCHRONNÍ HTTP klient.
            # Volání přímo z async metody blokovalo celý event loop (login umí
            # trvat i desítky sekund) → celý backend stál, včetně CGM alarmů.
            # to_thread ho odsune do workeru.
            await asyncio.to_thread(api.login)
        except GarminConnectAuthenticationError as e:
            logger.warning("garmin.connect.bad_credentials", user_id=user_id)
            raise ValueError("BAD_CREDENTIALS") from e
        except GarminConnectTooManyRequestsError as e:
            logger.warning("garmin.connect.rate_limited", user_id=user_id)
            await self._set_rate_limit(user_id, hours=24)
            raise ValueError("RATE_LIMITED:86400") from e
        except GarminConnectConnectionError as e:
            logger.warning("garmin.connect.connection_error", user_id=user_id)
            raise ValueError("GARMIN_UNAVAILABLE") from e
        except GarthHTTPError as e:
            err_str = str(e)
            logger.warning(
                "garmin.connect.garth_error",
                user_id=user_id,
                error_msg=err_str[:100],
            )
            if "429" in err_str:
                await self._set_rate_limit(user_id, hours=24)
                raise ValueError("RATE_LIMITED:86400") from e
            elif "401" in err_str or "403" in err_str:
                raise ValueError("BAD_CREDENTIALS") from e
            else:
                raise ValueError("GARMIN_UNAVAILABLE") from e
        except Exception as e:
            logger.warning(
                "garmin.connect.unexpected_error",
                user_id=user_id,
                error_type=type(e).__name__,
                error_msg=str(e)[:100],
            )
            raise ValueError("GARMIN_UNAVAILABLE") from e

        # Extract session token (garth session data)
        token_data = {
            "garth_session": api.garth.dumps(),
        }
        encrypted_token = self._encrypt_token(token_data)

        if existing:
            # Reactivate existing connection
            existing.garmin_email = email
            existing.garmin_token_json = encrypted_token
            existing.is_active = True
            existing.updated_at = datetime.now(timezone.utc)
            await self._clear_rate_limit(existing)
        else:
            # Create new connection
            conn = GarminConnection(
                user_id=user_id,
                garmin_email=email,
                garmin_token_json=encrypted_token,
                is_active=True,
            )
            self.db.add(conn)

        await self.db.commit()
        logger.info("garmin.connected", user_id=user_id)
        return True

    async def disconnect(self, user_id: int) -> bool:
        """Deactivate Garmin connection for user."""
        conn = await self._get_connection(user_id)
        if not conn:
            return False

        conn.is_active = False
        conn.garmin_token_json = ""  # Clear encrypted token
        conn.updated_at = datetime.now(timezone.utc)
        await self.db.commit()
        logger.info("garmin.disconnected", user_id=user_id)
        return True

    def _fetch_summary(
        self, api, metrics_date_str: str, sleep_date_str: str
    ) -> GarminDailySummary:
        """Fetch all Garmin metrics for a given date from an authenticated client.

        ``metrics_date_str`` = date for steps/body-battery/stress/SpO2/RHR/HR.
        ``sleep_date_str``   = date for sleep (fetch_today passes the previous
        night; historical backfill passes the same day). Per-metric failures are
        tolerated — a missing metric is logged and left as None. Shared by
        fetch_today (single source of Garmin API parsing) and backfill.

        INT09 (V4-H 2026-09-26): rate-limit (429) a auth chyby se ⛔ NEPOLYKAJÍ —
        propadnou volajícímu (backfill nastaví rate-limit a skončí, fetch_today
        nepřepíše snapshot prázdnem). Ostatní per-metrické chyby se počítají
        do ``_failed_metrics`` (když selžou VŠECHNY, backfill den neuloží).
        """
        summary = GarminDailySummary(date=metrics_date_str)
        # INT09: počet metrik, jejichž volání selhalo (⛔ ne „vrátilo nic").
        # Ne dataclass pole — tvar summary (API odpověď) zůstává beze změny.
        summary._failed_metrics = 0  # type: ignore[attr-defined]

        def _fail(event: str, date_str: str, exc: Exception) -> None:
            if _is_rate_limit_or_auth(exc):
                raise exc
            summary._failed_metrics += 1  # type: ignore[attr-defined]
            logger.warning(event, date=date_str)

        try:
            steps_data = api.get_steps_data(metrics_date_str)
            if steps_data and isinstance(steps_data, list) and len(steps_data) > 0:
                last_entry = steps_data[-1]
                summary.steps = last_entry.get("steps")
                summary.step_goal = last_entry.get("primaryActivityLevel") or last_entry.get("stepGoal")
            elif isinstance(steps_data, dict):
                summary.steps = steps_data.get("totalSteps")
                summary.step_goal = steps_data.get("dailyStepGoal")
        except Exception as exc:
            _fail("garmin.fetch.steps_failed", metrics_date_str, exc)

        try:
            bb_data = api.get_body_battery(metrics_date_str)
            if bb_data and isinstance(bb_data, list):
                charged_vals = [e.get("charged", 0) for e in bb_data if e.get("charged")]
                drained_vals = [e.get("drained", 0) for e in bb_data if e.get("drained")]
                level_vals = [e.get("bodyBatteryLevel", 0) for e in bb_data if e.get("bodyBatteryLevel")]
                summary.body_battery_charged = sum(charged_vals) if charged_vals else None
                summary.body_battery_drained = sum(drained_vals) if drained_vals else None
                summary.body_battery_highest = max(level_vals) if level_vals else None
                summary.body_battery_lowest = min(level_vals) if level_vals else None
            elif isinstance(bb_data, dict):
                summary.body_battery_charged = bb_data.get("charged")
                summary.body_battery_drained = bb_data.get("drained")
                summary.body_battery_highest = bb_data.get("bodyBatteryHighestValue")
                summary.body_battery_lowest = bb_data.get("bodyBatteryLowestValue")
        except Exception as exc:
            _fail("garmin.fetch.body_battery_failed", metrics_date_str, exc)

        try:
            stress_data = api.get_stress_data(metrics_date_str)
            if stress_data and isinstance(stress_data, dict):
                summary.avg_stress = stress_data.get("overallStressLevel") or stress_data.get("avgStressLevel")
                summary.max_stress = stress_data.get("maxStressLevel")
            elif isinstance(stress_data, list) and len(stress_data) > 0:
                stress_vals = [e.get("stressLevel", 0) for e in stress_data if e.get("stressLevel") and e.get("stressLevel") > 0]
                if stress_vals:
                    summary.avg_stress = int(sum(stress_vals) / len(stress_vals))
                    summary.max_stress = max(stress_vals)
        except Exception as exc:
            _fail("garmin.fetch.stress_failed", metrics_date_str, exc)

        try:
            # Sleep data is for the night associated with sleep_date_str
            sleep_data = api.get_sleep_data(sleep_date_str)
            if sleep_data and isinstance(sleep_data, dict):
                daily_sleep = sleep_data.get("dailySleepDTO", sleep_data)
                summary.sleep_duration_seconds = daily_sleep.get("sleepTimeSeconds")
                summary.sleep_score = (
                    sleep_data.get("sleepScores", {}).get("overall", {}).get("value")
                    or daily_sleep.get("sleepScores", {}).get("overall", {}).get("value")
                )
                summary.sleep_deep_seconds = daily_sleep.get("deepSleepSeconds")
                summary.sleep_light_seconds = daily_sleep.get("lightSleepSeconds")
                summary.sleep_rem_seconds = daily_sleep.get("remSleepSeconds")
                summary.sleep_awake_seconds = daily_sleep.get("awakeSleepSeconds")
        except Exception as exc:
            _fail("garmin.fetch.sleep_failed", sleep_date_str, exc)

        try:
            spo2_data = api.get_spo2_data(metrics_date_str)
            if spo2_data and isinstance(spo2_data, dict):
                summary.avg_spo2 = spo2_data.get("averageSPO2")
            elif isinstance(spo2_data, list) and len(spo2_data) > 0:
                spo2_vals = [e.get("spo2") for e in spo2_data if e.get("spo2")]
                if spo2_vals:
                    summary.avg_spo2 = round(sum(spo2_vals) / len(spo2_vals), 1)
        except Exception as exc:
            _fail("garmin.fetch.spo2_failed", metrics_date_str, exc)

        try:
            hr_data = api.get_rhr_day(metrics_date_str)
            if hr_data and isinstance(hr_data, dict):
                summary.resting_heart_rate = (
                    hr_data.get("restingHeartRate")
                    or hr_data.get("value")
                )
            elif isinstance(hr_data, list) and len(hr_data) > 0:
                summary.resting_heart_rate = hr_data[0].get("restingHeartRate")
        except Exception as exc:
            _fail("garmin.fetch.rhr_failed", metrics_date_str, exc)

        try:
            hr_all = api.get_heart_rates(metrics_date_str)
            if hr_all and isinstance(hr_all, dict):
                summary.avg_heart_rate = hr_all.get("restingHeartRate")
                if not summary.resting_heart_rate:
                    summary.resting_heart_rate = hr_all.get("restingHeartRate")
        except Exception as exc:
            _fail("garmin.fetch.hr_all_failed", metrics_date_str, exc)

        return summary

    async def fetch_today(self, user_id: int) -> GarminDailySummary:
        """
        Fetch today's data from Garmin Connect API and save to DB.

        Returns GarminDailySummary with all available data.
        """
        conn = await self._get_connection(user_id)
        if not conn or not conn.is_active:
            raise ValueError("NOT_CONNECTED")

        # M113: Check rate limit before calling Garmin API
        await self._check_rate_limit(conn)

        # Restore API session from encrypted token
        token_data = self._decrypt_token(conn.garmin_token_json)
        api = self._create_api_client()
        self._restore_session(api, token_data)

        # TIMEZONE-FIX D5 2026-07: lokální dnešek, ne serverový (UTC) den — jinak
        # /sync krátce po půlnoci fetchne včerejší summary/sleep místo dnešního.
        # TZ-PACIENT (2026-09-22): lokální = zóna PACIENTA z profilu. Garmin
        # vrací denní summary podle dne, který mu pošleme — musí to být den
        # pacienta. ⛔ Jediný zdroj zóny = `resolve_user_timezone`.
        # Fail-safe: profil bez zóny → Europe/Prague → chování BEZE ZMĚNY.
        today = today_prague(await resolve_user_timezone(self.db, user_id))
        today_str = today.isoformat()
        yesterday = today - timedelta(days=1)

        # 2026-07: single source of Garmin API parsing (shared with backfill()).
        # Today's metrics; sleep is the previous night (Garmin convention).
        # AUD8-029: _fetch_summary dělá ~6 synchronních HTTP volání → to_thread.
        # INT09: 429 / auth z `_fetch_summary` propadne sem ⇒ ⛔ snapshot se
        # nepřepíše prázdnem; 429 nastaví cooldown jako při loginu.
        try:
            summary = await asyncio.to_thread(
                self._fetch_summary, api, today_str, yesterday.isoformat()
            )
        except GarminConnectTooManyRequestsError as e:
            await self._set_rate_limit(user_id, hours=24)
            raise ValueError("RATE_LIMITED:86400") from e
        except GarthHTTPError as e:
            if "429" in str(e):
                await self._set_rate_limit(user_id, hours=24)
                raise ValueError("RATE_LIMITED:86400") from e
            raise ValueError("GARMIN_AUTH_FAILED") from e
        except GarminConnectAuthenticationError as e:
            raise ValueError("GARMIN_AUTH_FAILED") from e
        if getattr(summary, "_failed_metrics", 0) >= FETCH_SUMMARY_CALLS:
            # INT09: selhalo úplně všechno ⇒ ⛔ nepřepisovat poslední známý
            # snapshot prázdnem (router → 502, data zůstanou).
            logger.warning("garmin.fetch_today.all_metrics_failed", user_id=user_id)
            raise ValueError("GARMIN_UNAVAILABLE")

        # Save summary to DB
        now = datetime.now(timezone.utc)
        conn.steps = summary.steps
        conn.step_goal = summary.step_goal
        conn.body_battery_charged = summary.body_battery_charged
        conn.body_battery_drained = summary.body_battery_drained
        conn.body_battery_highest = summary.body_battery_highest
        conn.body_battery_lowest = summary.body_battery_lowest
        conn.avg_stress = summary.avg_stress
        conn.max_stress = summary.max_stress
        conn.sleep_duration_seconds = summary.sleep_duration_seconds
        conn.sleep_score = summary.sleep_score
        conn.sleep_deep_seconds = summary.sleep_deep_seconds
        conn.sleep_light_seconds = summary.sleep_light_seconds
        conn.sleep_rem_seconds = summary.sleep_rem_seconds
        conn.sleep_awake_seconds = summary.sleep_awake_seconds
        conn.avg_spo2 = summary.avg_spo2
        conn.avg_heart_rate = summary.avg_heart_rate
        conn.resting_heart_rate = summary.resting_heart_rate
        conn.last_sync_at = now
        conn.updated_at = now

        # Update token (session may have been refreshed)
        try:
            refreshed_token = {
                "garth_session": api.garth.dumps(),
            }
            conn.garmin_token_json = self._encrypt_token(refreshed_token)
        except Exception:
            pass  # Keep existing token if refresh fails

        await self.db.commit()

        summary.last_sync = now.isoformat()
        logger.info("garmin.fetch_today.success", user_id=user_id)
        return summary

    async def backfill(self, user_id: int, days: int = 90) -> dict:
        """M-wear 2026-07: Historical backfill of daily Garmin data into
        ``garmin_daily_data`` (the historical table; fetch_today only keeps a
        single-row snapshot). Loops back ``days`` days, fetching each date's
        metrics + that night's sleep, upserting per (user, date).

        Resumable: dates already present in garmin_daily_data are skipped, so a
        run cut short by a Garmin rate-limit (429) can just be re-run later to
        continue. Paced (~1 date/sec) + stops gracefully on 429.

        AUD8-029 (2026-08) — BOUNDED: v jednom volání se stáhne nejvýš
        ``MAX_BACKFILL_FETCH_PER_CALL`` NOVÝCH dní (staré dny se přeskakují
        zdarma, ty se do stropu nepočítají). 365 dní × (6 HTTP volání + 1 s
        pauza) je řádově hodina — HTTP request by dávno vypršel a Garmin by
        stejně vrátil 429. Backfill je resumable, takže „doják" se dělá
        opakovaným voláním; stav ukáže ``backfill_status``.

        Returns {fetched, skipped, rate_limited, days_requested, truncated}.
        """
        conn = await self._get_connection(user_id)
        if not conn or not conn.is_active:
            raise ValueError("NOT_CONNECTED")
        await self._check_rate_limit(conn)

        token_data = self._decrypt_token(conn.garmin_token_json)
        api = self._create_api_client()
        self._restore_session(api, token_data)

        # TIMEZONE-FIX D5 2026-07: lokální dnešek (backfill rozsah date >= start,
        # date < today musí končit na lokálním, ne UTC dni).
        # TZ-PACIENT (2026-09-22): lokální = zóna PACIENTA (fail-safe Praha).
        today = today_prague(await resolve_user_timezone(self.db, user_id))
        start = today - timedelta(days=days)
        # INT09 (V4-H 2026-09-26): přeskočit jen dny, které mají aspoň JEDNU
        # vyplněnou metriku. Prázdný řádek (zapsaný dřív, když Garmin vracel
        # 429 a `_fetch_summary` to spolkl) se zkusí znovu — jinak by den
        # zůstal prázdný navždy. ⚖️ Řádky s daty (i CIQ agregace) se dál
        # přeskakují ⇒ backfill ⛔ nepřepíše data z hodinek cloudem.
        _metric_cols = [getattr(GarminDailyData, c) for c in _BACKFILL_METRIC_COLUMNS]
        existing_r = await self.db.execute(
            select(GarminDailyData.date, *_metric_cols).where(
                GarminDailyData.user_id == user_id,
                GarminDailyData.date >= start,
                GarminDailyData.date < today,
            )
        )
        existing = {
            r[0] for r in existing_r.all()
            if any(v is not None for v in tuple(r)[1:])
        }

        fetched = 0
        # VINT-03 (N2 2026-09-28, 🗣️ majitel: „počítat pokusy, ne úspěchy"):
        # strop MAX_BACKFILL_FETCH_PER_CALL se počítá z POKUSŮ — každý den, na
        # který se sahá do Garminu (úspěch, selhání i výjimka). Dřív rostl jen
        # `fetched` ⇒ při výpadku Garminu (5xx) se zkoušelo všech 90 dní
        # (~630 volání) místo slíbených 60. Úspěšná cesta beze změny.
        attempts = 0
        skipped = 0
        failed_days = 0
        auth_failed = False
        rate_limited = False
        truncated = False
        for i in range(1, days + 1):
            day = today - timedelta(days=i)
            if day in existing:
                skipped += 1
                continue
            if attempts >= MAX_BACKFILL_FETCH_PER_CALL:
                # AUD8-029: bounded — zbytek dožene další volání (resumable).
                # VINT-03: strop podle pokusů (viz `attempts`).
                truncated = True
                break
            attempts += 1
            day_str = day.isoformat()
            try:
                # Historical: metrics AND sleep for the same calendar day.
                # AUD8-029: synchronní HTTP → to_thread (jinak by backfill
                # blokoval event loop na minuty až hodiny).
                summary = await asyncio.to_thread(
                    self._fetch_summary, api, day_str, day_str
                )
            except GarminConnectTooManyRequestsError:
                await self._set_rate_limit(user_id, hours=24)
                rate_limited = True
                break
            except GarthHTTPError as e:
                if "429" in str(e):
                    await self._set_rate_limit(user_id, hours=24)
                    rate_limited = True
                    break
                if "401" in str(e) or "403" in str(e):
                    # INT09: neplatná session ⇒ další dny by selhaly taky.
                    logger.warning("garmin.backfill.auth_failed", user_id=user_id)
                    auth_failed = True
                    break
                logger.warning("garmin.backfill.day_failed", user_id=user_id, date=day_str)
                continue
            except GarminConnectAuthenticationError:
                logger.warning("garmin.backfill.auth_failed", user_id=user_id)
                auth_failed = True
                break
            except Exception:
                logger.warning("garmin.backfill.day_failed", user_id=user_id, date=day_str)
                continue

            if getattr(summary, "_failed_metrics", 0) >= FETCH_SUMMARY_CALLS:
                # INT09: všechna volání selhala ⇒ ⛔ prázdný řádek neukládat
                # (den by se příště přeskočil jako „stažený"). Zkusí se znovu.
                failed_days += 1
                logger.warning("garmin.backfill.day_all_metrics_failed",
                               user_id=user_id, date=day_str)
                await asyncio.sleep(1.0)
                continue

            await self._upsert_daily(user_id, day, summary)
            fetched += 1
            await asyncio.sleep(1.0)  # pace to avoid Garmin rate limit

        await self.db.commit()
        logger.info("garmin.backfill.done", user_id=user_id,
                    fetched=fetched, skipped=skipped, rate_limited=rate_limited,
                    truncated=truncated, failed_days=failed_days,
                    auth_failed=auth_failed, attempts=attempts)
        # `failed_days` / `auth_failed` = aditivní klíče (INT09);
        # `attempts` = aditivní klíč (VINT-03).
        return {"fetched": fetched, "skipped": skipped,
                "rate_limited": rate_limited, "days_requested": days,
                "truncated": truncated,
                "failed_days": failed_days, "auth_failed": auth_failed,
                "attempts": attempts,
                "max_fetch_per_call": MAX_BACKFILL_FETCH_PER_CALL}

    async def backfill_status(self, user_id: int, days: int = 365) -> dict:
        """AUD8-029: stavový endpoint k backfillu — kolik dní z posledních
        ``days`` už je v ``garmin_daily_data`` a kolik zbývá. Čistě DB dotaz,
        žádné volání Garminu (funguje i během rate-limitu).

        TZ-PACIENT (2026-09-22): "dnešek" = den PACIENTA (fail-safe Praha) —
        ať stavový endpoint počítá dny na stejné hranici jako `backfill()`.
        """
        today = today_prague(await resolve_user_timezone(self.db, user_id))
        start = today - timedelta(days=days)
        # VINT-06 (N2 2026-09-28, 🗣️ majitel): den je „pokrytý" jen s aspoň
        # JEDNOU ne-null metrikou — tatáž definice jako přeskakování v
        # `backfill()` (_BACKFILL_METRIC_COLUMNS). Prázdný řádek (zapsaný dřív
        # během 429) se jako pokrytý ⛔ nepočítá (backfill ho znovu zkusí).
        # `oldest_day`/`newest_day` se tím počítají taky jen ze dní s daty.
        _has_metric = or_(*[
            getattr(GarminDailyData, c).isnot(None)
            for c in _BACKFILL_METRIC_COLUMNS
        ])
        res = await self.db.execute(
            select(
                func.count(GarminDailyData.date),
                func.min(GarminDailyData.date),
                func.max(GarminDailyData.date),
            ).where(
                GarminDailyData.user_id == user_id,
                GarminDailyData.date >= start,
                GarminDailyData.date < today,
                _has_metric,
            )
        )
        covered, oldest, newest = res.one()
        covered = int(covered or 0)
        conn = await self._get_connection(user_id)
        return {
            "connected": bool(conn and conn.is_active),
            "window_days": days,
            "days_covered": covered,
            "days_missing": max(days - covered, 0),
            "oldest_day": oldest.isoformat() if oldest else None,
            "newest_day": newest.isoformat() if newest else None,
            "rate_limited_until": await self.get_rate_limit_until(user_id),
            "max_fetch_per_call": MAX_BACKFILL_FETCH_PER_CALL,
        }

    async def _upsert_daily(
        self, user_id: int, day: date, summary: GarminDailySummary
    ) -> None:
        """Upsert one day's summary into garmin_daily_data. Only overwrites a
        field when the freshly-fetched value is not None, so a partial re-fetch
        never nulls out data already present."""
        existing_r = await self.db.execute(
            select(GarminDailyData).where(
                GarminDailyData.user_id == user_id,
                GarminDailyData.date == day,
            )
        )
        row = existing_r.scalar_one_or_none()
        vals = {
            "steps": summary.steps,
            "step_goal": summary.step_goal,
            "body_battery_high": summary.body_battery_highest,
            "body_battery_low": summary.body_battery_lowest,
            "avg_stress": summary.avg_stress,
            "max_stress": summary.max_stress,
            "sleep_duration_seconds": summary.sleep_duration_seconds,
            "sleep_score": summary.sleep_score,
            "deep_sleep_seconds": summary.sleep_deep_seconds,
            "light_sleep_seconds": summary.sleep_light_seconds,
            "rem_sleep_seconds": summary.sleep_rem_seconds,
            "resting_heart_rate": summary.resting_heart_rate,
            "avg_spo2": summary.avg_spo2,
        }
        if row is None:
            row = GarminDailyData(user_id=user_id, date=day, source="backend_backfill")
            self.db.add(row)
        for k, v in vals.items():
            if v is not None:
                setattr(row, k, v)

    async def _get_agg_watermark(self, user_id: int) -> Optional[datetime]:
        """AUD8-028: dokud kam už je CIQ agregace hotová (None = ještě nikdy)."""
        res = await self.db.execute(
            select(GarminCiqAggState.aggregated_through).where(
                GarminCiqAggState.user_id == user_id
            )
        )
        return res.scalar_one_or_none()

    async def _max_ingest_created_at(self, user_id: int) -> Optional[datetime]:
        """Nejnovější SERVEROVÝ čas zápisu napříč OBĚMA ingest tabulkami.

        ⭐ 2026-08-27: dřív se watermark počítal jen z
        ``garmin_realtime_readings``. Ta ale nese jen čtyři zrcadlené metriky;
        respirace, SpO₂, kalorie a patra existují POUZE v
        ``garmin_ciq_samples``. Kdyby se watermark opíral jen o jednu z nich,
        posunul by se i nad řádky té druhé, které ještě nikdo nezpracoval —
        a ty by propadly natrvalo (watermark se nikdy nevrací).
        """
        res = await self.db.execute(
            sa_text(
                "SELECT MAX(c) FROM ("
                "  SELECT MAX(created_at) AS c FROM garmin_realtime_readings "
                "  WHERE user_id = :uid "
                "  UNION ALL "
                "  SELECT MAX(created_at) AS c FROM garmin_ciq_samples "
                "  WHERE user_id = :uid"
                ") x"
            ),
            {"uid": user_id},
        )
        return res.scalar_one_or_none()

    async def _set_agg_watermark(
        self, user_id: int, value: Optional[datetime]
    ) -> None:
        """Upsert watermarku. `value=None` = reset (příští běh udělá plnou
        agregaci)."""
        await self.db.execute(
            sa_text(
                "INSERT INTO garmin_ciq_agg_state (user_id, aggregated_through, updated_at) "
                "VALUES (:uid, :wm, now()) "
                "ON CONFLICT (user_id) DO UPDATE SET "
                "  aggregated_through = EXCLUDED.aggregated_through, "
                "  updated_at = now()"
            ),
            {"uid": user_id, "wm": value},
        )

    async def aggregate_realtime_to_daily(
        self,
        user_id: int,
        days: Optional[int] = None,
        *,
        full: bool = False,
    ) -> dict:
        """M-wear 2026-07: Roll up per-minute ``garmin_realtime_readings`` (from
        the Connect IQ watch widget) into daily ``garmin_daily_data``. Pure SQL,
        **no Garmin login** (the server can't log in since Garmin's SSO change
        03/2026 — data comes from the watch widget → phone → server).

        Per Prague-local day: steps = MAX (cumulative counter), stress avg + max,
        body battery high/low. SLEEP is left untouched (CIQ can't read sleep →
        stays whatever Oura/HC gave). ON CONFLICT merges, so an existing row
        keeps its sleep and any column the aggregate doesn't supply.

        ⭐ Od 2026-08-27 (migrace 0078) sem jde i to, co widget v2 posílal do
        ``garmin_ciq_samples``, ale ``garmin_daily_data`` pro to neměla
        sloupec: **kalorie, patra, respirace a SpO₂** (+ připravené
        ``active_minutes``/``distance_meters``, které widget zatím neposílá).
        ⚠️ Každá metrika má VLASTNÍ agregaci a u každé je v SQL níž napsané
        PROČ — kumulativní čítač se agreguje maximem, intenzivní veličina
        průměrem, a u SpO₂ se ukládá i POČET MĚŘENÍ, protože průměr z pár
        vzorků je jinak zavádějící.

        ⭐ ``resting_heart_rate`` se od 2026-08-27 bere z ``garmin_ciq_samples``
        (metrika ``resting_heart_rate`` = Garminův sedmidenní průměr), NE jako
        ``MIN(heart_rate)`` — viz komentář u SQL níž (nález B2).

        Režimy (AUD8-028, 2026-08):
          * ``days=None, full=False`` (DEFAULT, tudy jde 6h scheduler) —
            **INKREMENTÁLNĚ přes watermark**: vezme jen řádky s
            ``created_at > aggregated_through``, zjistí, které pražské DNY se
            jimi změnily, a přepočítá jen ty dny (celé — MAX/AVG přes den
            potřebuje všechny jeho vzorky). Dřív se každých 6 h přepočítávala
            CELÁ historie (stovky tisíc řádků/uživatele a rostoucí).
            Chybějící watermark = první běh udělá plnou agregaci.
          * ``days=N`` — jen posledních N dní (explicitní okno; watermark
            nechává být, protože nepokrylo celou historii).
          * ``full=True`` — plná reagregace + reset watermarku (záchranná brzda).

        TZ-PACIENT (2026-09-23): „pražský den" v textu výš = ode dneška
        **den PACIENTA** (``user_profiles.timezone``); bez zóny = Praha jako
        doložený fallback (``tz_source``). Viz ``AGG_LOCAL_DAY_SQL``.

        Returns {days_written, scope, tz, tz_source}.
        """
        tz, tz_source = await self._resolve_agg_zone(user_id)
        params: dict = {"uid": user_id, "tz": tz.key}
        where_days = ""
        watermark: Optional[datetime] = None
        new_watermark: Optional[datetime] = None
        incremental = days is None and not full

        if days is not None:
            params["cutoff"] = datetime.now(timezone.utc) - timedelta(days=days)
            where_days = " AND timestamp >= :cutoff"
        elif incremental:
            watermark = await self._get_agg_watermark(user_id)
            if watermark is not None:
                # Které pražské dny se od watermarku změnily?
                # ⭐ UNION OBOU TABULEK (2026-08-27). Dřív se koukalo jen do
                # `garmin_realtime_readings` — jenže ta nese jen ČTYŘI
                # zrcadlené metriky. Dávka, ve které přišla POUZE respirace
                # nebo SpO₂ (obojí je v `garmin_ciq_samples` a nikde jinde),
                # by neposunula nic a ten den by se nikdy nepřepočítal:
                # data v DB, v reportu díra, nikde chyba. Přesně ten druh
                # tiché ztráty, kvůli které se tenhle balík dělá.
                # Indexy: ix_garmin_rt_user_created (0063) +
                #         ix_garmin_ciq_samples_user_created (0078).
                changed = await self.db.execute(
                    sa_text(
                        "SELECT MIN(d), MAX(d) FROM ("
                        f"  SELECT {AGG_LOCAL_DAY_SQL} AS d "
                        "  FROM garmin_realtime_readings "
                        "  WHERE user_id = :uid AND created_at > :wm "
                        "  UNION ALL "
                        f"  SELECT {AGG_LOCAL_DAY_SQL} AS d "
                        "  FROM garmin_ciq_samples "
                        "  WHERE user_id = :uid AND created_at > :wm"
                        ") x"
                    ),
                    {"uid": user_id, "wm": watermark, "tz": tz.key},
                )
                day_min, day_max = changed.one()
                if day_min is None:
                    # Nic nového → watermark se nehýbe (jinak by řádek
                    # s created_at < watermark mohl propadnout).
                    return {"days_written": 0, "scope": "incremental (no new data)"}
                # Rozsah místo výčtu dní: v praxi jde o 1–2 poslední dny;
                # u dávkového doplnění historie se přepočítá širší, ale stále
                # ohraničený rozsah (agregace je idempotentní).
                params["day_min"] = day_min
                params["day_max"] = day_max
                where_days = (
                    f" AND {AGG_LOCAL_DAY_SQL} "
                    "BETWEEN :day_min AND :day_max"
                )
            # watermark is None → plná agregace (první běh), where_days = ""

        if incremental:
            # Nový watermark = MAX(created_at) mínus bezpečnostní rezerva
            # (řádek mohl být vložen dřív, ale commitnut později).
            max_created = await self._max_ingest_created_at(user_id)
            if max_created is not None:
                new_watermark = max_created - timedelta(
                    minutes=AGG_WATERMARK_SAFETY_MINUTES
                )

        # ⭐⛔ NÁLEZ B2 OPRAVEN (2026-08-27) — `resting_heart_rate` UŽ NENÍ
        # `MIN(heart_rate)`.
        #
        # CO BYLO ŠPATNĚ
        # --------------
        # Denní MINIMUM tepu není klidový tep — je to nejnižší zachycená
        # hodnota (typicky při usínání). Widget v2 to navíc ZHORŠIL: dřív sem
        # chodil jeden vzorek za 5 minut (~288/den), v2 posílá celou
        # `SensorHistory` (~1440/den), takže minimum přes den kleslo
        # systematicky — a v DOKTORSKÉM REPORTU tím vznikl sestupný trend,
        # který na pacientovi neexistoval. Artefakt hustoty dat, ne zlepšení.
        #
        # CO JE MÍSTO TOHO
        # ----------------
        # Hodinky samy posílají `resting_heart_rate` =
        # `UserProfile.getProfile().averageRestingHeartRate`, tedy klidový tep
        # spočítaný GARMINEM. Bere se odtud (`garmin_ciq_samples`, migrace
        # 0075), zprůměrovaný přes pražský den — uvnitř dne je to prakticky
        # konstanta, protože je to sedmidenní klouzavý průměr.
        #
        # ⚠️ JE TO SEDMIDENNÍ PRŮMĚR, NE HODNOTA DNE. Kdo to zobrazuje
        #    (report), to musí takhle i popsat — jinak je to jen jiná lež.
        #
        # ⚠️ ZLOM V ŘADĚ: dny do 27. 8. 2026 mají v `garmin_daily_data`
        #    starou hodnotu `MIN(HR)`, novější mají Garminův klidový tep.
        #    `COALESCE` níž je ZÁMĚRNĚ ponechaný, aby se historie NEPŘEPSALA
        #    ani nesmazala — reagregace starého dne ho nechá být.
        #
        # ⚠️ POZITIVNÍ DETEKCE: den, ve kterém hodinky klidový tep neposlaly,
        #    dostane **NULL** (= díra v reportu), NE náhradní `MIN(HR)`.
        #    Chybějící hodnota je poctivá; systematicky driftující není.
        #    Když se `resting_heart_rate` v `garmin_ciq_samples` neobjevuje
        #    vůbec, znamená to, že ho ten model hodinek nevystavuje — a to je
        #    potřeba VIDĚT, ne zakrýt dopočtem.
        # ⭐⭐ AGREGACE PĚTI METRIK, KTERÉ SE DOSUD SBÍRALY NADARMO (0078)
        # ═══════════════════════════════════════════════════════════════════
        # Widget v2 posílá do `garmin_ciq_samples` devět metrik. Do W24 z nich
        # `garmin_daily_data` uměla přijmout jen pět; respirace, SpO₂,
        # kalorie a patra se zapisovaly a nikdo je nikdy nepřečetl.
        #
        # ⚠️ AGREGACE JE ROZHODNUTÍ, NE DETAIL — u každé metriky je níž
        # napsané PROČ zrovna tahle. Průměr NEDÁVÁ SMYSL U VŠEHO a špatně
        # zvolená agregace umí vyrobit trend, který na pacientovi není
        # (nález B2: `MIN(HR)` jako klidový tep, viz komentář výš).
        #
        # ⭐ FULL OUTER JOIN, ne LEFT JOIN. `r` je nad zrcadlenými metrikami
        # (`garmin_realtime_readings`), `c` nad `garmin_ciq_samples`. Den,
        # ve kterém dorazila JEN respirace nebo JEN SpO₂ (do zrcadlené
        # tabulky se nedostanou — sloupec pro ně nemá), by při LEFT JOINu
        # z výsledku úplně vypadl. Obě strany jsou filtrované na :uid, takže
        # `user_id` je konstanta.
        sql = sa_text(
            "INSERT INTO garmin_daily_data "
            "(user_id, date, steps, avg_stress, max_stress, resting_heart_rate, "
            " body_battery_high, body_battery_low, calories, "
            " avg_respiration_rate, min_respiration_rate, "
            " avg_spo2, min_spo2, spo2_measurements, "
            " floors_climbed, active_minutes, distance_meters, source) "
            "SELECT :uid, COALESCE(r.d, c.d), r.steps, r.avg_stress, r.max_stress, "
            "  c.resting_heart_rate, "
            "  r.body_battery_high, r.body_battery_low, c.calories, "
            "  c.avg_respiration_rate, c.min_respiration_rate, "
            "  c.avg_spo2, c.min_spo2, c.spo2_measurements, "
            "  c.floors_climbed, c.active_minutes, c.distance_meters, "
            "  'ciq_aggregate' "
            "FROM ("
            f"  SELECT {AGG_LOCAL_DAY_SQL} AS d, "
            "    MAX(steps) FILTER (WHERE steps IS NOT NULL) AS steps, "
            "    (AVG(stress) FILTER (WHERE stress > 0))::int AS avg_stress, "
            "    MAX(stress) FILTER (WHERE stress > 0) AS max_stress, "
            "    MAX(body_battery) FILTER (WHERE body_battery IS NOT NULL) "
            "      AS body_battery_high, "
            "    MIN(body_battery) FILTER (WHERE body_battery IS NOT NULL) "
            "      AS body_battery_low "
            "  FROM garmin_realtime_readings "
            f"  WHERE user_id = :uid{where_days} "
            "  GROUP BY d"
            ") r "
            "FULL OUTER JOIN ("
            f"  SELECT {AGG_LOCAL_DAY_SQL} AS d, "
            # ── klidový tep: Garminův SEDMIDENNÍ průměr, uvnitř dne prakticky
            #    konstanta → AVG je jen „vyber tu hodnotu". ⛔ NIKDY MIN(HR).
            "    ROUND(AVG(value) FILTER (WHERE metric = 'resting_heart_rate'))::int "
            "      AS resting_heart_rate, "
            # ── kalorie: KUMULATIVNÍ denní čítač (reset o půlnoci) →
            #    maximum = poslední (nejvyšší) stav dne. ⛔ Průměr by dal
            #    zhruba polovinu skutečnosti, protože se průměruje průběh dne.
            "    (MAX(value) FILTER (WHERE metric = 'calories'))::int AS calories, "
            # ── patra: totéž, kumulativní čítač → MAX.
            "    (MAX(value) FILTER (WHERE metric = 'floors'))::int AS floors_climbed, "
            # ── aktivní minuty a vzdálenost: kumulativní čítače → MAX.
            #    ⚠️ Widget je dnes NEPOSÍLÁ → sloupce zůstanou NULL. To je
            #    poctivý stav; ⛔ nedopočítávat z kroků ani z ničeho jiného.
            "    (MAX(value) FILTER (WHERE metric = 'active_minutes'))::int "
            "      AS active_minutes, "
            "    (MAX(value) FILTER (WHERE metric = 'distance'))::int "
            "      AS distance_meters, "
            # ── respirace: INTENZIVNÍ veličina (dechů za minutu), ne čítač →
            #    průměr má fyzikální význam. ⛔ NE součet, ⛔ NE maximum
            #    (mluvení a pohyb dech zvedají → maximum měří chování, ne stav).
            "    ROUND((AVG(value) FILTER (WHERE metric = 'respiration'))::numeric, 1) "
            "      AS avg_respiration_rate, "
            #    Minimum = klidová dechová frekvence (spánek). Vzestup proti
            #    vlastní baseline je časný znak infekce → sick-day → rezistence.
            #    ⭐ Minimum je tu OPRÁVNĚNÉ (klid = fyziologické minimum téhle
            #    veličiny). U TEPU tatáž úvaha NEPLATÍ — tam minimum závisí na
            #    hustotě vzorkování, a právě to byl nález B2.
            "    MIN(value) FILTER (WHERE metric = 'respiration') "
            "      AS min_respiration_rate, "
            # ── SpO₂: měří se JEN OBČAS (Venu Sq 2 hlavně ve spánku), takže
            #    samotný průměr je zavádějící — „94 % ze tří vzorků" a
            #    „94 % ze tří set" jsou dvě jiná tvrzení. Proto se ukládají
            #    VŠECHNY TŘI: průměr, minimum a POČET MĚŘENÍ.
            "    ROUND((AVG(value) FILTER (WHERE metric = 'spo2'))::numeric, 1) "
            "      AS avg_spo2, "
            #    Minimum = nejnižší saturace dne; pro screening spánkové apnoe
            #    rozhoduje pokles, ne průměr. ⛔ Maximum je bezcenné (strop 100 %).
            "    MIN(value) FILTER (WHERE metric = 'spo2') AS min_spo2, "
            #    NULLIF(...,0): den bez měření musí dát NULL, ne nulu — nula by
            #    se přes COALESCE níž zapsala a přepsala případný starší údaj.
            "    NULLIF(COUNT(*) FILTER (WHERE metric = 'spo2'), 0)::int "
            "      AS spo2_measurements "
            "  FROM garmin_ciq_samples "
            f"  WHERE user_id = :uid{where_days} "
            "  GROUP BY d"
            ") c ON c.d = r.d "
            "ON CONFLICT (user_id, date) DO UPDATE SET "
            # ⚠️ COALESCE(EXCLUDED, stávající) je ZÁMĚRNÉ na všech sloupcích:
            # reagregace dne, ke kterému zdroj mlčí, NESMÍ smazat historii
            # (dny do 27. 8. 2026 mají v resting_heart_rate starou hodnotu
            # MIN(HR) — chráníme je, jen o tom zlomu musí čtenář vědět).
            "  steps = COALESCE(EXCLUDED.steps, garmin_daily_data.steps), "
            "  avg_stress = COALESCE(EXCLUDED.avg_stress, garmin_daily_data.avg_stress), "
            "  max_stress = COALESCE(EXCLUDED.max_stress, garmin_daily_data.max_stress), "
            "  resting_heart_rate = COALESCE(EXCLUDED.resting_heart_rate, garmin_daily_data.resting_heart_rate), "
            "  body_battery_high = COALESCE(EXCLUDED.body_battery_high, garmin_daily_data.body_battery_high), "
            "  body_battery_low = COALESCE(EXCLUDED.body_battery_low, garmin_daily_data.body_battery_low), "
            "  calories = COALESCE(EXCLUDED.calories, garmin_daily_data.calories), "
            "  avg_respiration_rate = COALESCE(EXCLUDED.avg_respiration_rate, garmin_daily_data.avg_respiration_rate), "
            "  min_respiration_rate = COALESCE(EXCLUDED.min_respiration_rate, garmin_daily_data.min_respiration_rate), "
            # ⚠️ avg_spo2 umí zapsat i backfill z Garmin Connect API
            # (`_upsert_daily`). Oba zdroje jsou Garmin; CIQ je dnes jediná
            # živá cesta (serverový login do Garminu nefunguje od SSO změny
            # 03/2026), takže čerstvější rollup vyhrává. Den bez CIQ měření
            # dá NULL a stará hodnota zůstane.
            "  avg_spo2 = COALESCE(EXCLUDED.avg_spo2, garmin_daily_data.avg_spo2), "
            "  min_spo2 = COALESCE(EXCLUDED.min_spo2, garmin_daily_data.min_spo2), "
            "  spo2_measurements = COALESCE(EXCLUDED.spo2_measurements, garmin_daily_data.spo2_measurements), "
            "  floors_climbed = COALESCE(EXCLUDED.floors_climbed, garmin_daily_data.floors_climbed), "
            "  active_minutes = COALESCE(EXCLUDED.active_minutes, garmin_daily_data.active_minutes), "
            "  distance_meters = COALESCE(EXCLUDED.distance_meters, garmin_daily_data.distance_meters), "
            "  updated_at = now()"
        )
        result = await self.db.execute(sql, params)
        if full:
            # Záchranná brzda: po plné reagregaci nastav watermark na aktuální
            # maximum, ať další běhy zase jedou inkrementálně.
            max_created = await self._max_ingest_created_at(user_id)
            await self._set_agg_watermark(
                user_id,
                None
                if max_created is None
                else max_created - timedelta(minutes=AGG_WATERMARK_SAFETY_MINUTES),
            )
        elif incremental and new_watermark is not None:
            await self._set_agg_watermark(user_id, new_watermark)
        await self.db.commit()
        if days is not None:
            scope = f"last {days}d"
        elif full:
            scope = "full"
        elif watermark is None:
            scope = "incremental (first run = full)"
        else:
            scope = "incremental"
        logger.debug(
            "garmin.aggregate.tz",
            user_id=user_id,
            tz=tz.key,
            tz_source=tz_source,
            scope=scope,
        )
        return {
            "days_written": result.rowcount,
            "scope": scope,
            "tz": tz.key,
            "tz_source": tz_source,
        }

    async def _resolve_agg_zone(self, user_id: int):
        """TZ-PACIENT (2026-09-23): zóna, ve které se láme den agregace.

        ⭐ Tentýž mechanismus jako noční okno dohledu a report
        (``patient_ops_service.resolve_patient_zones`` → ``safe_zoneinfo``),
        ⛔ žádný nový. Tři stavy: zóna z profilu (``"patient"``) / NULL nebo
        nesmysl ⇒ Praha jako DOLOŽENÝ fallback (``"fallback_prague"``; nesmysl
        se zaloguje). Výpadek dotazu ⇒ Praha pro všechny — agregace ⛔ nesmí
        spadnout kvůli zóně.

        Lazy import: ``patient_ops_service`` je modul dohledu; tahle služba ho
        potřebuje jen pro tenhle jeden helper.
        """
        from services.patient_ops_service import resolve_patient_zones

        zones = await resolve_patient_zones(
            self.db, [user_id], purpose="denní agregace Garminu"
        )
        return zones[user_id]

    async def get_cached(self, user_id: int) -> Optional[GarminDailySummary]:
        """
        Get cached daily summary from DB without calling Garmin API.
        Returns None if no connection exists or not active.
        """
        conn = await self._get_connection(user_id)
        if not conn or not conn.is_active:
            return None

        # TZ-PACIENT (2026-09-22): cache date musí odpovídat dni PACIENTA
        # (fail-safe Praha) — stejná hranice jako `fetch_today()`, jinak by
        # cache tvrdila jiný den než čerstvý fetch.
        _cached_today = today_prague(await resolve_user_timezone(self.db, user_id))
        return GarminDailySummary(
            # TIMEZONE-FIX D5 2026-07: lokální dnešek — cache date musí odpovídat
            # lokálnímu dni uživatele, ne serverovému (UTC) dni.
            date=_cached_today.isoformat(),
            steps=conn.steps,
            step_goal=conn.step_goal,
            body_battery_charged=conn.body_battery_charged,
            body_battery_drained=conn.body_battery_drained,
            body_battery_highest=conn.body_battery_highest,
            body_battery_lowest=conn.body_battery_lowest,
            avg_stress=conn.avg_stress,
            max_stress=conn.max_stress,
            sleep_duration_seconds=conn.sleep_duration_seconds,
            sleep_score=conn.sleep_score,
            sleep_deep_seconds=conn.sleep_deep_seconds,
            sleep_light_seconds=conn.sleep_light_seconds,
            sleep_rem_seconds=conn.sleep_rem_seconds,
            sleep_awake_seconds=conn.sleep_awake_seconds,
            avg_spo2=conn.avg_spo2,
            avg_heart_rate=conn.avg_heart_rate,
            resting_heart_rate=conn.resting_heart_rate,
            last_sync=conn.last_sync_at.isoformat() if conn.last_sync_at else None,
        )

    async def sync_all_users(self) -> int:
        """
        Sync all active Garmin connections.
        Suitable for background scheduler (every 15 min).

        Returns number of successfully synced users.

        # TODO: Wire into background scheduler (APScheduler or similar)
        # in a future milestone. For now, this method is available for
        # manual invocation via the /api/v1/garmin/sync endpoint.
        """
        # ⭐ V5-Z2 (V5-B Předat 6, stejně jako SECOPS01 u Dexcom/Libre):
        # deaktivovaný ÚČET se nestahuje, i když připojení zůstává aktivní
        # (deaktivace je vratná a připojení se nemaže).
        from models.user import User

        result = await self.db.execute(
            select(GarminConnection)
            .join(User, User.id == GarminConnection.user_id)
            .where(
                GarminConnection.is_active == True,  # noqa: E712
                User.is_active == True,  # noqa: E712
            )
        )
        connections = result.scalars().all()

        synced = 0
        for conn in connections:
            try:
                await self.fetch_today(conn.user_id)
                synced += 1
            except Exception:
                logger.warning(
                    "garmin.sync_all.user_failed",
                    user_id=conn.user_id,
                )
        return synced

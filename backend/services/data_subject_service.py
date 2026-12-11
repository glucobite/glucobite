"""
Data-subject service (GDPR foundation — Codex nález D-04).

JEDEN zdroj pravdy o VŠECH user-owned datech GlucoBite:

  * ``OWNED_TABLES`` — centrální registry všech tabulek + souborových úložišť,
    která patří jednomu uživateli. Používá ho JAK export-all, TAK hard-delete,
    takže se na žádnou tabulku nezapomene (přidáš model → přidáš 1 řádek sem).
  * ``DataSubjectService`` — tři data-subject operace nad tímto registrem:
      1. ``export_all_zip`` / ``export_all_json`` — kompletní export dat uživatele
         s manifestem (Right to data portability / access).
      2. ``deactivate``    — měkká, VRATNÁ deaktivace účtu.
      3. ``hard_delete``   — nevratné, kaskádové fyzické smazání (Right to erasure).

Zásady:
  * Multi-user / tenant scoping: KAŽDÝ dotaz filtruje na ``user_id`` (nebo přes
    ``meals.user_id`` u ``meal_aliases``, které vlastní user_id nemá). Služba
    NIKDY nepracuje s cizím uživatelem — dostává jen ``current_user``.
  * Hard-delete běží v JEDNÉ transakci, ve FK-bezpečném pořadí (děti → rodiče),
    a jako poslední fyzicky smaže ``users`` řádek. ``audit_logs`` se NEMAŽE
    (FK ``ON DELETE SET NULL`` → řádky přežijí anonymizované; stopa zůstává)
    — ⭐ kromě auditu ruční glykémie ``glucose.manual_*`` (R8-D2, nese hodnotu
    glykémie, IP a UA), ten se se smazáním účtu maže.
  * Tajemství (tokeny, šifrované cizí přihlašovací údaje, hash hesla) se do
    exportu NEDÁVAJÍ — redigují se podle názvu sloupce, dva čistě bezpečnostní
    token-tabulky se z exportu vynechávají úplně (mazat se ale musí).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat as stat_mod
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import AsyncIterator, Literal, Optional

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from repositories.refresh_token_repo import RefreshTokenRepository
from services.audit_service import AuditService
# SECOPS06 / Q23 A (vlna V5-B): deník odvolání mimo DB — zápis až PO commitu.
from services.erasure_ledger import DUVOD_SMAZANI_UCTU, zapis_udalost
# K7 / 2026-08-28: hard-delete MUSÍ zapsat tombstone stejně jako odvolání souhlasu
# s trénováním — jinak obnova zálohy vzkřísí uživatele i s uděleným souhlasem.
from services.training_suppression import (
    purge_artifacts_for_subject,
    suppress_subject,
)
from utils.errors import AppError
from utils.pseudonym import pseudonymous_subject_id
from utils.field_crypto import decrypt_bytes, decrypt_json  # D-02: at-rest šifrování
from utils.logging import get_logger

# --- user-owned modely (importujeme přímo z modulů — část z nich není v
#     models/__init__, ale to nevadí, potřebujeme jen třídy pro dotazy) --------
from models.app_error_log import AppErrorLog
from models.app_event_log import AppEventLog
from models.audit_log import AuditLog
from models.blood_pressure import BloodPressureReading
from models.bolus_suggestion import BolusSuggestion
from models.device_token import DeviceToken
from models.dexcom_connection import DexcomConnection
from models.garmin_activity import GarminActivity
from models.device_monitor_heartbeat import DeviceMonitorHeartbeat
from models.garmin_ciq_agg_state import GarminCiqAggState
from models.garmin_ciq_sample import GarminCiqSample
from models.garmin_connection import GarminConnection
from models.garmin_daily_data import GarminDailyData
from models.garmin_pair_code import GarminPairCode
from models.garmin_realtime_reading import GarminRealtimeReading
from models.glucose_reading import GlucoseReading
from models.health_connect_daily import HealthConnectDaily
from models.health_connect_hr_reading import HealthConnectHRReading
from models.health_readings import Hba1cReading, WeightReading
from models.insulin_dose import InsulinDose
from models.insulin_pen_subtype import InsulinPenSubtype
from models.iob_parametry import IobNabehOdhad, UserIobSetting
from models.iob_timeline import IOBTimeline
from models.isf_estimate import ISFEstimate, ISFKorekce
from models.lab_result import LabResult
from models.libre_connection import LibreConnection
from models.meal import Meal
from models.meal_alias import MealAlias
from models.meal_category import MealCategory
from models.meal_event import MealEvent
from models.meal_protocol import MealProtocol
from models.meal_response import MealResponse
from models.medical_document import MedicalDocument
from models.missed_bolus_event import MissedBolusEvent
from models.model_shadow_prediction import ModelAShadowPrediction
from models.notification_log import NotificationLog
from models.oauth_state import OAuthState
from models.oura_daily_readiness import OuraDailyReadiness
from models.oura_daily_sleep import OuraDailySleep
from models.oura_heartrate import OuraHeartrate
from models.oura_token import OuraToken
from models.password_reset_token import PasswordResetToken
from models.refresh_token import RefreshToken
from models.report_snapshot import ReportSnapshot
from models.report_token import ReportToken
from models.rescue_event import RescueEvent
from models.rescue_item import UserRescueItem  # 0071 — katalog „čím léčím hypo"
from models.sensor_session import SensorSession
from models.user import User
from models.user_app_settings import UserAppSettings
from models.user_consent import UserConsent
from models.user_data_source import UserDataSource
from models.user_pen_config import UserPenConfig
from models.user_profile import UserProfile
from models.user_profile_history import UserProfileHistory  # 0104 K9
from models.donation import DonationIdentity, DonationPackage, DonationSettings  # 0105 F9
from models.supply_operation_receipt import SupplyOperationReceipt  # 0092 (V4-8)
from models.user_supplies import UserSupply

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Konstanty
# ---------------------------------------------------------------------------
EXPORT_SCHEMA_VERSION = 1
# Best-effort — drž v souladu s FastAPI(title=..., version=...) v main.py.
APP_VERSION = "1.0.0"
# Kolik řádků najednou vytáhnout ze streamu (velké CGM → bounded paměť).
STREAM_BATCH = 1000

# Scoping — jak řádek tabulky svázat s uživatelem.
SCOPE_USER_ID = "user_id"          # WHERE model.user_id == uid
SCOPE_VIA_MEALS = "via_meals"      # WHERE model.meal_id IN (SELECT id FROM meals WHERE user_id == uid)
# V4-8 (vlna V5-B): účtenky zásob nemají user_id — vlastněny přes user_supplies.
SCOPE_VIA_SUPPLIES = "via_supplies"  # WHERE model.supply_id IN (SELECT id FROM user_supplies WHERE user_id == uid)

# Názvové vzory sloupců, jejichž hodnota se v exportu REDIGUJE (case-insensitive
# substring). Chrání před únikem tokenů / šifrovaných cizích creds / hash hesla
# do exportního balíku.
REDACT_PATTERNS: tuple[str, ...] = (
    "token",       # report_tokens.token, oura_tokens.access_token/refresh_token, garmin_token_json
    "password",    # users.hashed_password, dexcom enc_password
    "secret",
    "oauth",
    "hashed",      # users.hashed_password
    "credential",
    "enc_user",    # dexcom_connections.enc_username (Fernet ciphertext)
    "enc_pass",    # dexcom_connections.enc_password (Fernet ciphertext)
    "enc_email",   # libre_connections.enc_email (Fernet ciphertext)
)


@dataclass(frozen=True)
class OwnedTable:
    """Jeden záznam registru user-owned dat."""

    key: str                          # stabilní klíč = název tabulky
    model: type                       # ORM model třída
    scope: str = SCOPE_USER_ID        # jak scope-ovat na uživatele
    include_in_export: bool = True     # zahrnout do export-all?
    include_in_hard_delete: bool = True  # mazat při hard-delete?
    note: str = ""


# ---------------------------------------------------------------------------
# REGISTRY — JEDEN zdroj pravdy. Pořadí je FK-bezpečné pro hard-delete
# (děti → rodiče); export na pořadí nezáleží. Nové user-owned tabulce stačí
# přidat jeden řádek sem a export i delete ji automaticky zohlední.
# ---------------------------------------------------------------------------
OWNED_TABLES: list[OwnedTable] = [
    # --- meal cluster (děti první, ať jsou deletes korektní by-construction) ---
    OwnedTable("meal_aliases", MealAlias, scope=SCOPE_VIA_MEALS,
               note="Bez vlastního user_id — vlastněno přes meals.id (CASCADE)."),
    # V2c-A (migrace 0090) / předáno V2c-B: dítě insulin_doses ⇒ PŘED ní.
    OwnedTable("isf_korekce", ISFKorekce,
               note="Čisté korekce pro ISF (V2c-A). FK insulin_dose_id (CASCADE)."),
    OwnedTable("insulin_doses", InsulinDose,
               note="FK meal_event_id / bolus_suggestion_id (SET NULL)."),
    OwnedTable("bolus_suggestions", BolusSuggestion,
               note="FK meal_protocol_id / meal_id (SET NULL)."),
    OwnedTable("meal_responses", MealResponse,
               note="FK meal_event_id (CASCADE)."),
    OwnedTable("missed_bolus_events", MissedBolusEvent,
               note="FK meal_event_id (CASCADE)."),
    OwnedTable("meal_protocols", MealProtocol,
               note="FK meal_id / meal_event_id (SET NULL)."),
    OwnedTable("meal_events", MealEvent,
               note="FK meal_id (SET NULL). Také drží photo_path → soubory."),
    OwnedTable("meals", Meal,
               note="FK category_id (SET NULL). Rodič meal_aliases (CASCADE)."),
    OwnedTable("meal_categories", MealCategory),
    # --- samostatná zdravotní / integrace data (bez inter-FK) ---
    OwnedTable("glucose_readings", GlucoseReading, note="CGM — může být velké."),
    OwnedTable("iob_timeline", IOBTimeline),
    OwnedTable("isf_estimates", ISFEstimate),
    OwnedTable("rescue_events", RescueEvent,
               note="Léčba hypoglykémie. Od 0071 nese gramy sacharidů + typ cukru."),
    # 0071: katalog „čím léčím hypoglykémii" (název, gramů na kus, typ cukru).
    # Je to nastavení, ne měření — ale je user-owned, takže patří do exportu
    # i do hard-delete. Bez řádku tady by po výmazu účtu zůstal viset.
    OwnedTable("user_rescue_items", UserRescueItem,
               note="Katalog položek pro léčbu hypo — gramáže opsané z obalů."),
    OwnedTable("blood_pressure_readings", BloodPressureReading),
    OwnedTable("hba1c_readings", Hba1cReading),
    OwnedTable("weight_readings", WeightReading),
    # --- karta pacienta (Fáze B): dokumenty PŘED lab hodnotami (child → parent;
    #     medical_documents.linked_lab_id → lab_results SET NULL). Hodnoty jsou
    #     plaintext (dotazovatelné) → export je čitelný; soubory dokumentů leží
    #     v {upload_dir}/{uid}/medical_docs/ a export/hard-delete je pokrývá přes
    #     _add_user_files_s_neoverenymi / _smaz_strom po commitu (rekurzivně, viz níže). ---
    OwnedTable("medical_documents", MedicalDocument,
               note="Metadata dokumentů; soubory (šifrované) jsou v files/ exportu."),
    OwnedTable("lab_results", LabResult,
               note="Strukturované lab hodnoty (plaintext — dotazovatelné pro korelace)."),
    OwnedTable("insulin_pen_subtypes", InsulinPenSubtype),
    # ⭐ B7 (migrace 0101): parametry aktivního inzulinu uživatele s historií
    # změn — nastavení, které vstupuje do výpočtu IOB ⇒ export i výmaz.
    OwnedTable("user_iob_settings", UserIobSetting,
               note="Parametry aktivního inzulinu (DIA/peak) s historií změn (B7)."),
    # ⭐ B30.2 f1 (migrace 0102): odhad náběhu inzulinu z vlastních korekcí
    # (nanečisto) — odvozený údaj o uživateli ⇒ export i výmaz.
    OwnedTable("iob_nabeh_odhady", IobNabehOdhad,
               note="Odhad doby náběhu inzulinu z vlastních dat (B30.2, nanečisto)."),
    # 2026-08-28 (registr byl pozadu za modely — 11 tabulek chybělo, takže je
    # export podle čl. 20 GDPR neobsahoval; mazání je „zachraňovala" jen DB
    # kaskáda ON DELETE CASCADE. Úplnost registru hlídá test
    # tests/test_owned_tables_registry_2026_08.py přes metadata SQLAlchemy.)
    OwnedTable("user_pen_configs", UserPenConfig,
               note="Nastavení per pero (náplň, prahy) — user-owned nastavení."),
    OwnedTable("sensor_sessions", SensorSession,
               note="Životní cyklus CGM senzorů (nasazení/expirace) — zdravotní data."),
    # ⭐ K9 (migrace 0104): append-only historie parametrů profilu — nastavení
    # v čase ⇒ export (čl. 20) i výmaz.
    OwnedTable("user_profile_history", UserProfileHistory,
               note="Historie ICR/ISF/cílů a nastavení appky (K9, append-only)."),
    OwnedTable("user_profiles", UserProfile),
    OwnedTable("user_app_settings", UserAppSettings),
    # Migrace 0081 — záměr u wearable zdrojů (use/dont_use/pause). Je to volba
    # uživatele (⛔ ne měření, ne token) → patří do exportu podle čl. 20 i do výmazu.
    OwnedTable("user_data_sources", UserDataSource,
               note="Záměr uživatele u wearable zdrojů (chce/nechce/pauza) — volba, ne data."),
    # V4-8 (vlna V5-B, migrace 0092): účtenky odečtu / doplnění zásob. Bez
    # vlastního user_id — scope přes user_supplies (dítě ⇒ PŘED rodičem).
    # Mazání by je uklidila i kaskáda, ale bez řádku tady chyběly v exportu
    # podle čl. 20 GDPR.
    OwnedTable("supply_operation_receipts", SupplyOperationReceipt,
               scope=SCOPE_VIA_SUPPLIES,
               note="Bez vlastního user_id — vlastněno přes user_supplies.id (CASCADE)."),
    OwnedTable("user_supplies", UserSupply),
    OwnedTable("app_event_log", AppEventLog),
    OwnedTable("app_error_log", AppErrorLog,
               note="Diagnostická telemetrie z mobilu (consent analytics_diagnostics). "
                    "Detaily jsou at-rest šifrované → export je dešifruje."),
    OwnedTable("notification_log", NotificationLog),
    OwnedTable("model_a_shadow_predictions", ModelAShadowPrediction,
               note="Shadow predikce Modelu A o TOMTO uživateli (nezobrazují se, "
                    "ale jsou to jeho odvozená zdravotní data)."),
    OwnedTable("report_snapshots", ReportSnapshot),
    OwnedTable("report_tokens", ReportToken,
               note="Sloupec `token` se v exportu reduguje (bearer PHI)."),
    OwnedTable("user_consents", UserConsent),
    # --- wearables / cizí integrace (tokeny/creds se v exportu redigují) ---
    OwnedTable("dexcom_connections", DexcomConnection,
               note="enc_username/enc_password (Fernet) → redigováno v exportu."),
    OwnedTable("garmin_connections", GarminConnection,
               note="garmin_token_json (Fernet) → redigováno v exportu."),
    OwnedTable("libre_connections", LibreConnection,
               note="enc_email/enc_password (Fernet) → redigováno v exportu."),
    OwnedTable("garmin_daily_data", GarminDailyData),
    OwnedTable("garmin_realtime_readings", GarminRealtimeReading),
    OwnedTable("garmin_ciq_samples", GarminCiqSample,
               note="Surové vzorky z CIQ widgetu (tep, stres, body battery)."),
    OwnedTable("garmin_ciq_agg_state", GarminCiqAggState,
               note="Stav agregace CIQ vzorků → denní data."),
    # Migrace 0079 — provozní tep telefonu (běží monitoring? má oprávnění?).
    # ⛔ ŽÁDNÁ zdravotní data, ale MÁ `user_id`, takže do registru patří:
    # jinak by chyběl v exportu podle čl. 20 a doklad o výmazu by byl neúplný.
    # Hlídá to `test_owned_tables_registry_2026_08.py` přes metadata SQLAlchemy.
    OwnedTable("device_monitor_heartbeats", DeviceMonitorHeartbeat,
               note="Provozní stav monitoringu na pozadí (bez zdravotních dat)."),
    OwnedTable("garmin_activities", GarminActivity,
               note="Aktivity/tréninky — zdravotní data."),
    OwnedTable("health_connect_daily", HealthConnectDaily),
    OwnedTable("health_connect_hr_readings", HealthConnectHRReading),
    OwnedTable("oura_tokens", OuraToken,
               note="access_token/refresh_token (Fernet) → redigováno v exportu."),
    OwnedTable("oura_daily_sleep", OuraDailySleep),
    OwnedTable("oura_daily_readiness", OuraDailyReadiness),
    OwnedTable("oura_heartrate", OuraHeartrate),
    # --- ⭐ F9 darování dat (migrace 0105). Pořadí FK: balíčky PŘED identitou.
    #     Soubory odchozí složky (<outbox>/<uid>/) maže hard_delete po commitu;
    #     do exportu jdou jen metadata balíčků (⛔ šifrované soubory). ---
    OwnedTable("donation_packages", DonationPackage,
               note="Log balíčků darování (metadata, otisky; skutečné období jen tady)."),
    OwnedTable("donation_settings", DonationSettings,
               note="Nastavení darování (kategorie, interval, kurzor)."),
    OwnedTable("donation_identity", DonationIdentity, include_in_export=False,
               note="Tajný HMAC klíč a posun kalendáře; donor_id je ve stavu API."),
    # --- čistě bezpečnostní token tabulky: MAZAT ano, EXPORTOVAT ne ---
    OwnedTable("refresh_tokens", RefreshToken, include_in_export=False,
               note="Jen bezpečnostní artefakt (hash tokenu) — nemá uživatelskou hodnotu."),
    OwnedTable("password_reset_tokens", PasswordResetToken, include_in_export=False,
               note="Jen bezpečnostní artefakt. FK users bez ON DELETE → mazat PŘED users řádkem."),
    OwnedTable("device_tokens", DeviceToken, include_in_export=False,
               note="⚠️ 2026-09-01 OPRAVA POPISU: tohle NEJSOU push tokeny. "
                    "Backend nemá žádnou push/FCM infrastrukturu; tabulka drží "
                    "`jti` device JWT pro hodinky Garmin (viz models/device_token.py). "
                    "MAZAT ano (jinak by cizí hodinky dál četly data), exportovat ne."),
    OwnedTable("garmin_pair_codes", GarminPairCode, include_in_export=False,
               note="Jednorázové párovací kódy hodinek — krátkodobé tajemství."),
    OwnedTable("oauth_states", OAuthState, include_in_export=False,
               note="CSRF state pro OAuth (Oura) — krátkodobé tajemství."),
    # --- audit: EXPORTOVAT (historie přístupů uživatele), ale NEMAZAT ---
    #     (⭐ výjimka R8-D2: `AUDIT_AKCE_MAZANE_SE_SMAZANIM_UCTU` maže hard_delete krok 5c)
    OwnedTable("audit_logs", AuditLog, include_in_hard_delete=False,
               note="Stopa se drží. FK ON DELETE SET NULL → řádky přežijí anonymizované. "
                    "Výjimka R8-D2: audit ruční glykémie (glucose.manual_*) se se smazáním účtu maže."),
]

#: ⭐ R8-D2 (majitel 6. 11. 2026 „Mazat se smazáním účtu“): auditní akce, které
#: nesou zdravotní hodnotu (glykémie + čas) s IP / user-agentem ⇒ se smazáním
#: účtu se mažou (``hard_delete`` krok 5c). Jen tyto — zbytek auditu zůstává.
AUDIT_AKCE_MAZANE_SE_SMAZANIM_UCTU: tuple[str, ...] = (
    "glucose.manual_updated",
    "glucose.manual_deleted",
)

# Sanity: klíče musí být unikátní (chrání proti překlepovému duplikátu).
assert len(OWNED_TABLES) == len({t.key for t in OWNED_TABLES}), "duplicitní klíč v OWNED_TABLES"


# ---------------------------------------------------------------------------
# Serializace / redakce
# ---------------------------------------------------------------------------
def _should_redact(column_name: str) -> bool:
    name = column_name.lower()
    return any(pat in name for pat in REDACT_PATTERNS)


def _json_default(value):
    """Fallback pro json.dumps u typů, které nejsou nativně serializovatelné."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return "[binary]"
    if isinstance(value, Enum):
        return value.value
    return str(value)


def _serialize_row(obj) -> dict:
    """ORM řádek → dict přes introspekci sloupců (automaticky pokryje i nové
    sloupce). Tajné sloupce se redigují podle názvu."""
    out: dict = {}
    for col in obj.__table__.columns:
        name = col.name
        val = getattr(obj, name)
        if val is not None and _should_redact(name):
            out[name] = "[redacted]"
        else:
            # D-02: přechodné dešifrování at-rest šifrovaných JSONB blobů
            # ({"_enc": token} → plaintext) — export musí obsahovat ČITELNÁ
            # data (GDPR portabilita). Nešifrované hodnoty (skaláry, datum,
            # legacy plaintext dict) projdou beze změny.
            out[name] = decrypt_json(val)
    return out


def _sha256(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _condition(entry: OwnedTable, uid: int):
    """WHERE klauzule scope-ující tabulku na jednoho uživatele."""
    if entry.scope == SCOPE_VIA_MEALS:
        return entry.model.meal_id.in_(select(Meal.id).where(Meal.user_id == uid))
    if entry.scope == SCOPE_VIA_SUPPLIES:
        return entry.model.supply_id.in_(
            select(UserSupply.id).where(UserSupply.user_id == uid)
        )
    return entry.model.user_id == uid


def _user_upload_dir(uid: int) -> str:
    """Adresář souborů (fotky jídel) daného uživatele. int() = anti path-traversal."""
    return os.path.join(settings.upload_dir, str(int(uid)))


# ⭐ U15 (19. 10. 2026, DK11 — export): dřív ``os.path.isdir`` + ``os.walk``
# bez ``onerror`` ⇒ nečitelná složka / soubor (EACCES, I/O chyba) se z exportu
# TIŠE vynechala a manifest tvrdil „kompletní". Teď stejně jako výmaz účtu
# (``_stav_cesty``): „neexistuje" ≠ „nevím". Co nejde ověřit / přečíst, je
# v manifestu pod ``files_unverifiable`` (+ ``files_complete: false``),
# v souhrnu a v auditu, a v logu ERROR ``data.export_files_unverifiable``.
# ⛔ Nic se nevynechá potichu.
def _neovereno(d: str, cesta: str, chyba: BaseException) -> dict:
    """Záznam „nevím" pro manifest — relativní cesta (bez absolutní cesty
    serveru) + typ chyby."""
    try:
        rel = os.path.relpath(cesta, d).replace(os.sep, "/")
    except ValueError:
        rel = "?"
    rel = "" if rel == "." else rel
    return {"path": f"files/{rel}", "error": type(chyba).__name__}


def _projdi_soubory_uzivatele(uid: int) -> tuple[list[tuple[str, str]], list[dict]]:
    """Projde adresář uživatele REKURZIVNĚ (fotky jídel v kořeni + zdravotní
    dokumenty v medical_docs/). Vrací ``(soubory, neovereno)``:
      * ``soubory`` = [(absolutní cesta, relativní cesta)] doloženě běžných souborů,
      * ``neovereno`` = [{"path", "error"}] složky / soubory, které NEJDE ověřit
        (stat / listdir selhal jinak než „neexistuje")."""
    d = _user_upload_dir(uid)
    soubory: list[tuple[str, str]] = []
    neovereno: list[dict] = []
    stav, chyba = _stav_cesty_s_chybou(d, adresar=True, user_id=uid)
    if stav == "ne":
        return soubory, neovereno
    if stav == "nevim":
        neovereno.append(_neovereno(d, d, chyba))
        return soubory, neovereno

    def _onerror(e: OSError) -> None:
        neovereno.append(_neovereno(d, getattr(e, "filename", None) or d, e))

    for root, _dirs, names in os.walk(d, onerror=_onerror):
        for name in sorted(names):
            fpath = os.path.join(root, name)
            try:
                st = os.stat(fpath)
            except FileNotFoundError:
                continue  # zmizel mezi listdir a stat — není co exportovat
            except OSError as e:
                neovereno.append(_neovereno(d, fpath, e))
                continue
            if not stat_mod.S_ISREG(st.st_mode):
                continue
            rel = os.path.relpath(fpath, d).replace(os.sep, "/")
            soubory.append((fpath, rel))
    return soubory, neovereno


def _zaloguj_neovereno(uid: int, neovereno: list[dict], *, fmt: str) -> None:
    if neovereno:
        logger.error(
            "data.export_files_unverifiable",
            user_id=uid, format=fmt, count=len(neovereno),
            error=neovereno[0]["error"],
        )


def _list_user_files_s_neoverenymi(uid: int) -> tuple[list[dict], list[dict]]:
    """Metadata souborů uživatele (relativní cesta + velikost), bez čtení
    obsahu, + seznam neověřitelných cest (viz ``_projdi_soubory_uzivatele``)."""
    soubory, neovereno = _projdi_soubory_uzivatele(uid)
    out: list[dict] = []
    for fpath, rel in soubory:
        try:
            out.append({"path": f"files/{rel}", "bytes": os.path.getsize(fpath)})
        except FileNotFoundError:
            continue
        except OSError as e:
            neovereno.append({"path": f"files/{rel}", "error": type(e).__name__})
    return out, neovereno


# ---------------------------------------------------------------------------
# SECOPS03 (audit 2026-09-23, vlna V5-B): soubory smazaného účtu
# ---------------------------------------------------------------------------
# Dřív: `rmtree(ignore_errors=True)` PŘED commitem a počet spočítaný PŘEDEM.
#   * commit selhal ⇒ fotky a lékařské dokumenty nevratně pryč, účet zůstal,
#   * mazání selhalo ⇒ odpověď přesto hlásila „smazáno N souborů".
# Teď: adresář se před SQL jen PŘESUNE do koše (rename na stejném disku),
# po selhání commitu se vrátí zpátky; po commitu se maže soubor po souboru
# a hlásí se jen DOLOŽENĚ smazané. Co smazat nejde, zůstane v koši
# (`<upload_dir>/.trash/<uid>-<čas>`), zapíše se `logger.error` a dočistí
# ho `uklid_kose()` (⇒ týdenní úklid — předáno V5-C).
TRASH_DIRNAME = ".trash"


def _trash_root() -> str:
    return os.path.join(settings.upload_dir, TRASH_DIRNAME)


# ⭐⭐ B8-SOUBORY (nález 3 / SO29-NEW-01, 1. 10. 2026): „neexistuje" ≠
# „nevím". ``os.path.isdir`` / ``os.path.lexists`` spolknou JAKOUKOLI
# ``OSError`` ze ``stat`` (EACCES, I/O chyba) a vrátí ``False`` ⇒ výmaz účtu
# hlásil „0 čeká, hotovo" a úklid koše mazal značku ``.odlozeno`` jako
# vyřízenou, přestože fotky a lékařské dokumenty dál ležely na disku (DK11).
# Teď se ptáme přímo ``os.stat`` / ``os.lstat``:
#   * ``FileNotFoundError`` / ``NotADirectoryError`` ⇒ ``"ne"`` (opravdu není),
#   * jiná ``OSError`` ⇒ ``"nevim"`` + ERROR ``account.files_path_unverifiable``.
# ⛔ Oprava nikdy nesmaže VÍC než dřív — jen mění „nevím" z „hotovo" na „čeká".
StavCesty = Literal["ano", "ne", "nevim"]


def _stav_cesty_s_chybou(
    cesta: str, *, adresar: bool, user_id: Optional[int] = None,
) -> tuple[StavCesty, Optional[OSError]]:
    """Jako ``_stav_cesty``, navíc vrací původní ``OSError`` u ``"nevim"``."""
    try:
        st = os.stat(cesta) if adresar else os.lstat(cesta)
    except (FileNotFoundError, NotADirectoryError):
        return "ne", None
    except OSError as e:
        logger.error(
            "account.files_path_unverifiable",
            user_id=user_id, path=cesta, error=type(e).__name__,
        )
        return "nevim", e
    if adresar and not stat_mod.S_ISDIR(st.st_mode):
        # Existuje, ale není to adresář — stejně jako dřív `isdir` ⇒ „ne".
        return "ne", None
    return "ano", None


def _stav_cesty(
    cesta: str, *, adresar: bool, user_id: Optional[int] = None,
) -> StavCesty:
    """Existuje cesta? ``"ano"`` / ``"ne"`` / ``"nevim"`` (stat selhal jinak
    než „neexistuje" — ERROR v logu). ``adresar=True`` = ``os.stat`` a musí to
    být adresář (náhrada ``isdir``); ``adresar=False`` = ``os.lstat``, cokoli
    včetně symlinku (náhrada ``lexists``)."""
    return _stav_cesty_s_chybou(cesta, adresar=adresar, user_id=user_id)[0]


def _presun_do_kose(uid: int) -> Optional[str]:
    """Přesune adresář uživatele do koše. Vrací cestu v koši, None = nebylo co.
    ``OSError`` propadne (volající přejde na mazání až po commitu).

    ⭐ B8-SOUBORY: když existenci adresáře NEJDE ověřit (``"nevim"``), vyhodí
    původní ``OSError`` — volající tak přejde do větve ``mazat_po_commitu``
    (a případně značky), místo aby to vzal jako „nebylo co"."""
    d = _user_upload_dir(uid)
    stav, chyba = _stav_cesty_s_chybou(d, adresar=True, user_id=uid)
    if chyba is not None:  # stav == "nevim"
        raise chyba
    if stav == "ne":
        return None
    os.makedirs(_trash_root(), exist_ok=True)
    razitko = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    cil = os.path.join(_trash_root(), f"{int(uid)}-{razitko}")
    os.rename(d, cil)
    return cil


def _vrat_z_kose(uid: int, cesta: str) -> None:
    """Commit selhal ⇒ soubory zpátky. ⛔ Nikdy nepřepisuje: když mezitím
    vznikl nový adresář, soubory zůstanou v koši a řekne se to nahlas."""
    d = _user_upload_dir(uid)
    try:
        if os.path.exists(d):
            raise FileExistsError(d)
        os.rename(cesta, d)
    except OSError as e:
        logger.error(
            "account.delete_files_restore_failed",
            user_id=uid, trash_path=cesta, error=type(e).__name__,
        )


def _smaz_strom(koren: str) -> tuple[int, int]:
    """Smaže soubory po jednom (zdola). Vrací (smazáno, zbylo) — počítá jen
    DOLOŽENÉ smazání; chybějící soubor se nepočítá ani jako smazaný, ani
    jako zbylý.

    ⭐⭐ SO-NEW-02 (audit 27. 9. 2026): složka, do které ``os.walk`` nevidí
    (práva, I/O chyba), se dřív tiše přeskočila ⇒ ``(0, 0)`` = „nic nezbylo",
    přestože fotky pacienta dál ležely na disku a dohled mlčel. Teď:
      * každá neprošlá složka (``onerror``) = ``zbylo += 1`` (počet souborů
        v ní neznáme, ale je to ≥ 1 neověřená položka);
      * invariant na konci: kořen pořád EXISTUJE ⇒ ``zbylo >= 1``
        (DK11: „nevíme, jestli je pryč" ⛔ není „smazáno").

    ⭐ B8-SOUBORY (1. 10. 2026): kořen, jehož existenci nejde ověřit (stat
    selže jinak než „neexistuje"), = ``(0, 1)``, ne ``(0, 0)``. Totéž
    koncová kontrola (dřív ``lexists``, které chybu spolklo jako „není").
    """
    smazano = 0
    zbylo = 0
    stav_korene = _stav_cesty(koren, adresar=True)
    if stav_korene == "ne":
        return 0, 0
    if stav_korene == "nevim":
        return 0, 1
    neprosle: list[OSError] = []
    for root, dirs, names in os.walk(koren, topdown=False, onerror=neprosle.append):
        for name in names:
            cesta = os.path.join(root, name)
            try:
                os.remove(cesta)
                smazano += 1
            except FileNotFoundError:
                continue
            except OSError:
                zbylo += 1
        for dn in dirs:
            try:
                os.rmdir(os.path.join(root, dn))
            except OSError:
                pass
    try:
        os.rmdir(koren)
    except OSError:
        pass
    zbylo += len(neprosle)
    if _stav_cesty(koren, adresar=False) != "ne":
        zbylo = max(zbylo, 1)
    if neprosle:
        logger.error(
            "account.files_cleanup_unreadable_dirs",
            dirs=len(neprosle), error=type(neprosle[0]).__name__,
        )
    return smazano, zbylo


def _smaz_odchozi_darovani(uid: int) -> tuple[int, int]:
    """⭐ F9: smaže ``<outbox>/<uid>/`` (balíčky darování). ⛔ Nikdy nevyhodí."""
    try:
        from services.donation.odchozi import slozka_uzivatele

        smazano, zbylo = _smaz_strom(slozka_uzivatele(uid))
    except Exception as e:  # noqa: BLE001
        logger.error("account.donation_outbox_cleanup_failed", user_id=uid,
                     error=type(e).__name__)
        return 0, 1
    if zbylo:
        logger.error("account.donation_outbox_cleanup_pending", user_id=uid,
                     files_pending=zbylo)
    return smazano, zbylo


# ⭐ V5-OPRAVY L2 (V5-REVIZE): úklid koše smí smazat JEN položku účtu, který
# už v `users` NENÍ, a jen když je starší než `KOS_MIN_STARI`.
#   * Živý účet v koši = vrácení po neúspěšném smazání selhalo (nebo souběh
#     s právě běžícím smazáním) ⇒ ⛔ nikdy nemazat; staré ⇒ ERROR a nechat
#     člověku (DK11, ⛔ nic nemaže data živého účtu).
#   * Proč 24 h: (a) smazání účtu trvá sekundy, takže čerstvá položka může
#     patřit transakci, která ještě neskončila; (b) během obnovy DB ze zálohy
#     (restore.sh) může tabulka `users` chvíli chybět nebo být prázdná — úklid
#     by pak koš vzal za „smazané účty"; (c) majitel má po ERRORu
#     `account.delete_files_restore_failed` aspoň den na ruční vrácení.
#     Týdenní úklid tím nic neztrácí — položka se smaže při dalším běhu.
#   * Stáří se bere z razítka v názvu (čas přesunu do koše, UTC), ne z mtime
#     (rename mtime adresáře nemění spolehlivě). Nerozpoznaný název ⇒ nechat.
KOS_MIN_STARI = timedelta(hours=24)
_KOS_POLOZKA = re.compile(r"^(\d+)-(\d{8}T\d{12})$")
# ⭐⭐ SO-NEW-03 (audit 27. 9., rozhodnutí majitele 28. 9. 2026): „stvrzenka"
# odloženého mazání. Když se při smazání účtu nepovede přesun do koše A PAK
# ani smazání z původního místa, soubory by zůstaly v `<upload_dir>/<uid>`
# NAVŽDY — týdenní úklid prochází jen koš a účet už neexistuje, takže se
# nikdo znovu nezeptá. Proto se do koše zapíše prázdná značka
# `<uid>-<razítko>.odlozeno`; `uklid_kose` ji zpracuje se STEJNÝMI pojistkami
# (účet v `users` není, stáří ≥ 24 h). ⛔ Obecné mazání „opuštěných" složek
# `<upload_dir>/<číslo>` se NEDĚLÁ (po obnově starší zálohy DB by smazalo
# soubory účtů založených po datu zálohy — DK11).
ODLOZENO_PRIPONA = ".odlozeno"
_KOS_ZNACKA = re.compile(r"^(\d+)-(\d{8}T\d{12})\.odlozeno$")


async def _stav_darovani_pred_vymazem(db: AsyncSession, uid: int) -> dict:
    """K-F9-1: ``had_donation`` (kdy vznikla identita dárce), ``donation_revoked``
    (žádná aktivní identita), ``donation_sent_not_revoked`` (balíčky ve schránce
    od dosud aktivní identity — data u výzkumu zůstanou, dokud dárce neodvolá).
    ⛔ Nikdy nevyhodí (⇒ ``None`` = nevíme), ⛔ výmaz neblokuje."""
    try:
        from models.donation import IDENTITY_ACTIVE, KIND_DATA, PKG_SENT

        # ⭐ SAVEPOINT: selhaný dotaz ⛔ nesmí otrávit transakci výmazu.
        async with db.begin_nested():
            idents = list((await db.execute(
                select(DonationIdentity.id, DonationIdentity.state).where(
                    DonationIdentity.user_id == uid))).all())
            aktivni = [i for i, st in idents if st == IDENTITY_ACTIVE]
            odeslano = 0
            if aktivni:
                odeslano = int((await db.execute(
                    select(func.count()).select_from(DonationPackage).where(
                        DonationPackage.user_id == uid, DonationPackage.kind == KIND_DATA,
                        DonationPackage.status == PKG_SENT,
                        DonationPackage.identity_id.in_(aktivni)))).scalar() or 0)
        if not idents:
            return {"had_donation": False, "donation_revoked": None,
                    "donation_sent_not_revoked": 0}
        return {"had_donation": True, "donation_revoked": not aktivni,
                "donation_sent_not_revoked": odeslano}
    except Exception as exc:  # noqa: BLE001 — nevíme ⇒ None, výmaz pokračuje
        logger.error("account.donation_state_unknown", user_id=uid, error=type(exc).__name__)
        return {"had_donation": None, "donation_revoked": None,
                "donation_sent_not_revoked": None}


def _rozeber_polozku_kose(nazev: str) -> Optional[tuple[int, datetime]]:
    m = _KOS_POLOZKA.match(nazev) or _KOS_ZNACKA.match(nazev)
    if not m:
        return None
    try:
        cas = datetime.strptime(m.group(2), "%Y%m%dT%H%M%S%f").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return int(m.group(1)), cas


def _zapis_znacku_odlozeno(uid: int) -> Optional[str]:
    """⭐ SO-NEW-03: zapíše do koše značku odloženého mazání. Vrací její cestu,
    None = zapsat nešlo (volající hlásí ERROR). Nikdy nevyhazuje."""
    try:
        os.makedirs(_trash_root(), exist_ok=True)
        razitko = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        cesta = os.path.join(_trash_root(), f"{int(uid)}-{razitko}{ODLOZENO_PRIPONA}")
        with open(cesta, "x", encoding="ascii"):
            pass
        return cesta
    except OSError:
        return None


async def uklid_kose(
    db: AsyncSession, *, min_stari: timedelta = KOS_MIN_STARI, ted: Optional[datetime] = None,
) -> dict:
    """Dočistí koš po dřívějších smazáních účtů, kde mazání souborů selhalo.
    Bezpečné opakovat. Maže jen položky účtů, které už v ``users`` nejsou
    a jsou starší než ``min_stari`` (V5-OPRAVY L2). Nic necommituje (jen čte).
    Vrací ``{"smazano", "zbylo", "ponechano_zivy_ucet", "ponechano_cerstve",
    "ponechano_nerozpoznane", "znacky_vyrizeno", "znacky_ponechano",
    "kos_neoveren"}``. (Volá týdenní úklid ``cleanup_all``.)

    ⭐ B8-SOUBORY: nečitelný kořen koše ⇒ ``kos_neoveren = 1`` + ERROR
    ``account.trash_unverifiable`` (dřív tichý návrat jako „prázdný koš");
    značka ``.odlozeno``, u níž nejde ověřit, zda soubory zmizely, zůstává.

    ⛔ Když se nepovede zjistit živé účty (DB), výjimka propadne a nesmaže
    se NIC (fail-closed pro mazání)."""
    koren = _trash_root()
    out = {
        "smazano": 0, "zbylo": 0, "ponechano_zivy_ucet": 0,
        "ponechano_cerstve": 0, "ponechano_nerozpoznane": 0,
        # ⭐ SO-NEW-03: značky odloženého mazání (`<uid>-<čas>.odlozeno`).
        "znacky_vyrizeno": 0, "znacky_ponechano": 0,
        # ⭐ B8-SOUBORY: 1 = kořen koše nešel ověřit/přečíst (≠ „koš je
        # prázdný"); dřív tichý `return`.
        "kos_neoveren": 0,
    }
    stav_kose = _stav_cesty(koren, adresar=True)
    if stav_kose == "ne":
        return out
    nazvy: list[str] = []
    if stav_kose == "ano":
        try:
            nazvy = sorted(os.listdir(koren))
        except OSError as e:
            stav_kose = "nevim"
            logger.error(
                "account.files_path_unverifiable",
                user_id=None, path=koren, error=type(e).__name__,
            )
    if stav_kose == "nevim":
        out["kos_neoveren"] = 1
        logger.error(
            "account.trash_unverifiable", path=koren, reason="stat_or_listdir_failed",
        )
        return out
    ted = ted or datetime.now(timezone.utc)
    polozky: list[tuple[str, int, datetime]] = []
    for nazev in nazvy:
        rozbor = _rozeber_polozku_kose(nazev)
        if rozbor is None:
            out["ponechano_nerozpoznane"] += 1
            continue
        polozky.append((nazev, rozbor[0], rozbor[1]))
    uids = {uid for _, uid, _ in polozky}
    zive: set[int] = set()
    if uids:
        zive = set((await db.execute(select(User.id).where(User.id.in_(uids)))).scalars().all())
    for nazev, uid, cas in polozky:
        cesta = os.path.join(koren, nazev)
        if ted - cas < min_stari:
            out["ponechano_cerstve"] += 1
            continue
        if uid in zive:
            # Koš ŽIVÉHO účtu: vrácení po neúspěšném smazání selhalo. ⛔ Nemazat
            # a ⛔ ani automaticky nevracet (mohl mezitím vzniknout nový adresář
            # — rozhodne člověk). Nahlas, ať to nezapadne.
            # ⭐ SO-NEW-03: totéž pro značku odloženého mazání — živý účet se
            # stejným uid (typicky po obnově starší zálohy DB) ⇒ ⛔ nesahat.
            out["ponechano_zivy_ucet"] += 1
            logger.error(
                "account.trash_of_live_account_kept",
                user_id=uid, trash_path=cesta, reason="restore_needed",
            )
            continue
        if nazev.endswith(ODLOZENO_PRIPONA):
            # ⭐ SO-NEW-03: soubory smazaného účtu leží pořád na PŮVODNÍM místě.
            # ⭐ B8-SOUBORY: „nevím, jestli tam ještě jsou" (stat selhal) ⇒
            # značku ⛔ NEMAZAT (dřív `lexists` = False ⇒ „vyřízeno").
            puvodni = _user_upload_dir(uid)
            if _stav_cesty(puvodni, adresar=False, user_id=uid) != "ne":
                s, z = _smaz_strom(puvodni)
                out["smazano"] += s
                out["zbylo"] += z
            if _stav_cesty(puvodni, adresar=False, user_id=uid) != "ne":
                out["znacky_ponechano"] += 1
                logger.error(
                    "account.files_cleanup_pending",
                    user_id=uid, path=puvodni, reason="deferred_marker_kept",
                )
                continue
            try:
                os.remove(cesta)
                out["znacky_vyrizeno"] += 1
            except FileNotFoundError:
                out["znacky_vyrizeno"] += 1
            except OSError:
                out["znacky_ponechano"] += 1
            continue
        s, z = _smaz_strom(cesta)
        out["smazano"] += s
        out["zbylo"] += z
    if out["zbylo"]:
        logger.error("account.files_cleanup_pending", files_pending=out["zbylo"])
    if out["ponechano_nerozpoznane"]:
        logger.error(
            "account.trash_unknown_entry_kept",
            count=out["ponechano_nerozpoznane"], reason="unknown_name",
        )
    return out


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------
class DataSubjectService:
    """Data-subject operace. ``db`` je request-scoped session (stejný vzor jako
    AuditService/ConsentService)."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.audit = AuditService(db)
        self.token_repo = RefreshTokenRepository(db)

    # ---- helpers ---------------------------------------------------------
    async def _count(self, entry: OwnedTable, uid: int) -> int:
        res = await self.db.execute(
            select(func.count()).select_from(entry.model).where(_condition(entry, uid))
        )
        return int(res.scalar_one())

    async def _stream_rows(self, entry: OwnedTable, uid: int) -> AsyncIterator[dict]:
        stmt = (
            select(entry.model)
            .where(_condition(entry, uid))
            .execution_options(yield_per=STREAM_BATCH)
        )
        result = await self.db.stream_scalars(stmt)
        async for obj in result:
            yield _serialize_row(obj)

    @staticmethod
    def _account_dict(user: User) -> dict:
        """Účtová sekce exportu — vlastní data uživatele BEZ hash hesla."""
        return {
            "id": user.id,
            "email": user.email,
            "username": user.username,
            "is_active": user.is_active,
            "is_admin": user.is_admin,
            "created_at": user.created_at,
            "updated_at": user.updated_at,
        }

    def _manifest(
        self, user: User, *, fmt: str, counts: dict, files: list[dict],
        files_unverifiable: Optional[list[dict]] = None,
    ) -> dict:
        neovereno = list(files_unverifiable or [])
        notes = (
            "Kompletní export dat uživatele (GDPR). Tabulky jsou v tables/*.json "
            "(ZIP) nebo pod klíčem 'tables' (JSON). Tajné sloupce (tokeny, "
            "šifrované cizí přihlašovací údaje, hash hesla) jsou redigované. "
            "Fotky jídel jsou přiloženy jen ve formátu ZIP (files/)."
        )
        if neovereno:
            # ⭐ U15 DK11: export NENÍ kompletní a říká to nahlas.
            notes += (
                f" POZOR: {len(neovereno)} složek nebo souborů se nepodařilo "
                "přečíst ani ověřit (files_unverifiable) — export souborů NENÍ "
                "kompletní. Kontaktujte prosím podporu."
            )
        return {
            "schema_version": EXPORT_SCHEMA_VERSION,
            "app_name": "GlucoBite",
            "app_version": APP_VERSION,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "user_id": user.id,
            "format": fmt,
            "tables": [
                {"key": e.key, "count": counts.get(e.key, 0)}
                for e in OWNED_TABLES
                if e.include_in_export
            ],
            "excluded_from_export": [
                {"key": e.key, "reason": e.note or "vyloučeno z exportu"}
                for e in OWNED_TABLES
                if not e.include_in_export
            ],
            "total_rows": sum(counts.values()),
            "files": files,
            "files_complete": not neovereno,
            "files_unverifiable": neovereno,
            "redacted_column_patterns": list(REDACT_PATTERNS),
            "notes": notes,
        }

    # ---- 1) EXPORT (ZIP) -------------------------------------------------
    async def export_all_zip(
        self, user: User, *, ip: Optional[str] = None, ua: Optional[str] = None
    ) -> tuple[str, str, dict]:
        """Sestaví kompletní export do dočasného ZIP souboru na disku (bounded
        paměť — řádky se streamují). Vrací (cesta_k_zip, filename, summary).
        Volající (router) soubor odstreamuje a smaže."""
        uid = user.id
        tmp = tempfile.NamedTemporaryFile(
            prefix=f"glucobite_export_{uid}_", suffix=".zip", delete=False
        )
        tmp_path = tmp.name
        tmp.close()

        counts: dict[str, int] = {}
        files_meta: list[dict] = []
        neovereno: list[dict] = []
        try:
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                # account.json
                zf.writestr(
                    "account.json",
                    json.dumps(
                        self._account_dict(user),
                        default=_json_default, ensure_ascii=False, indent=2,
                    ),
                )
                # tables/*.json (stream → bounded paměť i u velkého CGM)
                for entry in OWNED_TABLES:
                    if not entry.include_in_export:
                        continue
                    counts[entry.key] = await self._write_table_entry(zf, entry, uid)
                # files/ (fotky jídel)
                files_meta, neovereno = self._add_user_files_s_neoverenymi(zf, uid)
                # manifest.json (poslední — už zná počty i soubory)
                zf.writestr(
                    "manifest.json",
                    json.dumps(
                        self._manifest(
                            user, fmt="zip", counts=counts, files=files_meta,
                            files_unverifiable=neovereno,
                        ),
                        default=_json_default, ensure_ascii=False, indent=2,
                    ),
                )
        except Exception:
            # dočasný soubor po chybě uklidit
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            raise

        _zaloguj_neovereno(uid, neovereno, fmt="zip")
        await self._log_export(
            uid, fmt="zip", counts=counts, files=len(files_meta), ip=ip, ua=ua,
            files_unverifiable=len(neovereno),
        )
        filename = f"glucobite_data_{uid}_{datetime.now(timezone.utc).date()}.zip"
        return tmp_path, filename, {
            "counts": counts, "files": len(files_meta),
            "files_unverifiable": len(neovereno),
        }

    async def _write_table_entry(self, zf: zipfile.ZipFile, entry: OwnedTable, uid: int) -> int:
        """Zapíše jednu tabulku jako streamované JSON pole do ZIP entry. Vrací
        počet řádků."""
        count = 0
        with zf.open(f"tables/{entry.key}.json", "w") as fp:
            fp.write(b"[\n")
            async for row in self._stream_rows(entry, uid):
                prefix = b",\n" if count else b""
                fp.write(prefix + json.dumps(
                    row, default=_json_default, ensure_ascii=False
                ).encode("utf-8"))
                count += 1
            fp.write(b"\n]\n")
        return count

    def _add_user_files_s_neoverenymi(
        self, zf: zipfile.ZipFile, uid: int,
    ) -> tuple[list[dict], list[dict]]:
        """Přiloží soubory uživatele do ZIPu. REKURZIVNĚ: fotky jídel v kořeni
        + zdravotní dokumenty v medical_docs/ (relativní cesta se zachová
        i v ZIPu). Vrací ``(přiložené, neověřitelné)`` — ⭐ U15 DK11: soubor,
        který nejde přečíst, se ⛔ nevynechá potichu, ale je v ``neovereno``."""
        soubory, neovereno = _projdi_soubory_uzivatele(uid)
        out: list[dict] = []
        for fpath, rel in soubory:
            # D-02: soubory jsou na disku at-rest šifrované → do exportu
            # dáme DEŠIFROVANÝ (čitelný) obsah. Legacy nešifrované soubory
            # projdou beze změny (decrypt_bytes fallback). Fotky jsou malé;
            # dokumenty jsou omezené velikostí uploadu (router).
            try:
                with open(fpath, "rb") as fh:
                    obsah = fh.read()
            except FileNotFoundError:
                continue
            except OSError as e:
                neovereno.append({"path": f"files/{rel}", "error": type(e).__name__})
                continue
            data = decrypt_bytes(obsah)
            zf.writestr(f"files/{rel}", data)
            out.append({"path": f"files/{rel}", "bytes": len(data)})
        return out, neovereno

    # ---- 1) EXPORT (JSON) ------------------------------------------------
    async def export_all_json(
        self, user: User, *, ip: Optional[str] = None, ua: Optional[str] = None
    ) -> tuple[str, str, dict]:
        """Kompletní export jako jeden JSON dokument (bez binárních fotek —
        pro ně použij ZIP), sestavený do DOČASNÉHO SOUBORU na disku.

        2026-09-21 (backlog „JSON varianta exportu drží všechny řádky v
        paměti“): dřív se všechny řádky nasbíraly do jednoho dictu a ten se
        celý serializoval — u dlouhé CGM historie (100k+ řádků) to na
        1-worker backendu vzalo stovky MB. Teď se řádky streamují po
        ``STREAM_BATCH`` rovnou do souboru, stejně jako u ZIPu. Paměť je
        omezená velikostí jedné dávky, ne velikostí historie.

        Tvar dokumentu zůstává ``{"manifest", "account", "tables"}`` —
        manifest se zapisuje AŽ POSLEDNÍ (musí znát počty), pořadí klíčů je
        pro JSON čtenáře nepodstatné.

        Vrací (cesta_k_souboru, filename, summary). Volající (router) soubor
        odstreamuje a smaže — stejný protokol jako ``export_all_zip``.
        """
        uid = user.id
        # NamedTemporaryFile v binárním režimu (výchozí "w+b"); soubor se po
        # zápisu jen zavře (delete=False) — smaže ho router po odeslání.
        tmp = tempfile.NamedTemporaryFile(
            prefix=f"glucobite_export_{uid}_", suffix=".json", delete=False
        )
        tmp_path = tmp.name

        counts: dict[str, int] = {}
        files_meta: list[dict] = []
        try:
            with tmp as fp:
                fp.write(b"{\n")
                fp.write(b'"account": ')
                fp.write(json.dumps(
                    self._account_dict(user),
                    default=_json_default, ensure_ascii=False, indent=2,
                ).encode("utf-8"))
                fp.write(b',\n"tables": {\n')
                first_table = True
                for entry in OWNED_TABLES:
                    if not entry.include_in_export:
                        continue
                    if not first_table:
                        fp.write(b",\n")
                    first_table = False
                    fp.write(json.dumps(entry.key).encode("utf-8") + b": ")
                    counts[entry.key] = await self._write_table_rows(fp, entry, uid)
                fp.write(b"\n}")
                files_meta, neovereno = _list_user_files_s_neoverenymi(uid)
                fp.write(b',\n"manifest": ')
                fp.write(json.dumps(
                    self._manifest(
                        user, fmt="json", counts=counts, files=files_meta,
                        files_unverifiable=neovereno,
                    ),
                    default=_json_default, ensure_ascii=False, indent=2,
                ).encode("utf-8"))
                fp.write(b"\n}\n")
        except Exception:
            # dočasný soubor po chybě uklidit
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            raise

        _zaloguj_neovereno(uid, neovereno, fmt="json")
        await self._log_export(
            uid, fmt="json", counts=counts, files=len(files_meta), ip=ip, ua=ua,
            files_unverifiable=len(neovereno),
        )
        filename = f"glucobite_data_{uid}_{datetime.now(timezone.utc).date()}.json"
        return tmp_path, filename, {
            "counts": counts, "files": len(files_meta),
            "files_unverifiable": len(neovereno),
        }

    async def _write_table_rows(self, fp, entry: OwnedTable, uid: int) -> int:
        """Zapíše řádky jedné tabulky jako streamované JSON pole do otevřeného
        binárního souboru (bez hranatých závorek kolem celé tabulky v paměti).
        Vrací počet řádků."""
        count = 0
        fp.write(b"[")
        async for row in self._stream_rows(entry, uid):
            prefix = b",\n" if count else b"\n"
            fp.write(prefix + json.dumps(
                row, default=_json_default, ensure_ascii=False
            ).encode("utf-8"))
            count += 1
        fp.write(b"\n]" if count else b"]")
        return count

    async def _log_export(self, uid: int, *, fmt: str, counts: dict, files: int,
                          ip: Optional[str], ua: Optional[str],
                          files_unverifiable: int = 0) -> None:
        await self.audit.log(
            action="data.export",
            user_id=uid,
            entity_type="user",
            entity_id=uid,
            new_value={
                "format": fmt,
                "tables": counts,
                "total_rows": sum(counts.values()),
                "files": files,
                "files_unverifiable": files_unverifiable,
            },
            ip_address=ip,
            user_agent=ua,
        )
        await self.db.commit()
        logger.info("data.export", user_id=uid, format=fmt, total_rows=sum(counts.values()))

    # ---- 2) DEACTIVATE (měkká, vratná) -----------------------------------
    async def deactivate(
        self, user: User, *, ip: Optional[str] = None, ua: Optional[str] = None
    ) -> None:
        """Měkká deaktivace: is_active=False + revokace všech refresh tokenů.
        Vratné (admin/re-login flow může is_active vrátit). Zastaví budoucí
        sync i login (auth kontroluje is_active).

        SECOPS01 (vlna V5-B): serverový sběr Dexcom / Libre / wearables
        vybírá JEN aktivní účty (`tasks/dexcom_sync.py`, `tasks/libre_sync.py`,
        `tasks/wearables_sync.py`). ⭐ Připojení (šifrované údaje, `is_active`
        u připojení) se tu ZÁMĚRNĚ nemění ⇒ po znovuaktivaci účtu sběr sám
        naváže, nikdo nemusí znovu zadávat hesla."""
        uid = user.id
        await self.db.execute(update(User).where(User.id == uid).values(is_active=False))
        await self.token_repo.revoke_all_for_user(uid)
        await self.audit.log(
            action="account.deactivated",
            user_id=uid,
            entity_type="user",
            entity_id=uid,
            old_value={"is_active": True},
            new_value={"is_active": False},
            ip_address=ip,
            user_agent=ua,
        )
        await self.db.commit()
        logger.info("account.deactivated", user_id=uid)

    # ---- 2b) STEP-UP RE-AUTENTIZACE (AUD8-025) ---------------------------
    async def require_password_reauth(
        self,
        user: User,
        password: Optional[str],
        *,
        ip: Optional[str] = None,
        ua: Optional[str] = None,
    ) -> None:
        """Ověří AKTUÁLNÍ heslo uživatele před destruktivní operací.

        AUD8-025 (2026-07-31, P2): na nevratné smazání účtu stačil platný bearer
        token (TTL 60 min) + ``confirm: true``. Ukradený/odposlechnutý token tak
        umožnil trvale zlikvidovat všechna zdravotní data — bez jakéhokoli
        druhého faktoru a bez možnosti návratu. Znalost hesla je jediné, co
        útočník s ukradeným tokenem nemá.

        Chování:
          * heslo sedí → vrátí None a operace pokračuje,
          * chybí / nesedí → audit ``account.delete_denied`` (commitnutý, ať
            stopa přežije) a **401**. Zpráva je záměrně stejná pro obě varianty.

        bcrypt jede přes ``verify_password_async`` (AUD8-030 — mimo event loop).
        """
        from utils.security import verify_password_async

        ok = bool(password) and await verify_password_async(
            password, user.hashed_password
        )
        if ok:
            return
        await self.audit.log(
            action="account.delete_denied",
            user_id=user.id,
            entity_type="user",
            entity_id=user.id,
            new_value={"reason": "reauth_failed"},
            ip_address=ip,
            user_agent=ua,
        )
        await self.db.commit()
        logger.warning("account.delete_denied", user_id=user.id, reason="reauth_failed")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=AppError.INVALID_CREDENTIALS,
        )

    # ---- 3) HARD DELETE (nevratné, kaskáda) ------------------------------
    async def hard_delete(
        self, user: User, *, ip: Optional[str] = None, ua: Optional[str] = None
    ) -> dict:
        """Nevratné fyzické smazání VŠECH dat uživatele v JEDNÉ transakci.

        Pořadí:
          1. spočítat řádky (pro audit + odpověď),
          2. zapsat audit ``account.deleted`` PŘED mazáním (stopa),
          3. **tombstone do training_suppressions + výmaz de-id artefaktů**,
          4. soubory uživatele jen PŘESUNOUT do koše (SECOPS03),
          5. smazat všechny user-owned řádky přes registry (FK-bezpečné pořadí),
             5c. audit ruční glykémie ``glucose.manual_*`` tohoto uživatele (R8-D2),
          6. fyzicky smazat ``users`` řádek (audit_logs.user_id → SET NULL),
          7. commit (atomicky) — při selhání KDEKOLI v 5–7 rollback + soubory
             zpátky z koše (V5-OPRAVY L1),
          8. teprve teď smazat soubory; počítá se jen doložené smazání,
          9. řádek do deníku odvolání mimo DB (SECOPS06).

        Bezpečnost: operuje VÝHRADNĚ nad ``user.id`` — žádný cizí uživatel,
        žádný user_id z requestu. Potvrzení + re-autentizaci vynucuje router."""
        uid = user.id
        email = user.email
        username = user.username

        # 0) ⭐ K-F9-1 (25. 10. 2026): měl uživatel darování dat? Jen ZJISTIT
        #    a vrátit / zalogovat (⛔ výmaz neblokuje, chyba ⇒ None = nevíme).
        #    Appka se ptá PŘEDEM přes GET /donation/status a nabídne odvolání.
        darovani = await _stav_darovani_pred_vymazem(self.db, uid)

        # 1) počty PŘED smazáním (jen delete-enabled tabulky)
        counts: dict[str, int] = {}
        for entry in OWNED_TABLES:
            if not entry.include_in_hard_delete:
                continue
            counts[entry.key] = await self._count(entry, uid)

        # 2) audit PŘED smazáním. Identifikátory jen jako SHA-256 (po smazání
        #    users řádku se user_id na audit řádcích vynuluje SET NULL, ale
        #    numerické user_id + počty zůstanou v new_value = forenzní stopa).
        await self.audit.log(
            action="account.deleted",
            user_id=uid,
            entity_type="user",
            entity_id=uid,
            old_value={
                "email_sha256": _sha256(email),
                "username_sha256": _sha256(username),
            },
            new_value={
                "user_id": uid,
                "deleted_counts": counts,
                "total_rows": sum(counts.values()),
            },
            ip_address=ip,
            user_agent=ua,
        )

        # 3) TOMBSTONE (2026-08-28). Smazání účtu je SILNĚJŠÍ projev vůle než
        #    odvolání souhlasu s trénováním — a přesto tuhle záruku mělo jen
        #    ConsentService.revoke(). Bez tombstonu platilo: smažu účet → obnovím
        #    JAKOUKOLI zálohu → uživatel je zpátky VČETNĚ 'granted' souhlasu a nic
        #    ho nedrží mimo de-identifikovaný dataset (build_deid_dataset čte
        #    active_suppressed_subject_ids jako druhou bránu).
        #    Pseudonym se počítá z user_id, takže MUSÍ vzniknout PŘED smazáním
        #    users řádku. Zápisy necommitují — commit je až v kroku 7 (atomicky).
        subject_id = pseudonymous_subject_id(uid)
        await suppress_subject(self.db, subject_id, reason="account_deleted")
        artifacts_purged = await purge_artifacts_for_subject(self.db, subject_id)

        # 4) soubory jen do koše (SECOPS03) — smažou se až po commitu.
        kos: Optional[str] = None
        mazat_po_commitu: Optional[str] = None
        try:
            kos = _presun_do_kose(uid)
        except OSError as e:
            # Přesun nejde (jiný disk, práva) ⇒ nic nepřesouvat a smazat až
            # po commitu přímo z místa. ⛔ Nikdy mazat PŘED commitem.
            logger.warning(
                "account.delete_files_move_failed", user_id=uid, error=type(e).__name__,
            )
            mazat_po_commitu = _user_upload_dir(uid)

        # ⭐ V5-OPRAVY L1 (V5-REVIZE): `try` obaluje VŠECHNY kroky po přesunu
        #    do koše (5, 6 i 7). Dřív hlídal jen commit ⇒ výjimka v DELETE
        #    (FK nové tabulky, deadlock, výpadek spojení) propadla, transakce se
        #    vrátila a účet žil dál — ale fotky a dokumenty zůstaly v koši
        #    a týdenní úklid by je nevratně smazal (DK11).
        try:
            # 5) řádky přes registry, ve FK-bezpečném pořadí (děti → rodiče)
            for entry in OWNED_TABLES:
                if not entry.include_in_hard_delete:
                    continue
                await self.db.execute(delete(entry.model).where(_condition(entry, uid)))

            # 5b) ⭐ R2-5 (29. 10. 2026): pozvánky domácnosti — tabulka bez
            #     user_id (mimo registr), ale s odkazy na účet a poznámkou
            #     správce ⇒ vynulovat / zrušit (⛔ mazat — seznam správce
            #     zůstane pravdivý). Ve stejné transakci jako výmaz.
            from services.household_invite_service import anonymizuj_po_vymazu_uctu
            pozvanky = await anonymizuj_po_vymazu_uctu(self.db, uid)
            if any(pozvanky.values()):
                logger.info("account.delete_household_invites_anonymized",
                            user_id=uid, **pozvanky)

            # 5c) ⭐ R8-D2 (majitel 6. 11. 2026 „Mazat se smazáním účtu“):
            #     auditní záznamy RUČNÍ glykémie (B11) nesou hodnotu + čas
            #     glykémie, IP a user-agent ⇒ se smazáním účtu se MAŽOU.
            #     Jen tyto dvě akce a jen tohoto uživatele — ostatní audit
            #     (přihlášení, souhlasy, `account.deleted` …) zůstává jako
            #     dřív (SET NULL). Ve stejné transakci jako výmaz.
            smazano_audit_rucni = (await self.db.execute(
                delete(AuditLog).where(
                    AuditLog.user_id == uid,
                    AuditLog.action.in_(AUDIT_AKCE_MAZANE_SE_SMAZANIM_UCTU),
                )
            )).rowcount or 0
            if smazano_audit_rucni:
                logger.info("account.delete_manual_glucose_audit_removed",
                            user_id=uid, rows=smazano_audit_rucni)

            # 6) users řádek fyzicky (poslední). password_reset_tokens (FK bez
            #    ON DELETE) už jsou pryč z kroku 5, takže DELETE users nic
            #    neblokuje.
            await self.db.execute(delete(User).where(User.id == uid))

            # 7) atomicky.
            await self.db.commit()
        except BaseException as e:
            # Selhání kdekoli v 5–7 ⇒ účet zůstal ⇒ soubory zpátky na místo
            # (nejdřív soubory — i kdyby rollback sám selhal), pak rollback DB.
            # Nevratitelné vrácení hlásí `_vrat_z_kose` vlastním ERRORem.
            if kos is not None:
                _vrat_z_kose(uid, kos)
            logger.error(
                "account.delete_failed_rolled_back",
                user_id=uid, error=type(e).__name__,
                reason="files_restored" if kos is not None else "no_files_moved",
            )
            try:
                await self.db.rollback()
            except Exception as re:  # noqa: BLE001 — původní výjimka má přednost
                logger.error(
                    "account.delete_rollback_failed",
                    user_id=uid, error=type(re).__name__,
                )
            raise

        # 8) teprve po commitu soubory. Hlásí se jen DOLOŽENĚ smazané;
        #    zbytek zůstane v koši a řekne se to nahlas (DK11).
        files_deleted, files_pending = _smaz_strom(kos or mazat_po_commitu or "")
        if files_pending:
            logger.error(
                "account.files_cleanup_pending",
                user_id=uid, files_pending=files_pending,
            )
        # ⭐⭐ SO-NEW-03: soubory zůstaly MIMO koš (přesun i smazání selhaly) ⇒
        # nejdřív znovu zkusit přesun (porucha mohla pominout); nejde-li ani
        # to, trvalá značka v koši, ať je týdenní úklid najde. Když nejde
        # zapsat ani značka ⇒ aspoň nahlas (ERROR s cestou).
        files_cleanup_scheduled = None
        if files_pending and kos is None and mazat_po_commitu:
            try:
                if _presun_do_kose(uid) is not None:
                    files_cleanup_scheduled = "moved_to_trash"
            except OSError:
                pass
            if files_cleanup_scheduled is None:
                if _zapis_znacku_odlozeno(uid) is not None:
                    files_cleanup_scheduled = "deferred_marker"
                else:
                    files_cleanup_scheduled = "unscheduled"
                    logger.error(
                        "account.files_cleanup_unscheduled",
                        user_id=uid, path=mazat_po_commitu,
                        files_pending=files_pending,
                    )

        # 8b) ⭐ F9: odchozí složka darování (<outbox>/<uid>/) — až po commitu.
        #     Co smazat nejde, se řekne nahlas (DK11), ⛔ neshodí výmaz.
        donation_deleted, donation_pending = _smaz_odchozi_darovani(uid)

        # 9) deník odvolání mimo DB (SECOPS06 / Q23 A) — až po commitu, jinak
        #    by přehrání po obnově zablokovalo účet, který se nesmazal.
        zapis_udalost(pseudonymous_subject_id(uid), DUVOD_SMAZANI_UCTU)

        if darovani.get("had_donation"):
            # ⭐ K-F9-1: nahlas, když dárce maže účet bez odvolání (jen počty).
            logger.warning(
                "account.deleted_with_donation",
                user_id=uid,
                donation_revoked=darovani.get("donation_revoked"),
                donation_sent_not_revoked=darovani.get("donation_sent_not_revoked"),
            )
        logger.info(
            "account.deleted",
            user_id=uid,
            total_rows=sum(counts.values()),
            files_deleted=files_deleted,
            files_pending=files_pending,
            artifacts_purged=artifacts_purged,
        )
        return {
            "deleted": counts,
            "files_deleted": files_deleted,
            # SECOPS03: soubory, které smazat nešlo (zůstaly v koši k dočištění).
            "files_cleanup_pending": files_pending,
            # ⭐ SO-NEW-03: jak je naplánované dočištění souborů mimo koš
            # (None = nebylo potřeba; "moved_to_trash" | "deferred_marker" |
            # "unscheduled").
            "files_cleanup_scheduled": files_cleanup_scheduled,
            "training_suppressed": True,
            "artifacts_purged": artifacts_purged,
            # F9: soubory odchozí složky darování (smazáno / zbylo).
            "donation_files_deleted": donation_deleted,
            "donation_files_pending": donation_pending,
            # ⭐ K-F9-1 (aditivní): darování před výmazem (None = nevíme).
            **darovani,
        }


# ---------------------------------------------------------------------------
# Introspekce registru (pro logy / testy / doc) — bez DB.
# ---------------------------------------------------------------------------
def registry_summary() -> list[dict]:
    return [
        {
            "key": t.key,
            "table": t.model.__tablename__,
            "scope": t.scope,
            "export": t.include_in_export,
            "hard_delete": t.include_in_hard_delete,
        }
        for t in OWNED_TABLES
    ]

# Re-export all models so Alembic autogenerate picks them up via target_metadata
from models.audit_log import AuditLog
from models.base import Base
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.password_reset_token import PasswordResetToken
from models.meal import Meal
from models.meal_alias import MealAlias
from models.meal_category import MealCategory
from models.meal_event import MealEvent
from models.refresh_token import RefreshToken
from models.user import User
from models.garmin_connection import GarminConnection
from models.garmin_daily_data import GarminDailyData
from models.health_connect_daily import HealthConnectDaily
from models.health_connect_hr_reading import HealthConnectHRReading
from models.garmin_realtime_reading import GarminRealtimeReading
from models.iob_timeline import IOBTimeline
from models.meal_response import MealResponse
from models.missed_bolus_event import MissedBolusEvent
from models.isf_estimate import ISFEstimate
from models.report_snapshot import ReportSnapshot  # M320 (Uloha 5.2)
from models.report_token import ReportToken
from models.rescue_event import RescueEvent
from models.rescue_item import UserRescueItem  # 0071 — katalog „čím léčím hypo"
from models.user_profile import UserProfile
from models.insulin_pen_subtype import InsulinPenSubtype  # M236b
from models.health_readings import Hba1cReading, WeightReading  # historical HbA1c + weight
from models.user_supplies import UserSupply  # hlídání zásob (insulin + senzory)
from models.consent_version import ConsentVersion  # D-01 consent foundation
from models.user_consent import UserConsent  # D-01 consent foundation
from models.lab_result import LabResult  # karta pacienta (Fáze B) — lab hodnoty
from models.medical_document import MedicalDocument  # karta pacienta (Fáze B) — dokumenty
from models.training_suppression import TrainingSuppression  # K7 — tombstone (odvolání model_training)
from models.dataset_artifact import DatasetArtifact  # K7 — registr persistovaných de-id kopií
from models.oura_token import OuraToken  # Oura Ring — OAuth token
from models.oura_heartrate import OuraHeartrate  # Oura Ring — HR 5min řady
from models.oura_daily_readiness import OuraDailyReadiness  # Oura Ring — denní readiness
from models.oura_daily_sleep import OuraDailySleep  # Oura Ring — denní spánek
from models.study_invite import StudyInvite  # studijní režim — invite-only kódy
from models.household_invite import HouseholdInvite  # VV-R1 B — pozvánky domácnosti
from models.user_pen_config import UserPenConfig  # M3-003 Vlna D — záloha konfigurace per
from models.notification_log import NotificationLog  # N5 — log vyvolaných notifikací
from models.garmin_ciq_agg_state import GarminCiqAggState  # AUD8-028 — watermark agregace
from models.sensor_session import SensorSession  # životnost CGM senzoru (kolik dní zbývá)
from models.app_event_log import AppEventLog  # F4 — catch-all log chování appky
from models.app_error_log import AppErrorLog  # 0065 — diagnostická telemetrie chyb
from models.oauth_state import OAuthState  # 0074 — CSRF state pro OAuth2 (Oura)
from models.device_token import DeviceToken  # 0075 B1 — evidence + revokace device tokenů
from models.garmin_pair_code import GarminPairCode  # 0075 — párovací kódy hodinek
from models.garmin_ciq_sample import GarminCiqSample  # 0075 — dávkový ingest widgetu v2
from models.garmin_activity import GarminActivity  # 0076 — dokončené aktivity z hodinek
from models.device_monitor_heartbeat import (  # 0079 — provozní tep telefonu
    DeviceMonitorHeartbeat,
)
from models.user_data_source import UserDataSource  # 0081 — záměr u wearable zdrojů
# MIG01 (V5-C, audit 2026-09-23): tyhle modely tu chyběly ⇒ `Base.metadata`
# (Alembic autogenerate / porovnání) je neznal — autogenerate by jejich
# tabulky navrhl SMAZAT a FK `insulin_doses.bolus_suggestion_id` nešel
# vyřešit (`NoReferencedTableError` v `sorted_tables`). Import = registrace.
# Hlídá `tests/test_provoz_backend_2026_09_2x.py::test_mig01_*`.
from models.blood_pressure import BloodPressureReading  # krevní tlak
from models.bolus_suggestion import BolusSuggestion  # návrhy dávky (FK z insulin_doses)
from models.dexcom_connection import DexcomConnection  # Dexcom Share připojení
from models.libre_connection import LibreConnection  # LibreLinkUp připojení
from models.meal_protocol import MealProtocol  # protokoly jídla (historie návrhu)
from models.model_shadow_prediction import ModelAShadowPrediction  # stínové predikce modelu A
from models.public_food import PublicFood  # veřejná databáze potravin
from models.user_app_settings import UserAppSettings  # nastavení appky (záloha)
from models.supply_operation_receipt import (  # 0092 — účtenky zásob (V4-8)
    SupplyOperationReceipt,
)
from models.iob_parametry import (  # 0101 — B7 parametry aktivního inzulinu
    IobNabehOdhad,  # 0102 — B30.2 f1 odhad náběhu (nanečisto)
    IobParameterSet,
    UserIobSetting,
)
# ⭐ K9 (F9, migrace 0104): historie parametrů profilu. Import zároveň
# REGISTRUJE háček `before_flush` (zachytávač změn ICR/ISF/cílů).
from models.user_profile_history import UserProfileHistory
from models.donation import (  # F9 (migrace 0105) — darování dat
    DonationIdentity,
    DonationPackage,
    DonationSettings,
)

__all__ = [
    "Base",
    "User",
    "RefreshToken",
    "MealCategory",
    "Meal",
    "MealAlias",
    "MealEvent",
    "AuditLog",
    "GlucoseReading",
    "InsulinDose",
    "PasswordResetToken",
    "GarminConnection",
    "GarminDailyData",
    "HealthConnectDaily",
    "HealthConnectHRReading",
    "GarminRealtimeReading",
    "IOBTimeline",
    "MealResponse",
    "MissedBolusEvent",
    "ISFEstimate",
    "ReportSnapshot",  # M320 (Uloha 5.2)
    "ReportToken",
    "RescueEvent",
    "UserRescueItem",  # 0071 — katalog „čím léčím hypoglykémii"
    "UserProfile",
    "InsulinPenSubtype",  # M236b
    "Hba1cReading",  # historical HbA1c
    "WeightReading",  # historical weight
    "UserSupply",  # hlídání zásob (insulin + senzory)
    "ConsentVersion",  # D-01 consent foundation
    "UserConsent",  # D-01 consent foundation
    "LabResult",  # karta pacienta (Fáze B) — lab hodnoty
    "MedicalDocument",  # karta pacienta (Fáze B) — dokumenty
    "TrainingSuppression",  # K7 — tombstone (odvolání model_training)
    "DatasetArtifact",  # K7 — registr persistovaných de-id kopií
    # AUD8-037 (2026-08-04): Oura modely byly importované, ale CHYBĚLY v
    # `__all__` → ruff je hlásil jako nepoužité (F401) a `ruff --fix` by je
    # SMAZAL. Import je přitom nutný kvůli registraci do `Base.metadata`
    # (Alembic autogenerate + resolution FK), ne kvůli jménu. Doplněno do
    # `__all__`, aby seznam odpovídal importům a linter na ně nesahal.
    "OuraToken",  # Oura Ring — OAuth token
    "OuraHeartrate",  # Oura Ring — HR 5min řady
    "OuraDailyReadiness",  # Oura Ring — denní readiness
    "OuraDailySleep",  # Oura Ring — denní spánek
    "StudyInvite",  # studijní režim — invite-only kódy
    "HouseholdInvite",  # VV-R1 B — pozvánky domácnosti
    "UserPenConfig",  # M3-003 Vlna D — serverová záloha konfigurace per
    "NotificationLog",  # N5 — log vyvolaných notifikací (vč. textu, 0063)
    "GarminCiqAggState",  # AUD8-028 — watermark inkrementální CIQ agregace
    "SensorSession",  # životnost CGM senzoru — serverová záloha sessions
    "AppEventLog",  # F4 — catch-all log chování appky
    "AppErrorLog",  # 0065 — diagnostická telemetrie chyb (opt-in)
    "OAuthState",  # 0074 — krátkodobý CSRF state OAuth2 flow (přežije restart)
    "DeviceToken",  # 0075 B1 — evidence vydaných device tokenů (jde je odvolat)
    "GarminPairCode",  # 0075 — jednorázové párovací kódy appka → hodinky
    "GarminCiqSample",  # 0075 — per-metriku vzorky z widgetu v2 (idempotentní)
    "GarminActivity",  # 0076 — intervaly dokončených aktivit (sport ↔ glykémie)
    "DeviceMonitorHeartbeat",  # 0079 — provozní tep telefonu (per-pacientský dohled)
    "UserDataSource",  # 0081 — záměr uživatele u wearable zdrojů (use/dont_use/pause)
    "SupplyOperationReceipt",  # 0092 — účtenky odečtu/doplnění zásob (V4-8)
    # MIG01 (V5-C): doplněné registrace (viz import výš)
    "BloodPressureReading",
    "BolusSuggestion",
    "DexcomConnection",
    "LibreConnection",
    "MealProtocol",
    "ModelAShadowPrediction",
    "PublicFood",
    "UserAppSettings",
    "IobParameterSet",  # 0101 — B7 šablona výchozích parametrů IOB
    "UserIobSetting",  # 0101 — B7 parametry IOB uživatele (s historií)
    "IobNabehOdhad",  # 0102 — B30.2 f1 odhad náběhu z vlastních dat (nanečisto)
    "UserProfileHistory",  # 0104 — K9 historie parametrů profilu (append-only)
    "DonationIdentity",  # 0105 — F9 identita dárce (tajný HMAC klíč + posun)
    "DonationSettings",  # 0105 — F9 nastavení darování
    "DonationPackage",  # 0105 — F9 log balíčků
]

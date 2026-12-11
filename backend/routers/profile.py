"""
M213: Pacientský profil — fyzické údaje, lab HbA1c.
GET  /api/v1/profile   → aktuální profil (null pokud dosud nevyplněn)
PUT  /api/v1/profile   → upsert / partial update profilu

M217: insulin_type odebrán — IOB detekuje typ inzulínu z insulin_doses.insulin_name.
M236b: rapid_insulin_subtype odstraněn z profilu → per-pero mapování v insulin_pen_subtypes.
       Správa přes GET/PUT/DELETE /api/v1/pens/subtypes (routers/pens.py).
"""
from datetime import date, datetime, timezone
from typing import Literal, Optional
from zoneinfo import ZoneInfo  # P-04: validace IANA timezone na zápisu

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, Field, field_validator

# NaN/Infinity guard (2026-08-28) — viz schemas/base.py
from schemas.base import FiniteFloatModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from database import get_db
from models.user_profile import UserProfile
from routers.auth import get_current_user
from services import cgm_source_priority
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["profile"])


class ProfileResponse(BaseModel):
    user_id: int
    weight_kg: Optional[float] = None
    height_cm: Optional[float] = None
    birth_date: Optional[date] = None
    diabetes_onset_date: Optional[date] = None
    target_low: Optional[float] = None
    target_high: Optional[float] = None
    target_postmeal: Optional[float] = None  # M310c / B1: korekční cíl
    icr: Optional[float] = None  # M281
    isf_manual: Optional[float] = None  # M311a
    lab_hba1c: Optional[float] = None
    lab_hba1c_date: Optional[date] = None
    eating_window_start: Optional[float] = None
    eating_window_end: Optional[float] = None
    data_source_preferences: Optional[dict] = None  # M293
    # Sprint 14 FIX-2: user-configurable "high" threshold for post-meal monitor
    post_meal_threshold: Optional[float] = None
    # Termín příští kontroly u lékaře (aware datetime, ISO 8601 s offsetem).
    next_appointment_at: Optional[AwareDatetime] = None
    # P-04: per-user IANA timezone (mobil ji plní z OS). NULL = server počítá
    # v Europe/Prague (fallback) — chování současného uživatele beze změny.
    timezone: Optional[str] = None
    # P-05: per-user jazyk ("cs"/"en"). NULL = server řeší jazyk z Accept-Language
    # a nakonec čeština (utils.i18n) — chování současného uživatele beze změny.
    locale: Optional[str] = None
    # U4/D1: účet/identita (jméno, příjmení, adresa). Edituje account obrazovka.
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    address: Optional[str] = None
    # D2: per-user strop sacharidů na jídlo (default 500 g). Edituje klinický profil.
    carbs_max_g: Optional[int] = None
    # ⭐ F9-M (25. 10. 2026): dobrovolné, NULL = neuvedeno. Čte je jen darování
    # dat (⛔ výpočet dávky, IOB, alarmy).
    sex: Optional[str] = None
    pregnancy_status: Optional[str] = None
    updated_at: Optional[datetime] = None


class ProfileUpdateRequest(FiniteFloatModel):
    weight_kg: Optional[float] = Field(None, ge=20.0, le=300.0)
    height_cm: Optional[float] = Field(None, ge=50.0, le=250.0)
    birth_date: Optional[date] = None
    diabetes_onset_date: Optional[date] = None
    target_low: Optional[float] = Field(None, ge=2.0, le=5.0)
    target_high: Optional[float] = Field(None, ge=5.5, le=20.0)
    target_postmeal: Optional[float] = Field(None, ge=3.5, le=15.0)  # B1: korekční cíl
    icr: Optional[float] = Field(None, ge=0.1, le=50.0)  # M281
    isf_manual: Optional[float] = Field(None, ge=0.5, le=10.0)  # M311a
    lab_hba1c: Optional[float] = Field(None, ge=3.0, le=20.0)
    lab_hba1c_date: Optional[date] = None
    eating_window_start: Optional[float] = Field(None, ge=0, le=24)
    eating_window_end: Optional[float] = Field(None, ge=0, le=24)
    data_source_preferences: Optional[dict] = None  # M293
    # Sprint 14 FIX-2: clamped to sensible range — 5.0 is already borderline
    # in-range on most targets; 15.0 is an absurdly permissive upper bound.
    post_meal_threshold: Optional[float] = Field(None, ge=5.0, le=15.0)
    # Termín příští kontroly u lékaře. Aware datetime (ISO 8601 s offsetem/Z).
    # Budoucí datum → ZÁMĚRNĚ mimo `must_be_in_past` validátor níže. Explicitní
    # null vyčistí termín (partial-update: exclude_unset ponechá jen poslaná pole).
    next_appointment_at: Optional[AwareDatetime] = None
    # P-04: per-user IANA timezone (např. "Europe/Prague"). Mobil posílá OS
    # zónu zařízení; explicitní null vyčistí → server fallback Europe/Prague.
    timezone: Optional[str] = Field(None, max_length=64)
    # P-05: per-user jazyk ("cs"/"en"). Mobil posílá jazyk UI; explicitní null
    # (nebo nepodporovaná hodnota — viz validator) vyčistí → server fallback
    # Accept-Language → čeština.
    locale: Optional[str] = Field(None, max_length=10)
    # U4/D1: účet/identita. Prázdný řetězec normalizujeme na None (vyčištění) —
    # viz validator níže. max_length chrání DB sloupce (100/100/255).
    first_name: Optional[str] = Field(None, max_length=100)
    last_name: Optional[str] = Field(None, max_length=100)
    address: Optional[str] = Field(None, max_length=255)
    # D2: per-user strop sacharidů na jídlo. Rozumné meze (50–2000 g); default
    # 500 g drží model/DB (server_default). Nad tuto hodnotu appka odmítne jídlo.
    carbs_max_g: Optional[int] = Field(None, ge=50, le=2000)
    # ⭐ F9-M (25. 10. 2026): explicitní null = vymazat (neuvedeno).
    sex: Optional[Literal["female", "male", "other", "undisclosed"]] = None
    pregnancy_status: Optional[Literal["pregnant", "not_pregnant", "undisclosed"]] = None

    @field_validator("first_name", "last_name", "address", mode="before")
    @classmethod
    def blank_to_none(cls, v):
        """Prázdný / whitespace řetězec z UI = vyčištění pole (→ NULL)."""
        if v is None:
            return None
        if isinstance(v, str):
            v = v.strip()
            return v or None
        return v

    @field_validator("birth_date", "diabetes_onset_date", "lab_hba1c_date", mode="before")
    @classmethod
    def must_be_in_past(cls, v):
        if v is not None:
            d = v if isinstance(v, date) else date.fromisoformat(str(v))
            if d >= date.today():  # noqa: DTZ011  # validace „datum musí být v minulosti" nad zónou serveru; UTC je za Prahou pozadu, takže posun nemůže povolit budoucí datum
                raise ValueError("Datum musí být v minulosti")
        return v

    @field_validator("timezone")
    @classmethod
    def timezone_must_be_iana(cls, v):
        """P-04: timezone musí být validní IANA název (zoneinfo/tzdata).
        Prázdný/whitespace řetězec normalizujeme na None (= vyčištění →
        fallback Europe/Prague). Nevalidní název → 422: čtení má sice safe
        fallback (safe_zoneinfo), ale odpad v DB nechceme hromadit."""
        if v is None:
            return None
        v = v.strip()
        if not v:
            return None
        try:
            ZoneInfo(v)
        except Exception as e:
            raise ValueError(f"Nevalidní IANA timezone: {v!r}") from e
        return v

    @field_validator("locale")
    @classmethod
    def locale_must_be_supported(cls, v):
        """P-05: povolujeme jen podporované jazyky (cs/en — shodně s
        utils.i18n.SUPPORTED_LOCALES). Prázdný/whitespace nebo nepodporovaná
        hodnota → None (server pak řeší jazyk z Accept-Language, nakonec cs).
        Záměrně NEvyhazujeme 422 — mobil může poslat OS jazyk (klidně 'de'/'sk');
        ten jen zahodíme na None místo tvrdého odmítnutí requestu.
        ⭐ RUN8 B1 (5. 11. 2026): „sk“ ⇒ „cs“ (server slovensky neumí,
        majitel „B1 a“) — sdílený pomocník ``utils.i18n.jazyk_profilu``."""
        from utils.i18n import jazyk_profilu
        return jazyk_profilu(v)


#: ⭐ V2c-B / K5-2: volba „nechat" u dialogu ruční × vypočtený ISF (> 25 %).
#: Mobil uloží dvojici {"rucni": X, "vypocteny": Y}; `null` = zapomenout.
#: Stejný klíč čte `bolus_calculator_service.ISF_NECHAT_PREF_KEY`.
ISF_NECHAT_PREF_KEY = "isf_nesouhlas_nechat"


def _isf_nechat_payload(value):
    """Validace volby „nechat" (K5-2): obě čísla konečná 0,5–10 (rozsah ISF).

    Vrací (ok, hodnota): None = smazat klíč; nesmysl ⇒ (False, None) —
    zahodí se a předchozí volba zůstane."""
    if value is None:
        return True, None
    if not isinstance(value, dict):
        return False, None
    out = {}
    for k in ("rucni", "vypocteny"):
        try:
            x = float(value.get(k))
        except (TypeError, ValueError):
            return False, None
        if not (0.5 <= x <= 10.0):   # zahrnuje i NaN / inf
            return False, None
        out[k] = round(x, 2)
    return True, out


def _merge_data_source_preferences(existing, incoming) -> Optional[dict]:
    """Mělký merge ``data_source_preferences`` (viz komentář v `update_profile`).

    * ``incoming is None``  → vyčištění celé mapy (``None``),
    * jinak                 → kopie ``existing`` s přepsanými klíči z ``incoming``.

    Podklíč ``"cgm"`` navíc projde validací
    (:func:`services.cgm_source_priority.normalize_preference_payload`); nesmysl
    se ZAHODÍ a předchozí volba zůstane — rozbitá preference nesmí změnit, která
    hodnota vstupuje do kalkulačky.
    """
    if incoming is None:
        return None
    base = dict(existing) if isinstance(existing, dict) else {}
    for key, value in incoming.items():
        if key == cgm_source_priority.PREF_KEY:
            normalized = cgm_source_priority.normalize_preference_payload(value)
            if normalized is None:
                logger.warning("profile.cgm_preference_rejected", payload=repr(value)[:200])
                continue
            base[key] = normalized
        elif key == ISF_NECHAT_PREF_KEY:
            ok, normalized = _isf_nechat_payload(value)
            if not ok:
                logger.warning("profile.isf_nechat_rejected", payload=repr(value)[:200])
                continue
            if normalized is None:
                base.pop(key, None)
            else:
                base[key] = normalized
        else:
            base[key] = value
    return base


def _to_response(profile: UserProfile) -> ProfileResponse:
    return ProfileResponse(
        user_id=profile.user_id,
        weight_kg=profile.weight_kg,
        height_cm=profile.height_cm,
        birth_date=profile.birth_date,
        diabetes_onset_date=profile.diabetes_onset_date,
        target_low=profile.target_low,
        target_high=profile.target_high,
        target_postmeal=profile.target_postmeal,
        icr=profile.icr,
        isf_manual=profile.isf_manual,
        lab_hba1c=profile.lab_hba1c,
        lab_hba1c_date=profile.lab_hba1c_date,
        eating_window_start=profile.eating_window_start,
        eating_window_end=profile.eating_window_end,
        data_source_preferences=profile.data_source_preferences,
        post_meal_threshold=profile.post_meal_threshold,
        next_appointment_at=profile.next_appointment_at,
        timezone=profile.timezone,  # P-04
        locale=profile.locale,  # P-05
        first_name=profile.first_name,  # U4/D1
        last_name=profile.last_name,  # U4/D1
        address=profile.address,  # U4/D1
        carbs_max_g=profile.carbs_max_g,  # D2
        sex=profile.sex,  # F9-M
        pregnancy_status=profile.pregnancy_status,  # F9-M
        updated_at=profile.updated_at,
    )


@router.get("/profile", response_model=Optional[ProfileResponse])
async def get_profile(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """GET /api/v1/profile — Returns current user profile or null if not yet filled."""
    result = await db.execute(
        select(UserProfile).where(UserProfile.user_id == current_user.id)
    )
    profile = result.scalar_one_or_none()
    return _to_response(profile) if profile is not None else None


@router.put("/profile", response_model=ProfileResponse)
async def update_profile(
    body: ProfileUpdateRequest,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """PUT /api/v1/profile — Upsert / partial update. Only provided fields are updated."""
    db.info["profile_history_source"] = "api_profile"  # K9: jen štítek zdroje historie
    result = await db.execute(
        select(UserProfile).where(UserProfile.user_id == current_user.id)
    )
    profile = result.scalar_one_or_none()

    if profile is None:
        profile = UserProfile(user_id=current_user.id)
        db.add(profile)

    update_data = body.model_dump(exclude_unset=True)

    # 2026-08-25: `data_source_preferences` je SDÍLENÁ mapa dvou nezávislých
    # věcí — plochých wearable klíčů (steps/hr/sleep… píše je
    # `data_source_priority_section.dart`) a podklíče "cgm" (priorita CGM zdroje,
    # píše ho `cgm_source_priority_section.dart`). Dřívější `setattr` mapu CELOU
    # PŘEPSAL, takže ten, kdo uložil jako druhý, tiše smazal volbu toho prvního.
    # Proto MĚLKÝ MERGE: přijatý payload jen doplní/přepíše své klíče.
    # Explicitní `null` v payloadu = vyčištění celé mapy (zachováno).
    if "data_source_preferences" in update_data:
        merged = _merge_data_source_preferences(
            profile.data_source_preferences,
            update_data.pop("data_source_preferences"),
        )
        profile.data_source_preferences = merged
        # JSONB in-place změna: SQLAlchemy mutaci dictu sama nedetekuje.
        flag_modified(profile, "data_source_preferences")

    for field, value in update_data.items():
        setattr(profile, field, value)
    profile.updated_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(profile)
    logger.info("profile.updated", user_id=current_user.id, fields=list(update_data.keys()))
    return _to_response(profile)

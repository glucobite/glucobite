from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional, get_args

from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator

from schemas.base import FiniteFloatModel

# ⭐ PA-P1 (O138 B): RejectedItem + kódy odmítnutí po položkách žijí ve
# společném modulu (glykémie i inzulin). Re-export kvůli starým importům.
from schemas.batch_polozky import (  # noqa: F401
    REJECT_CODE_FUTURE_TIMESTAMP,
    REJECT_CODE_INVALID_ITEM,
    REJECT_CODE_OUT_OF_RANGE,
    VALIDACNI_KODY,
    CasZBudoucnostiError,
    RejectedItem,
)

# AUDIT-FIX 2026-06 v2: source byl volny text → validace na realne pouzivane
# hodnoty (mobil dnes posila libre_api/manual/mock; libre2/libre3/dexcom_g7/
# libre_ble jsou hodnoty z migraci a driveru). DB sloupec se NEMENI — jen
# Pydantic validace VSTUPU; GlucoseReadingRead zustava str kvuli pripadnym
# historickym radkum.
GlucoseSourceLiteral = Literal[
    "libre_api", "manual", "libre2", "libre3", "dexcom_g7", "mock", "libre_ble",
    # 2026-07: druhy CGM zdroj vedle Libre. dexcom_share = real-time follower
    # API (server poller). dexcom_g7 zustava rezervovan pro budouci nativni BLE.
    "dexcom_share",
    # ⭐ SYAI-1 (vlna Syai + R1 + Tvůj server, 27. 10. 2026, runbook §3.4):
    # Syai Tag přes oficiální appku Syai (Android broadcast → telefon → server).
    # Telefon je JEDINÝ zapisovatel (``idempotency_key = syai_{epoch_s}``).
    # ⛔ ID se už NIKDY nemění (registr guardu ``syai``, mobil ``syai``).
    # ⭐ Pořadí nasazení: server s touhle hodnotou DŘÍV než APK (V5-Z2 — jinak
    # server položky Syai odmítne po položkách jako ``unknown_source``).
    "syai_app",
]

# ⭐ V5-Z2 (NEW22 + P4 c, rozhodnutí O2 → most Juggluco odstranit, 26. 9. 2026):
# registr známých zdrojů pro PŘÍJEM z mobilu. Neznámý zdroj (dnes hlavně starý
# most ``juggluco_bridge`` ze staré APK) se odmítá PO POLOŽKÁCH v
# ``rejected_items`` s kódem ``unknown_source`` — ⛔ ne 422 na celou dávku
# (DK11: jedna položka nesmí potichu zablokovat ostatní glykémie z telefonu).
# ⛔ Juggluco se sem NEPŘIDÁVÁ (backlog ⏸️ „Juggluco most — možná někdy").
# Historické řádky s jakýmkoli zdrojem se dál čtou (``GlucoseReadingRead.source``
# je volný ``str``) a nemažou se.
KNOWN_GLUCOSE_SOURCES: frozenset[str] = frozenset(get_args(GlucoseSourceLiteral))

#: Kód odmítnutí v ``RejectedItem.code`` — kontrakt pro mobil (V5-Z1).
REJECT_CODE_UNKNOWN_SOURCE = "unknown_source"


# ⛔ KLINICKÁ POJISTKA 2026-08-28: horní mez razítka glykémie.
# Inzulín tenhle guard má od GB-002 (schemas/insulin.py MAX_FUTURE_DOSE_SKEW),
# glukóza ne. Bez něj se hodnota s rozbitým časem (špatně nastavené hodinky /
# telefon, rok 2099) stane NAVŽDY „nejnovější" — a „aktuální glykémie" je přesně
# to, z čeho čte dashboard, kontext bolusu i hodnotící cesty. Tolerance je větší
# než u dávky (dávku píše člověk teď, CGM razítko jde přes senzor + telefon),
# ale pořád v řádu minut.
MAX_FUTURE_GLUCOSE_SKEW = timedelta(minutes=15)


def validate_glucose_timestamp(timestamp: datetime | None) -> datetime | None:
    """Odmítne klinicky nebezpečné razítko z budoucnosti (protějšek GB-002).

    PA-P1: ``CasZBudoucnostiError`` je podtřída ``ValueError`` (hláška i 422
    jinde beze změny) — příjem po položkách z ní pozná ``future_timestamp``.
    """
    if (
        timestamp is not None
        and timestamp > datetime.now(timezone.utc) + MAX_FUTURE_GLUCOSE_SKEW
    ):
        raise CasZBudoucnostiError(
            "glucose timestamp cannot be more than 15 minutes in the future", timestamp
        )
    return timestamp


class GlucoseReadingItem(FiniteFloatModel):
    """Single glucose reading in a batch request."""

    value: float = Field(ge=0.5, le=40.0, description="mmol/L")
    timestamp: AwareDatetime
    source: GlucoseSourceLiteral  # AUDIT-FIX 2026-06 v2 (drive volny str)
    sensor_serial: Optional[str] = Field(None, max_length=100)
    raw_value: Optional[int] = None
    is_calibration: bool = False
    idempotency_key: str = Field(min_length=1, max_length=36)

    _timestamp_not_in_future = field_validator("timestamp")(validate_glucose_timestamp)


class ManualGlucoseUpdate(FiniteFloatModel):
    """⭐ RUN8 B11 (5. 11. 2026): úprava RUČNÍ glykémie (Deník v mobilu).

    Obě pole volitelná, ale aspoň jedno povinné. Meze hodnoty i času stejné
    jako při zápisu (0,5–40 mmol/L, ⛔ víc než 15 min do budoucna);
    ``value: null`` ⇒ 422 (smazání je zvlášť přes DELETE)."""

    value: Optional[float] = Field(None, ge=0.5, le=40.0, description="mmol/L")
    timestamp: Optional[AwareDatetime] = None

    _timestamp_not_in_future = field_validator("timestamp")(validate_glucose_timestamp)

    @field_validator("value", mode="before")
    @classmethod
    def _value_neni_null(cls, v):
        if v is None:
            raise ValueError("value cannot be null")
        return v

    @model_validator(mode="after")
    def _aspon_jedno_pole(self):
        if self.value is None and self.timestamp is None:
            raise ValueError("nothing to update")
        return self


class GlucoseReadingIngestItem(GlucoseReadingItem):
    """Položka dávky z MOBILU (``POST /glucose/readings/``).

    ⭐ V5-Z2 (P4 c): ``source`` je tu volný řetězec (délka jako DB sloupec),
    aby neznámý zdroj NESHODIL celou dávku 422. Kontrolu proti
    :data:`KNOWN_GLUCOSE_SOURCES` dělá ``GlucoseService.create_batch`` po
    položkách. Serverové pollery (Libre/Dexcom) dál staví přísný
    :class:`GlucoseReadingItem` s ``Literal``.
    """

    source: str = Field(min_length=1, max_length=50)  # type: ignore[assignment]


class GlucoseReadingsBatchCreate(BaseModel):
    """Batch of glucose readings (max 1440 per request).

    ⭐ PA-P1 (O138 B, 27. 9. 2026): položky se tu ⛔ NEVALIDUJÍ — každá se
    validuje ZVLÁŠŤ proti :class:`GlucoseReadingIngestItem` v
    ``GlucoseService.prijmi_z_mobilu`` a vadná jde do ``rejected_items``
    (``out_of_range`` / ``future_timestamp`` / ``invalid_item``) místo 422 na
    celou dávku. Meze položky platí beze změny. Tvar dávky (1–1440) dál 422.
    """

    readings: list[Any] = Field(
        min_length=1,
        max_length=1440,
        description="Položky ve tvaru GlucoseReadingIngestItem; vadná položka "
        "se odmítne sama v rejected_items (PA-P1 / O138 B).",
    )


class GlucoseReadingsBatchResponse(BaseModel):
    accepted_count: int
    duplicate_count: int
    rejected_items: list[RejectedItem] = []
    # ⭐ V5-Z2 — ADITIVNÍ počítadlo odmítnutí kvůli neznámému zdroji (DK11).
    rejected_unknown_source_count: int = 0
    # ⭐ PA-P1 (O138 B) — ADITIVNÍ počítadlo položek odmítnutých validací
    # (``out_of_range`` / ``future_timestamp`` / ``invalid_item``; DK11).
    rejected_invalid_count: int = 0


class GlucoseReadingRead(BaseModel):
    id: int
    value: float
    timestamp: AwareDatetime
    source: str
    sensor_serial: Optional[str]
    raw_value: Optional[int]
    is_calibration: bool
    idempotency_key: str
    created_at: AwareDatetime
    updated_at: AwareDatetime
    # GB-012 v2 change feed: tombstone flag. Legacy /pull/ (deleted rows already
    # filtered) always emits False; the v2 feed uses it to signal a deletion.
    is_deleted: bool = False

    model_config = {"from_attributes": True}


class CursorResponse(BaseModel):
    """Cursor-based paginated response for glucose readings."""

    items: list[GlucoseReadingRead]
    next_cursor: Optional[str] = None
    server_time: AwareDatetime

from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional

from pydantic import AwareDatetime, BaseModel, Field, field_validator

# NaN/Infinity guard (2026-08-28) — viz schemas/base.py
from schemas.base import FiniteFloatModel

# ⭐ PA-P1 (O48): odmítání po položkách — společný modul s glykémiemi.
from schemas.batch_polozky import CasZBudoucnostiError

# AUDIT-FIX 2026-06 v2: insulin_type byl volny string → datovy drift typu,
# na kterych stoji IOB/TDD/statistiky. Povolene hodnoty dle realneho pouziti:
# mobil posila rapid|long|mixed (dropdowny + pen wizard), "slow" je legacy
# bazalni hodnota v DB (viz utils/insulin_types.BASAL_TYPES). Validuje se jen
# VSTUP — InsulinDoseRead zustava str, aby se daly cist i historicke radky
# s volnym textem (napr. "novorapid").
InsulinTypeLiteral = Literal["rapid", "long", "slow", "mixed"]

# GB-002: tolerate only a small device/server clock skew. Anything farther in
# the future would be persisted but excluded from IOB and could therefore make
# a later bolus recommendation unsafe.
MAX_FUTURE_DOSE_SKEW = timedelta(minutes=2)


def validate_dose_timestamp(timestamp: datetime | None) -> datetime | None:
    """Reject clinically unsafe future dose timestamps (GB-002)."""
    if (
        timestamp is not None
        and timestamp > datetime.now(timezone.utc) + MAX_FUTURE_DOSE_SKEW
    ):
        # PA-P1: podtřída ValueError ⇒ PATCH dál 422 se stejnou hláškou;
        # dávkový příjem z ní pozná `future_timestamp` (odmítne jen tu dávku).
        raise CasZBudoucnostiError(
            "dose timestamp cannot be more than 2 minutes in the future", timestamp
        )
    return timestamp


class InsulinDoseItem(FiniteFloatModel):
    """Single insulin dose in a batch request."""

    amount: float = Field(ge=0.1, le=300, description="Units (IU)")
    insulin_type: InsulinTypeLiteral  # AUDIT-FIX 2026-06 v2 (drive volny str)
    insulin_name: str = Field(min_length=1, max_length=100)
    timestamp: AwareDatetime
    source: str = Field(min_length=1, max_length=50)
    pen_serial: Optional[str] = Field(None, max_length=100)
    idempotency_key: str = Field(min_length=1, max_length=36)
    note: Optional[str] = Field(None, max_length=1000)
    # M236c: IOB subtype per-dávka (optional — backfill z pen_subtypes při push)
    insulin_subtype: Optional[str] = Field(None, max_length=50)
    # 2026-07: "Průtok pera" (pen priming). Mobil posílá; server ho uloží a
    # vyloučí ze statistik. Default False kvůli starším klientům bez pole.
    is_prime: bool = Field(default=False, description="Pen priming/flush dose")
    # ⭐ M05/M19 (V2a-A1, 2026-09-25, Q2a): VÝSLOVNÝ záměr opravy. S True server
    # na existujícím řádku (user_id + idempotency_key) přepíše amount /
    # insulin_type / timestamp (+ is_prime jako vždy). Bez něj (obyčejný replay,
    # opakovaný NFC sken, starý klient) se amount/type/čas NEMĚNÍ, aby opakovaný
    # sken pera nevrátil opravu na hodnotu z pera. Neexistuje-li řádek, založí se.
    update_existing: bool = Field(
        default=False, description="Explicit edit of an existing dose (same idempotency_key)"
    )
    # F1 (2026-07): ŽELEZNÝ link na bolus návrh, který dávku vyvolal. Mobil ho
    # pošle z pending_bolus_suggestion_id. Optional — manuální dávky link nemají.
    bolus_suggestion_id: Optional[int] = None

    _timestamp_not_in_future = field_validator("timestamp")(validate_dose_timestamp)


class InsulinDosesBatchCreate(BaseModel):
    """Batch of insulin doses.

    ⭐ PA-P1 (O48, 27. 9. 2026): položky se tu ⛔ NEVALIDUJÍ — každá se
    validuje ZVLÁŠŤ proti :class:`InsulinDoseItem` v
    ``InsulinService.prijmi_z_mobilu``; vadná dávka jde do ``rejected_items``
    (``out_of_range`` / ``future_timestamp`` / ``invalid_item``) a OSTATNÍ se
    uloží (vstup IOB). Dřív 422 na celý request ⇒ neuložila se ani platná
    dávka. ⛔ Meze položky (0,1–300 U, GB-002 +2 min, typ, NaN) beze změny —
    vadná dávka se neuloží. Tvar dávky (1–500 položek) dál 422.
    """

    doses: list[Any] = Field(
        min_length=1,
        max_length=500,
        description="Položky ve tvaru InsulinDoseItem; vadná položka se odmítne "
        "sama v rejected_items (PA-P1 / O48).",
    )


class InsulinDosesBatchResponse(BaseModel):
    accepted_count: int
    duplicate_count: int
    # Položky: ``{"index", "reason"}`` (oprava: ``dose_deleted`` /
    # ``edited_amount_exceeds_100_units``, obecná chyba uložení) nebo
    # ⭐ PA-P1 ``schemas.batch_polozky.RejectedItem`` jako dict s ``code`` +
    # ``permanent`` (validace).
    # Záměrně volný seznam — existující tvar odmítnutí oprav se nemění.
    rejected_items: list = []
    # ⭐ PA-P1 (O48) — ADITIVNÍ počítadlo dávek odmítnutých validací (DK11).
    rejected_invalid_count: int = 0
    # ⭐ M05/M19 (V2a-A1): verze kontraktu potvrzení oprav. 1 = každá
    # NEodmítnutá položka s update_existing=true byla na serveru aplikována
    # (a commitnuta) před odpovědí. Starý server pole nezná ⇒ mobil opravu
    # (update_existing) NEpotvrdí jen podle duplicate_count.
    mutation_ack_version: int = 1


class InsulinDoseRead(BaseModel):
    id: int
    amount: float
    insulin_type: str
    insulin_name: str
    timestamp: AwareDatetime
    source: str
    pen_serial: Optional[str]
    idempotency_key: str
    note: Optional[str]
    # M236c: IOB subtype per-dávka
    insulin_subtype: Optional[str] = None
    # Sprint 10 D: meal_event pairing surfaced to client so Flutter history
    # can render the bolus under the right meal_event tile.
    meal_event_id: Optional[int] = None
    # 2026-07: "Průtok pera" (pen priming) — surfaced to client for round-trip.
    is_prime: bool = False
    # F1 (2026-07): bolus návrh, který dávku vyvolal — surfaced pro round-trip.
    bolus_suggestion_id: Optional[int] = None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    # GB-012 v2 change feed: tombstone flag. Legacy /pull/ (deleted rows already
    # filtered) always emits False; the v2 feed uses it to signal a deletion.
    is_deleted: bool = False

    model_config = {"from_attributes": True}

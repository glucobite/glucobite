"""Adapter for the pseudonymized read-only Model B personal export."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import re
from typing import Mapping

from services.cgm_data_contract import RawCgmReading
from services.model_b_data_contract import ObservedMealAction
from services.public_data import CoverageInterval, InsulinEvent, PublicSubject
from utils.insulin_types import is_rapid_type


PERSONAL_ADAPTER_VERSION = "model-b-personal-adapter-v5-reconstruction-inputs"
PERSONAL_EXPORT_SCHEMA_VERSION = "model-b-m0-export-v2"
OFFLINE_CARBS_SCHEMA_VERSION = "model-b-offline-carbs-v1"
UTC = timezone.utc


@dataclass(frozen=True)
class PersonalMealActionDataset:
    subject: PublicSubject
    actions: tuple[ObservedMealAction, ...]
    all_meal_times: tuple[datetime, ...]
    stored_response_meal_ids: frozenset[str]
    inventory: Mapping[str, object]
    source_fingerprint: str
    timezone_name: str


@dataclass(frozen=True)
class _Meal:
    event_id: str
    timestamp: datetime
    created_at: datetime
    updated_at: datetime
    deleted: bool
    meal_id: str | None
    portion_value: float
    portion_unit: str
    catalog_carbs: float | None
    catalog_default_portion: float | None
    catalog_default_unit: str | None


@dataclass(frozen=True)
class _Dose:
    dose_id: str
    amount: float
    timestamp: datetime
    created_at: datetime
    source: str
    insulin_type: str
    #: ⭐ majitel 3. 11. 2026 (Model B čtečka): prázdný subtyp = ``None`` = NEVÍME
    #: (dřív tiše „novorapid"). ⛔ Do rekonstrukce IOB nevstupuje.
    insulin_subtype: str | None
    meal_event_id: str | None
    is_prime: bool
    is_deleted: bool

    @property
    def valid_rapid(self) -> bool:
        return (
            math_is_positive(self.amount)
            and is_rapid_type(self.insulin_type)
            and self.source.strip().lower() != "mock"
            and not self.is_prime
            and not self.is_deleted
        )


def math_is_positive(value: float) -> bool:
    import math

    return math.isfinite(value) and value > 0


def _parse_datetime(value: str | None) -> datetime:
    raw = (value or "").strip()
    if not raw:
        raise ValueError("required timestamp is empty")
    normalized = raw.replace("Z", "+00:00")
    normalized = re.sub(r"([+-]\d{2})$", r"\1:00", normalized)
    normalized = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", normalized)
    match = re.match(r"^(.*?)(\.(\d+))?([+-]\d{2}:\d{2})$", normalized)
    if match:
        prefix, _, fraction, offset = match.groups()
        if fraction is not None:
            normalized = f"{prefix}.{fraction[:6].ljust(6, '0')}{offset}"
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        raise ValueError(f"timestamp is timezone-naive: {raw!r}")
    return parsed.astimezone(UTC)


def _optional_datetime(value: str | None) -> datetime | None:
    return _parse_datetime(value) if (value or "").strip() else None


def _float(value: str | None) -> float | None:
    raw = (value or "").strip().replace(",", ".")
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _bool(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "t", "true", "yes", "y"}


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _require_columns(path: Path, required: set[str]) -> None:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        columns = set(csv.DictReader(handle).fieldnames or ())
    missing = sorted(required - columns)
    if missing:
        raise ValueError(
            f"{path.name} is missing required columns: {', '.join(missing)}"
        )


@dataclass(frozen=True)
class _OfflineCarbs:
    meal_id: str
    carbs_grams: float
    confidence: str


def _source_fingerprint(
    root: Path,
    names: tuple[str, ...],
    *,
    offline_carbs_path: Path,
) -> str:
    digest = sha256()
    digest.update(PERSONAL_ADAPTER_VERSION.encode("utf-8"))
    digest.update(b"\n")
    for name in names:
        payload = (root / name).read_bytes()
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(sha256(payload).digest())
        digest.update(b"\n")
    payload = offline_carbs_path.read_bytes()
    digest.update(OFFLINE_CARBS_SCHEMA_VERSION.encode("utf-8"))
    digest.update(b"\0")
    digest.update(sha256(payload).digest())
    digest.update(b"\n")
    return f"sha256:{digest.hexdigest()}"


def _load_offline_carbs(path: Path) -> dict[str, _OfflineCarbs]:
    _require_columns(
        path,
        {
            "meal_id",
            "name",
            "carbs_grams_estimate",
            "confidence",
            "note",
        },
    )
    result = {}
    for row in _rows(path):
        meal_id = (row.get("meal_id") or "").strip()
        value = _float(row.get("carbs_grams_estimate"))
        confidence = (row.get("confidence") or "").strip().lower()
        if not meal_id or value is None or not math_is_positive(value):
            raise ValueError("offline carbs contains an invalid meal_id/value")
        if confidence not in {"high", "med", "low"}:
            raise ValueError(
                f"offline carbs has invalid confidence for meal_id={meal_id}"
            )
        if meal_id in result:
            raise ValueError(f"duplicate offline carbs meal_id={meal_id}")
        result[meal_id] = _OfflineCarbs(
            meal_id=meal_id,
            carbs_grams=float(value),
            confidence=confidence,
        )
    return result


def _scaled_carbs(
    *,
    base_carbs: float | None,
    meal: _Meal,
) -> float | None:
    if not (
        base_carbs is not None
        and math_is_positive(base_carbs)
        and meal.catalog_default_portion is not None
        and math_is_positive(meal.catalog_default_portion)
        and meal.portion_unit
        and meal.portion_unit == meal.catalog_default_unit
    ):
        return None
    return float(
        base_carbs * meal.portion_value / meal.catalog_default_portion
    )


def _carbs_available_for(
    meal: _Meal,
    offline_carbs: Mapping[str, _OfflineCarbs],
) -> tuple[float | None, str, str | None]:
    """Reconstruct meal carbs offline without dose/outcome information."""

    user_entered = _scaled_carbs(
        base_carbs=meal.catalog_carbs,
        meal=meal,
    )
    if user_entered is not None:
        return user_entered, "user_entered", "user_entered"
    estimate = offline_carbs.get(meal.meal_id or "")
    estimated = _scaled_carbs(
        base_carbs=(estimate.carbs_grams if estimate is not None else None),
        meal=meal,
    )
    if estimated is not None and estimate is not None:
        return estimated, "ai_estimate", estimate.confidence
    return None, "offline_carbs_unavailable", None


def load_personal_model_b_export(
    root: Path,
    *,
    offline_carbs_path: Path,
) -> PersonalMealActionDataset:
    names = (
        "model_b_meal_events.csv",
        "model_b_insulin_doses.csv",
        "model_b_meal_responses.csv",
        "m0_glucose_readings.csv",
        "model_b_meta.csv",
    )
    missing = [name for name in names if not (root / name).exists()]
    if missing:
        raise FileNotFoundError(f"missing Model B export files: {', '.join(missing)}")
    meta_rows = _rows(root / "model_b_meta.csv")
    if len(meta_rows) != 1:
        raise ValueError("model_b_meta.csv must contain exactly one row")
    export_schema_version = (
        meta_rows[0].get("export_schema_version") or ""
    ).strip()
    if export_schema_version != PERSONAL_EXPORT_SCHEMA_VERSION:
        raise ValueError(
            "unsupported personal Model B export schema: "
            f"{export_schema_version!r}; expected "
            f"{PERSONAL_EXPORT_SCHEMA_VERSION!r}"
        )
    timezone_name = (meta_rows[0].get("timezone") or "Europe/Prague").strip()
    if not offline_carbs_path.exists():
        raise FileNotFoundError(
            f"missing offline carbs file: {offline_carbs_path}"
        )
    offline_carbs = _load_offline_carbs(offline_carbs_path)
    _require_columns(
        root / "model_b_insulin_doses.csv",
        {
            "dose_id",
            "amount",
            "timestamp",
            "created_at",
            "source",
            "insulin_type",
            "insulin_subtype",
            "meal_event_id",
            "is_prime",
            "is_deleted",
        },
    )

    cgm = []
    for row in _rows(root / "m0_glucose_readings.csv"):
        value = _float(row.get("value"))
        if value is None:
            continue
        cgm.append(
            RawCgmReading(
                reading_id=row.get("reading_id") or "",
                value=value,
                timestamp=_parse_datetime(row.get("timestamp")),
                available_at=_parse_datetime(row.get("created_at")),
                source=row.get("source") or "",
                sensor_serial=row.get("sensor_token") or None,
                is_calibration=_bool(row.get("is_calibration")),
                is_deleted=_bool(row.get("is_deleted")),
            )
        )

    meals = []
    for row in _rows(root / "model_b_meal_events.csv"):
        meals.append(
            _Meal(
                event_id=row.get("meal_event_id") or "",
                timestamp=_parse_datetime(row.get("timestamp")),
                created_at=_parse_datetime(row.get("created_at")),
                updated_at=_parse_datetime(row.get("updated_at")),
                deleted=_optional_datetime(row.get("deleted_at")) is not None,
                meal_id=((row.get("meal_id") or "").strip() or None),
                portion_value=float(_float(row.get("portion_value")) or 0.0),
                portion_unit=(row.get("portion_unit") or "").strip(),
                catalog_carbs=_float(row.get("catalog_carbs_grams")),
                catalog_default_portion=_float(
                    row.get("catalog_default_portion_value")
                ),
                catalog_default_unit=(
                    (row.get("catalog_default_portion_unit") or "").strip()
                    or None
                ),
            )
        )

    doses = []
    for row in _rows(root / "model_b_insulin_doses.csv"):
        amount = _float(row.get("amount"))
        if amount is None:
            continue
        doses.append(
            _Dose(
                dose_id=row.get("dose_id") or "",
                amount=amount,
                timestamp=_parse_datetime(row.get("timestamp")),
                created_at=_parse_datetime(row.get("created_at")),
                source=row.get("source") or "",
                insulin_type=row.get("insulin_type") or "",
                # ⭐ majitel 3. 11. 2026: prázdný subtyp ⛔ „novorapid" —
                # nevíme (None); dávka se z IOB vyloučí a spočítá (DK11).
                insulin_subtype=(
                    (row.get("insulin_subtype") or "").strip() or None
                ),
                meal_event_id=(
                    (row.get("meal_event_id") or "").strip() or None
                ),
                is_prime=_bool(row.get("is_prime")),
                is_deleted=_bool(row.get("is_deleted")),
            )
        )
    valid_rapid = [dose for dose in doses if dose.valid_rapid]
    by_meal: dict[str, list[_Dose]] = {}
    for dose in valid_rapid:
        if dose.meal_event_id is not None:
            by_meal.setdefault(dose.meal_event_id, []).append(dose)

    response_ids = frozenset(
        row.get("meal_event_id") or ""
        for row in _rows(root / "model_b_meal_responses.csv")
        if (row.get("meal_event_id") or "").strip()
    )
    actions = []
    carbs_sources: dict[str, int] = {}
    carbs_confidences: dict[str, int] = {}
    meals_known_carbs = 0
    meals_exactly_one_dose = 0
    meals_multiple_doses = 0
    eligible_action_candidates = 0
    for meal in meals:
        if meal.deleted:
            continue
        linked = sorted(
            by_meal.get(meal.event_id, ()),
            key=lambda item: (item.timestamp, item.dose_id),
        )
        if len(linked) == 1:
            meals_exactly_one_dose += 1
        elif len(linked) > 1:
            meals_multiple_doses += 1
        if len(linked) != 1:
            continue
        dose = linked[0]
        carbs, carbs_source, carbs_confidence = _carbs_available_for(
            meal,
            offline_carbs,
        )
        if carbs is None:
            continue
        meals_known_carbs += 1
        carbs_sources[carbs_source] = carbs_sources.get(carbs_source, 0) + 1
        if carbs_confidence is not None:
            carbs_confidences[carbs_confidence] = (
                carbs_confidences.get(carbs_confidence, 0) + 1
            )
        eligible_action_candidates += 1
        actions.append(
            ObservedMealAction(
                subject_key="personal:user-1",
                event_id=meal.event_id,
                action_id=dose.dose_id,
                meal_at=meal.timestamp,
                # Frozen offline reconstruction: the physical meal property is
                # assigned validity at the observed decision, never from outcome.
                meal_available_at=dose.timestamp,
                dose_at=dose.timestamp,
                carbs_g=carbs,
                dose_units=dose.amount,
                source_dataset="personal",
                carbs_source=carbs_source,
                carbs_confidence=carbs_confidence,
            )
        )

    # ⭐ majitel 3. 11. 2026 (DK11 — nic potichu): dávky s NEZNÁMÝM subtypem
    # ⛔ do rekonstrukce IOB (křivka působení by byla vymyšlená). Počet a ID
    # jdou do `inventory` i `metadata`. Akce jídla (dávka jako rozhodnutí)
    # beze změny — subtyp potřebuje jen IOB.
    iob_excluded_unknown_subtype = sorted(
        (dose for dose in valid_rapid if dose.insulin_subtype is None),
        key=lambda item: (item.timestamp, item.dose_id),
    )
    insulin = tuple(
        InsulinEvent(
            event_id=dose.dose_id,
            timestamp=dose.timestamp,
            available_at=dose.created_at,
            amount_units=dose.amount,
            delivery_kind="bolus",
            insulin_subtype=dose.insulin_subtype,
        )
        for dose in sorted(valid_rapid, key=lambda item: (item.timestamp, item.dose_id))
        if dose.insulin_subtype is not None
    )
    coverage = ()
    if insulin:
        coverage = (CoverageInterval(insulin[0].timestamp, insulin[-1].timestamp),)
    subject = PublicSubject(
        dataset_id="personal",
        subject_id="user-1",
        timezone_name=timezone_name,
        cgm=tuple(cgm),
        insulin=insulin,
        insulin_coverage=coverage,
        metadata={
            "consent_scope": "personal user_id=1 offline audit",
            "available_at": (
                "database created_at retained for strict ablation; the explicit "
                "Model B reconstruction uses physical delivery timestamp"
            ),
            "insulin_coverage_assumption": (
                "complete exported NovoPen rapid-dose memory between first and "
                "last valid record; the first 300 minutes remain uncovered"
            ),
            # majitel 3. 11. 2026: dávky s neznámým subtypem nejsou v IOB.
            "iob_excluded_unknown_subtype_dose_count": len(
                iob_excluded_unknown_subtype
            ),
        },
    )
    nondeleted_meals = [meal for meal in meals if not meal.deleted]
    return PersonalMealActionDataset(
        subject=subject,
        actions=tuple(
            sorted(actions, key=lambda item: (item.meal_at, item.event_id))
        ),
        all_meal_times=tuple(sorted(meal.timestamp for meal in nondeleted_meals)),
        stored_response_meal_ids=response_ids,
        inventory={
            "adapter_version": PERSONAL_ADAPTER_VERSION,
            "meal_event_count": len(meals),
            "nondeleted_meal_event_count": len(nondeleted_meals),
            "dose_record_count": len(doses),
            "valid_rapid_dose_count": len(valid_rapid),
            "linked_valid_rapid_dose_count": sum(
                dose.meal_event_id is not None for dose in valid_rapid
            ),
            "orphan_valid_rapid_dose_count": sum(
                dose.meal_event_id is None for dose in valid_rapid
            ),
            # ⭐ majitel 3. 11. 2026: prázdný insulin_subtype = nevíme ⇒
            # z rekonstrukce IOB vyloučeno (DK11: počet + ID, nic potichu).
            "iob_excluded_unknown_subtype_dose_count": len(
                iob_excluded_unknown_subtype
            ),
            "iob_excluded_unknown_subtype_dose_ids": [
                dose.dose_id for dose in iob_excluded_unknown_subtype
            ],
            "iob_reconstruction_dose_count": len(insulin),
            "meals_with_exactly_one_linked_rapid_dose": meals_exactly_one_dose,
            "meals_with_multiple_linked_rapid_doses": meals_multiple_doses,
            "meals_with_point_in_time_known_carbs_and_one_dose": meals_known_carbs,
            "carbs_sources": dict(sorted(carbs_sources.items())),
            "carbs_confidences": dict(sorted(carbs_confidences.items())),
            "offline_carbs_schema_version": OFFLINE_CARBS_SCHEMA_VERSION,
            "offline_carbs_row_count": len(offline_carbs),
            "offline_carbs_sha256": (
                "sha256:"
                + sha256(offline_carbs_path.read_bytes()).hexdigest()
            ),
            "meal_ids_without_offline_or_user_entered_carbs": sorted(
                {
                    meal.meal_id
                    for meal in nondeleted_meals
                    if meal.meal_id is not None
                    and _carbs_available_for(meal, offline_carbs)[0] is None
                }
            ),
            "stored_meal_response_count": len(response_ids),
            "action_candidate_count": eligible_action_candidates,
            "pairing_rule": "explicit insulin_doses.meal_event_id only",
            "iob_reconstruction_time_field": "insulin_doses.timestamp",
            "iob_ingestion_provenance_field": "insulin_doses.created_at",
            "carbs_rule": (
                "offline-only reconstruction: exported user-entered catalog "
                "carbs first, otherwise independent ai_estimate by meal_id; "
                "validity assigned to dose timestamp; no dose/outcome input"
            ),
        },
        source_fingerprint=_source_fingerprint(
            root,
            names,
            offline_carbs_path=offline_carbs_path,
        ),
        timezone_name=timezone_name,
    )

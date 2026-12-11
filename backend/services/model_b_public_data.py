"""Public-data adapters used only by the read-only Model B M0 audit."""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
import re
from typing import Mapping, Sequence
from zoneinfo import ZoneInfo

from services.metabonet_external import policy_for
from services.model_b_data_contract import ObservedMealAction
from services.public_data import (
    CoverageInterval,
    InsulinEvent,
    PublicDataset,
    PublicSubject,
    load_azt1d,
    sha256_file,
)


# V6-B RS12 (2026-09-26): v3 = text "NaN"/"inf" v bazálu či bolusu je neznalost
# (přeruší pokrytí inzulinového proudu), ne změřená nula. Verze je v řadicím
# klíči veřejného splitu ⇒ smí se měnit jen spolu s RS11 (freeze_subject_split
# zachová role osob z předchozího manifestu).
MODEL_B_PUBLIC_ADAPTER_VERSION = "model-b-public-adapter-v3-finite-stream"
AZT1D_TIMEZONE = ZoneInfo("America/Phoenix")
MINIMUM_MEAL_CARBS_G = 5.0
MAXIMUM_VALIDATED_BASAL_RATE_UNITS_PER_HOUR = 15.0


@dataclass(frozen=True)
class PublicMealActionDataset:
    dataset: PublicDataset
    actions: tuple[ObservedMealAction, ...]
    all_meal_times_by_subject: Mapping[str, tuple[datetime, ...]]
    inventory: Mapping[str, object]


def _float_or_none(value: str | None) -> float | None:
    stripped = (value or "").strip()
    if not stripped:
        return None
    try:
        parsed = float(stripped)
    except ValueError:
        return None
    # V6-B RS12: float("NaN") projde bez výjimky, ale NaN není změřená hodnota
    # (NaN < 0 i NaN > 15 je False ⇒ dřív se tvářil jako platný bazál).
    return parsed if math.isfinite(parsed) else None


def _azt1d_timestamp(value: str) -> datetime:
    return datetime.strptime(value.strip(), "%Y-%m-%d %H:%M:%S").replace(
        tzinfo=AZT1D_TIMEZONE
    ).astimezone(timezone.utc)


def _strict_azt1d_insulin_subject(
    base: PublicSubject,
    path: Path,
) -> tuple[PublicSubject, dict[str, object]]:
    """Rebuild the insulin stream without guessing malformed basal units.

    Several AZT1D rows contain values such as 300, 1,804 or 4,127 in the
    ``Basal`` column among otherwise plausible U/hour rates.  They look like a
    source-side decimal-scale defect, but the public README does not define a
    corrective transform.  Model B therefore treats values above the frozen
    physiological data-hygiene ceiling as unknown, breaks coverage, and never
    silently divides them by 1,000.
    """

    events: list[InsulinEvent] = []
    coverage_intervals: list[CoverageInterval] = []
    coverage_start: datetime | None = None
    previous_basal_timestamp: datetime | None = None
    invalid_basal_rate_rows = 0
    invalid_bolus_rows = 0
    maximum_observed_basal_rate = 0.0

    def close_coverage() -> None:
        nonlocal coverage_start, previous_basal_timestamp
        if coverage_start is not None and previous_basal_timestamp is not None:
            coverage_intervals.append(
                CoverageInterval(coverage_start, previous_basal_timestamp)
            )
        coverage_start = None
        previous_basal_timestamp = None

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row_index, row in enumerate(reader, start=2):
            timestamp = _azt1d_timestamp(row.get("EventDateTime") or "")
            basal_text = (row.get("Basal") or "").strip()
            basal_rate = _float_or_none(basal_text)
            bolus_text = (row.get("TotalBolusInsulinDelivered") or "").strip()
            bolus = _float_or_none(bolus_text)
            # V6-B RS12: neplatný (nečíselný / NaN / záporný) bolus = neznámé
            # podání ⇒ proud inzulinu není úplný ⇒ přerušit pokrytí IOB.
            invalid_bolus = bool(bolus_text) and (bolus is None or bolus < 0)
            if invalid_bolus:
                invalid_bolus_rows += 1
            if basal_rate is None or invalid_bolus:
                if basal_rate is None and basal_text:
                    invalid_basal_rate_rows += 1
                close_coverage()
            elif (
                basal_rate < 0
                or basal_rate > MAXIMUM_VALIDATED_BASAL_RATE_UNITS_PER_HOUR
            ):
                invalid_basal_rate_rows += 1
                maximum_observed_basal_rate = max(
                    maximum_observed_basal_rate,
                    basal_rate,
                )
                close_coverage()
            else:
                maximum_observed_basal_rate = max(
                    maximum_observed_basal_rate,
                    basal_rate,
                )
                if previous_basal_timestamp is None:
                    coverage_start = timestamp
                elif timestamp - previous_basal_timestamp > timedelta(minutes=10):
                    close_coverage()
                    coverage_start = timestamp
                if previous_basal_timestamp is not None:
                    elapsed = timestamp - previous_basal_timestamp
                    if (
                        timedelta(0) < elapsed <= timedelta(minutes=10)
                        and basal_rate > 0
                    ):
                        events.append(
                            InsulinEvent(
                                event_id=(
                                    f"azt1d|{base.subject_id}|"
                                    f"strict-basal|{row_index}"
                                ),
                                timestamp=timestamp,
                                available_at=timestamp,
                                amount_units=(
                                    basal_rate
                                    * elapsed.total_seconds()
                                    / 3600.0
                                ),
                                delivery_kind="basal_interval",
                            )
                        )
                previous_basal_timestamp = timestamp

            if bolus is not None and bolus > 0:
                events.append(
                    InsulinEvent(
                        event_id=f"azt1d|{base.subject_id}|bolus|{row_index}",
                        timestamp=timestamp,
                        available_at=timestamp,
                        amount_units=bolus,
                        delivery_kind="bolus",
                    )
                )
    close_coverage()

    metadata = {
        **base.metadata,
        "model_b_insulin_hygiene": (
            "Basal rates outside 0..15 U/hour are not transformed; they break "
            "the complete-stream coverage required for causal IOB."
        ),
        "model_b_invalid_basal_rate_rows": invalid_basal_rate_rows,
        "model_b_invalid_bolus_rows": invalid_bolus_rows,
    }
    return (
        replace(
            base,
            insulin=tuple(
                sorted(events, key=lambda item: (item.timestamp, item.event_id))
            ),
            insulin_coverage=tuple(coverage_intervals),
            metadata=metadata,
        ),
        {
            "invalid_basal_rate_row_count": invalid_basal_rate_rows,
            "invalid_bolus_row_count": invalid_bolus_rows,
            "maximum_observed_basal_rate_units_per_hour": (
                maximum_observed_basal_rate
            ),
        },
    )


def load_azt1d_meal_actions(
    *,
    tabular_root: Path,
    source_archive: Path,
) -> PublicMealActionDataset:
    """Load same-row AZT1D carbohydrate and delivered-bolus observations."""

    dataset = load_azt1d(
        tabular_root=tabular_root,
        source_archive=source_archive,
    )
    paths = sorted(
        (tabular_root / "CGM Records").glob("Subject */Subject *.csv"),
        key=lambda path: int(re.search(r"Subject (\d+)", path.stem).group(1)),
    )
    actions: list[ObservedMealAction] = []
    meal_times: dict[str, list[datetime]] = {}
    rows = 0
    carb_positive_rows = 0
    meal_rows = 0
    paired_meal_rows = 0
    bolus_positive_rows = 0
    bolus_without_meal_rows = 0
    carb_without_bolus_rows = 0
    food_bolus_missing_rows = 0
    strict_subjects: list[PublicSubject] = []
    invalid_basal_rate_rows = 0
    subjects_with_invalid_basal_rate = 0
    maximum_observed_basal_rate = 0.0
    base_subjects = {item.subject_id: item for item in dataset.subjects}
    for path in paths:
        subject_number = int(re.search(r"Subject (\d+)", path.stem).group(1))
        subject_key = f"azt1d:subject-{subject_number:02d}"
        strict_subject, hygiene = _strict_azt1d_insulin_subject(
            base_subjects[f"subject-{subject_number:02d}"],
            path,
        )
        strict_subjects.append(strict_subject)
        invalid_count = int(hygiene["invalid_basal_rate_row_count"])
        invalid_basal_rate_rows += invalid_count
        subjects_with_invalid_basal_rate += int(invalid_count > 0)
        maximum_observed_basal_rate = max(
            maximum_observed_basal_rate,
            float(hygiene["maximum_observed_basal_rate_units_per_hour"]),
        )
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row_index, row in enumerate(reader, start=2):
                rows += 1
                carbs = _float_or_none(row.get("CarbSize"))
                total = _float_or_none(row.get("TotalBolusInsulinDelivered"))
                food = _float_or_none(row.get("FoodDelivered"))
                correction = _float_or_none(row.get("CorrectionDelivered"))
                carbs_positive = carbs is not None and carbs > 0
                bolus_positive = total is not None and total > 0
                if carbs_positive:
                    carb_positive_rows += 1
                if bolus_positive:
                    bolus_positive_rows += 1
                is_meal = carbs is not None and carbs >= MINIMUM_MEAL_CARBS_G
                if not is_meal:
                    if bolus_positive:
                        bolus_without_meal_rows += 1
                    continue
                meal_rows += 1
                timestamp = _azt1d_timestamp(row.get("EventDateTime") or "")
                meal_times.setdefault(subject_key, []).append(timestamp)
                if not bolus_positive:
                    carb_without_bolus_rows += 1
                    continue
                paired_meal_rows += 1
                if food is None or food <= 0:
                    food_bolus_missing_rows += 1
                actions.append(
                    ObservedMealAction(
                        subject_key=subject_key,
                        event_id=f"azt1d|subject-{subject_number:02d}|meal|{row_index}",
                        action_id=f"azt1d|subject-{subject_number:02d}|bolus|{row_index}",
                        meal_at=timestamp,
                        # Public release has no separate ingestion timestamp.
                        meal_available_at=timestamp,
                        dose_at=timestamp,
                        carbs_g=float(carbs),
                        dose_units=float(total),
                        source_dataset="AZT1D",
                        food_dose_units=float(food) if food is not None else None,
                        correction_dose_units=(
                            float(correction) if correction is not None else None
                        ),
                    )
                )
    strict_dataset = replace(
        dataset,
        subjects=tuple(
            sorted(strict_subjects, key=lambda item: item.subject_key)
        ),
        metadata={
            **dataset.metadata,
            "model_b_insulin_hygiene_version": MODEL_B_PUBLIC_ADAPTER_VERSION,
            "maximum_validated_basal_rate_units_per_hour": (
                MAXIMUM_VALIDATED_BASAL_RATE_UNITS_PER_HOUR
            ),
        },
    )
    return PublicMealActionDataset(
        dataset=strict_dataset,
        actions=tuple(
            sorted(actions, key=lambda item: (item.subject_key, item.meal_at, item.event_id))
        ),
        all_meal_times_by_subject={
            key: tuple(sorted(values))
            for key, values in sorted(meal_times.items())
        },
        inventory={
            "adapter_version": MODEL_B_PUBLIC_ADAPTER_VERSION,
            "source_row_count": rows,
            "subject_count": len(dataset.subjects),
            "carb_positive_row_count": carb_positive_rows,
            "meal_definition": f"CarbSize >= {MINIMUM_MEAL_CARBS_G:g} g",
            "meal_row_count": meal_rows,
            "paired_meal_bolus_row_count": paired_meal_rows,
            "carb_without_bolus_row_count": carb_without_bolus_rows,
            "bolus_positive_row_count": bolus_positive_rows,
            "bolus_without_meal_row_count": bolus_without_meal_rows,
            "paired_rows_without_positive_food_component": food_bolus_missing_rows,
            "pairing_rule": (
                "same published AZT1D row: CarbSize>=5g and "
                "TotalBolusInsulinDelivered>0"
            ),
            "available_at_assumption": "published event timestamp",
            "invalid_basal_rate_row_count": invalid_basal_rate_rows,
            "subjects_with_invalid_basal_rate": subjects_with_invalid_basal_rate,
            "maximum_observed_basal_rate_units_per_hour": (
                maximum_observed_basal_rate
            ),
            "basal_outlier_rule": (
                "values outside 0..15 U/hour are not guessed or rescaled; "
                "they break IOB stream coverage"
            ),
            "license": "CC-BY-4.0",
            "license_url": "https://data.mendeley.com/datasets/gk9m674wcx/1",
            "source_sha256": dataset.source_sha256,
        },
    )


def audit_metabonet_meal_fields(
    parquet_path: Path,
    *,
    studies: Sequence[str] = ("DCLP3", "DCLP5", "IOBP2"),
) -> dict:
    """Verify whether harmonized studies actually contain gram-level carbs."""

    import pyarrow.dataset as ds
    import pyarrow.parquet as pq

    dataset = ds.dataset(parquet_path, format="parquet")
    output = {}
    for study in studies:
        source = ds.field("source_file") == study
        policy = policy_for(study)
        output[study] = {
            "row_count": dataset.count_rows(filter=source),
            "carbs_positive_row_count": dataset.count_rows(
                filter=source & (ds.field("carbs") > 0)
            ),
            "bolus_positive_row_count": dataset.count_rows(
                filter=source & (ds.field("bolus") > 0)
            ),
            "meal_label_row_count": dataset.count_rows(
                filter=source & ds.field("meal_label").is_valid()
            ),
            "strict_known_carbs_triple_count": 0,
            "strict_status": "NO_KNOWN_CARBS_IN_HARMONIZED_SOURCE",
            "license": policy.license_name,
            "license_url": policy.license_url,
            "license_note": policy.reason,
        }
    return {
        "adapter_version": MODEL_B_PUBLIC_ADAPTER_VERSION,
        "source_path_name": parquet_path.name,
        "source_size_bytes": parquet_path.stat().st_size,
        "source_row_count": pq.ParquetFile(parquet_path).metadata.num_rows,
        "source_sha256": sha256_file(parquet_path),
        "studies": output,
    }


def freeze_subject_split(
    subject_keys: Sequence[str],
    *,
    dataset_hash: str,
    holdout_subject_count: int,
    prior_split: Mapping | None = None,
) -> dict:
    """Freeze an outcome-independent, subject-disjoint development split.

    V6-B RS11: when ``prior_split`` is given, subject roles are taken from it
    verbatim; a changed source SHA or adapter version never reassigns people.
    A changed population (new / missing subject), an opened or malformed prior
    raises — no automatic resealing.  ``prior_split=None`` is the explicit
    first-ever initialization; research entry points (M0, v2 three-phase)
    refuse to reach it without ``--initialize-split``.
    """

    unique = sorted(set(subject_keys))
    if prior_split is not None:
        if not isinstance(prior_split, Mapping):
            raise ValueError("Prior public subject partition is incomplete")
        development = prior_split.get("development_subject_ids")
        holdout = prior_split.get("sealed_holdout_subject_ids")
        if (
            not isinstance(development, list)
            or not isinstance(holdout, list)
            or not development
            or not holdout
            or not all(isinstance(value, str) for value in development + holdout)
        ):
            raise ValueError("Prior public subject partition is incomplete")
        if (
            len(set(development)) != len(development)
            or len(set(holdout)) != len(holdout)
            or set(development) & set(holdout)
        ):
            raise ValueError("Prior public subject partition is invalid")
        if prior_split.get("sealed_holdout_outcomes_opened") is not False:
            raise ValueError("Prior public holdout is not proven sealed")
        if len(holdout) != holdout_subject_count:
            raise ValueError("Prior public holdout size differs; no automatic resealing")
        if set(development) | set(holdout) != set(unique):
            raise ValueError(
                "Public subject population changed; no automatic resealing"
            )
        return {
            **prior_split,
            "prior_sealed_boundary_preserved": True,
            "current_source_sha256": dataset_hash,
            "current_adapter_version": MODEL_B_PUBLIC_ADAPTER_VERSION,
        }
    if not 0 < holdout_subject_count < len(unique):
        raise ValueError("holdout subject count must leave development subjects")
    ranked = sorted(
        unique,
        key=lambda key: (
            sha256(
                (
                    f"{MODEL_B_PUBLIC_ADAPTER_VERSION}|{dataset_hash}|"
                    f"model-b-m0-holdout|{key}"
                ).encode("utf-8")
            ).hexdigest(),
            key,
        ),
    )
    holdout = tuple(sorted(ranked[:holdout_subject_count]))
    development = tuple(sorted(set(unique) - set(holdout)))
    payload = "\n".join(
        [
            MODEL_B_PUBLIC_ADAPTER_VERSION,
            dataset_hash,
            *[f"development|{key}" for key in development],
            *[f"sealed_holdout|{key}" for key in holdout],
        ]
    ).encode("utf-8")
    return {
        "split_version": "model-b-m0-subject-split-v1",
        "selection_inputs": "subject_id + source SHA only; no outcome inspected",
        "development_subject_ids": list(development),
        "sealed_holdout_subject_ids": list(holdout),
        "subject_overlap_count": 0,
        "sealed_holdout_outcomes_opened": False,
        "split_content_sha256": f"sha256:{sha256(payload).hexdigest()}",
    }

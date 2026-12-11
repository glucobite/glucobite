"""Development-only Model B v2 confounding and descriptive helpers.

The frozen Model B outcome is not changed here.  Alternative outcome windows
are explicitly exploratory views over the same development actions.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import math
import statistics
from typing import Mapping, Sequence

from services.cgm_data_contract import CgmDataContract, ContractReading
from services.model_b_data_contract import (
    ModelBContractConfig,
    ModelBEpisode,
    ObservedMealAction,
    evaluate_observed_episode,
    independent_episode_block_count,
)
from services.public_data import PublicSubject


MODEL_B_V2_ANALYSIS_VERSION = "model-b-v2-three-phase-v1"
SEGMENT_MINIMUM_OUTCOME_MINUTES = 60
GRACE_START_MINUTES = 210
GRACE_MAX_BOLUS_UNITS = 1.0

VARIANT_ORDER = (
    "frozen_60_240",
    "short_60_120",
    "short_60_180",
    "segmented_first_confounder_min60",
    "confounder_adjustment_feature_60_120",
    "grace_tail30_small_bolus1u",
)


@dataclass(frozen=True)
class ConfounderEvent:
    timestamp: datetime
    kind: str
    amount_units: float | None


@dataclass(frozen=True)
class VariantEpisode:
    variant: str
    episode: ModelBEpisode
    accepted_for_exploration: bool
    acceptance_reason: str
    future_information_feature: bool
    effective_outcome_minutes: float
    confounders: tuple[ConfounderEvent, ...]


def confounder_events(
    action: ObservedMealAction,
    subject: PublicSubject,
    all_meal_times: Sequence[datetime],
    *,
    until: datetime,
) -> tuple[ConfounderEvent, ...]:
    events = [
        ConfounderEvent(value, "next_meal", None)
        for value in all_meal_times
        if action.meal_at < value <= until
    ]
    events.extend(
        ConfounderEvent(event.timestamp, "later_bolus", event.amount_units)
        for event in subject.insulin
        if event.delivery_kind == "bolus" and action.dose_at < event.timestamp <= until
    )
    return tuple(
        sorted(
            events,
            key=lambda item: (
                item.timestamp,
                item.kind,
                item.amount_units if item.amount_units is not None else -1.0,
            ),
        )
    )


def evaluate_variant(
    variant: str,
    action: ObservedMealAction,
    subject: PublicSubject,
    *,
    all_meal_times: Sequence[datetime],
    base_config: ModelBContractConfig,
    feature_contract: CgmDataContract,
    readings_by_session: Mapping[str, Sequence[ContractReading]],
) -> VariantEpisode:
    if variant not in VARIANT_ORDER:
        raise ValueError(f"unknown Model B v2 variant: {variant}")
    frozen_end = action.meal_at + timedelta(minutes=240)
    all_confounders = confounder_events(
        action,
        subject,
        all_meal_times,
        until=frozen_end,
    )
    config = base_config
    future_feature = False
    forced_accept: bool | None = None
    forced_reason: str | None = None

    if variant == "short_60_120":
        config = replace(base_config, outcome_end=timedelta(minutes=120))
    elif variant == "short_60_180":
        config = replace(base_config, outcome_end=timedelta(minutes=180))
    elif variant == "segmented_first_confounder_min60":
        first = all_confounders[0].timestamp if all_confounders else frozen_end
        # Include a CGM observation exactly at the confounder timestamp.  It is
        # still pre-effect for the newly delivered meal/bolus and, unlike a
        # microsecond offset, preserves the contract's real endpoint coverage.
        effective_end = min(first, frozen_end)
        measurement_minutes = (
            effective_end - (action.meal_at + base_config.outcome_start)
        ).total_seconds() / 60.0
        if measurement_minutes < SEGMENT_MINIMUM_OUTCOME_MINUTES:
            episode = evaluate_observed_episode(
                action,
                subject,
                all_meal_times=all_meal_times,
                config=base_config,
                feature_contract=feature_contract,
                readings_by_session=readings_by_session,
            )
            return VariantEpisode(
                variant=variant,
                episode=episode,
                accepted_for_exploration=False,
                acceptance_reason="segment_below_minimum_60m",
                future_information_feature=False,
                effective_outcome_minutes=max(0.0, measurement_minutes),
                confounders=all_confounders,
            )
        config = replace(
            base_config,
            outcome_end=effective_end - action.meal_at,
        )
        forced_accept = True
        forced_reason = (
            "segmented_before_first_confounder"
            if all_confounders
            else "full_window_no_confounder"
        )
    elif variant == "confounder_adjustment_feature_60_120":
        config = replace(base_config, outcome_end=timedelta(minutes=120))
        future_feature = True
        forced_accept = True
        forced_reason = "retrospective_adjustment_only_future_confounder_flag"

    episode = evaluate_observed_episode(
        action,
        subject,
        all_meal_times=all_meal_times,
        config=config,
        feature_contract=feature_contract,
        readings_by_session=readings_by_session,
    )

    if variant == "grace_tail30_small_bolus1u":
        tolerable = all(
            (
                event.kind == "next_meal"
                and event.timestamp
                > action.meal_at + timedelta(minutes=GRACE_START_MINUTES)
            )
            or (
                event.kind == "later_bolus"
                and event.timestamp
                > action.meal_at + timedelta(minutes=GRACE_START_MINUTES)
                and event.amount_units is not None
                and event.amount_units <= GRACE_MAX_BOLUS_UNITS
            )
            for event in all_confounders
        )
        forced_accept = tolerable
        forced_reason = (
            "late_tail_confounders_tolerated"
            if tolerable and all_confounders
            else (
                "full_window_no_confounder"
                if not all_confounders
                else "earlier_or_large_confounder"
            )
        )

    accepted = episode.eligible and (
        forced_accept
        if forced_accept is not None
        else episode.clean_observational_triple
    )
    reason = (
        forced_reason
        if accepted and forced_reason is not None
        else (
            episode.reason
            if not episode.eligible
            else (
                forced_reason
                if forced_reason is not None
                else (
                    "clean_in_variant_window"
                    if episode.clean_observational_triple
                    else "confounded_in_variant_window"
                )
            )
        )
    )
    effective_minutes = max(
        0.0,
        (episode.outcome_window_end - episode.outcome_window_start).total_seconds()
        / 60.0,
    )
    return VariantEpisode(
        variant=variant,
        episode=episode,
        accepted_for_exploration=accepted,
        acceptance_reason=reason,
        future_information_feature=future_feature,
        effective_outcome_minutes=effective_minutes,
        confounders=all_confounders,
    )


def _pct(numerator: int, denominator: int) -> float:
    return round(100.0 * numerator / denominator, 4) if denominator else 0.0


def _summary(values: Sequence[float]) -> Mapping[str, float | int | None]:
    ordered = sorted(float(value) for value in values if math.isfinite(value))
    if not ordered:
        return {"count": 0, "min": None, "p50": None, "mean": None, "max": None}
    return {
        "count": len(ordered),
        "min": round(ordered[0], 4),
        "p50": round(statistics.median(ordered), 4),
        "mean": round(statistics.fmean(ordered), 4),
        "max": round(ordered[-1], 4),
    }


def summarize_variant(rows: Sequence[VariantEpisode]) -> dict:
    accepted_rows = [row for row in rows if row.accepted_for_exploration]
    accepted = [row.episode for row in accepted_rows]
    measurable = [row for row in rows if row.episode.eligible]
    l1 = sum(item.postmeal_hypo_l1 is True for item in accepted)
    l2 = sum(item.postmeal_hypo_l2 is True for item in accepted)
    rapid = sum(item.postmeal_rapid_change is True for item in accepted)
    reasons: dict[str, int] = {}
    for row in rows:
        reasons[row.acceptance_reason] = reasons.get(row.acceptance_reason, 0) + 1
    return {
        "candidate_action_count": len(rows),
        "measurable_count": len(measurable),
        "accepted_exploratory_count": len(accepted),
        "effective_independent_block_count": independent_episode_block_count(accepted),
        "accepted_with_future_information_feature_count": sum(
            row.future_information_feature for row in accepted_rows
        ),
        "accepted_with_any_frozen_window_confounder_count": sum(
            bool(row.confounders) for row in accepted_rows
        ),
        "postmeal_hypo_l1_count": l1,
        "postmeal_hypo_l1_pct": _pct(l1, len(accepted)),
        "postmeal_hypo_l2_count": l2,
        "postmeal_hypo_l2_pct": _pct(l2, len(accepted)),
        "postmeal_rapid_change_count": rapid,
        "postmeal_rapid_change_pct": _pct(rapid, len(accepted)),
        "tir_pct": _summary(
            [
                float(item.outcome_tir_pct)
                for item in accepted
                if item.outcome_tir_pct is not None
            ]
        ),
        "effective_outcome_minutes": _summary(
            [row.effective_outcome_minutes for row in accepted_rows]
        ),
        "acceptance_or_exclusion_reasons": dict(sorted(reasons.items())),
    }


def _ranks(values: Sequence[float]) -> list[float]:
    indexed = sorted(enumerate(values), key=lambda item: (item[1], item[0]))
    result = [0.0] * len(values)
    cursor = 0
    while cursor < len(indexed):
        end = cursor + 1
        while end < len(indexed) and indexed[end][1] == indexed[cursor][1]:
            end += 1
        rank = (cursor + 1 + end) / 2.0
        for index, _ in indexed[cursor:end]:
            result[index] = rank
        cursor = end
    return result


def pearson(x: Sequence[float], y: Sequence[float]) -> float | None:
    if len(x) != len(y) or len(x) < 3:
        return None
    x_mean = statistics.fmean(x)
    y_mean = statistics.fmean(y)
    numerator = sum(
        (x_value - x_mean) * (y_value - y_mean) for x_value, y_value in zip(x, y)
    )
    x_scale = math.sqrt(sum((value - x_mean) ** 2 for value in x))
    y_scale = math.sqrt(sum((value - y_mean) ** 2 for value in y))
    if x_scale <= 0 or y_scale <= 0:
        return None
    return numerator / (x_scale * y_scale)


def correlation(x: Sequence[float], y: Sequence[float]) -> dict:
    if len(x) != len(y):
        raise ValueError("correlation inputs must have equal length")
    return {
        "n": len(x),
        "pearson_r": (
            round(value, 4) if (value := pearson(x, y)) is not None else None
        ),
        "spearman_rho": (
            round(value, 4)
            if (value := pearson(_ranks(x), _ranks(y))) is not None
            else None
        ),
    }

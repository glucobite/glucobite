"""Leakage-safe observational data contract for Model B M0.

This module constructs no dose recommendation and fits no model.  It only
answers whether an observed ``meal -> delivered dose -> CGM outcome`` episode
is measurable with information that would have existed at the dose decision.

The delivered dose is an *observed action*, not a counterfactual optimum.
Nothing in this contract can establish that a different dose would improve the
outcome; that requires simulation or prospective evidence.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import math
import statistics
from typing import Mapping, Sequence

from services.cgm_backtest import RAPID_RATE_MMOL_PER_MIN, linear_slope
from services.cgm_data_contract import (
    CgmDataContract,
    ContractReading,
    SourceDecision,
)
# ⭐ B7 (2. 10. 2026): GLOBÁLNÍ VERZE parametrů IOB (= hodnoty před B7, `iob_service.INSULIN_SUBTYPE_PARAMS`) — vědomě, výzkumný model / featury natrénovaného bundlu; ⛔ ne per-uživatelské `user_iob_settings` (runbook B7.5).
from services.iob_service import _get_iob_params_for_subtype, _iob_fraction_biexp
from services.model_a_features import (
    FeatureResult,
    feature_vector_from_history,
    features_at,
)
from services.public_data import PublicSubject


MODEL_B_CONTRACT_VERSION = "model-b-contract-v2-causal-reconstruction"
OUTCOME_DEFINITION_VERSION = "postmeal-tir-60-240-v2-reconstructed"


@dataclass(frozen=True)
class ModelBContractConfig:
    """Frozen M0 rules; changing any field requires a new contract version."""

    feature_lookback: timedelta = timedelta(minutes=30)
    iob_lookback: timedelta = timedelta(minutes=300)
    outcome_start: timedelta = timedelta(minutes=60)
    outcome_end: timedelta = timedelta(minutes=240)
    safety_start: timedelta = timedelta(0)
    target_low_mmol: float = 3.9
    target_high_mmol: float = 10.0
    level2_hypo_mmol: float = 3.0
    minimum_outcome_coverage_pct: float = 75.0
    reconstructed_minimum_outcome_coverage_pct: float = 60.0
    reconstructed_minimum_outcome_real_points: int = 8
    reconstructed_minimum_safety_real_points: int = 10
    minimum_hypo_duration: timedelta = timedelta(minutes=15)
    rapid_rate_mmol_per_min: float = RAPID_RATE_MMOL_PER_MIN
    reconstruct_iob_from_delivery_time: bool = False
    reconstruct_cgm_from_past_only: bool = False
    reconstruct_outcome_window: bool = False


@dataclass(frozen=True)
class ObservedMealAction:
    """One explicitly paired carbohydrate event and delivered bolus action."""

    subject_key: str
    event_id: str
    action_id: str
    meal_at: datetime
    meal_available_at: datetime
    dose_at: datetime
    carbs_g: float
    dose_units: float
    source_dataset: str
    food_dose_units: float | None = None
    correction_dose_units: float | None = None
    carbs_source: str = "observed"
    carbs_confidence: str | None = None


@dataclass(frozen=True)
class ModelBEpisode:
    subject_key: str
    event_id: str
    action_id: str
    source_dataset: str
    meal_at: datetime
    decision_at: datetime
    feature_window_start: datetime
    outcome_window_start: datetime
    outcome_window_end: datetime
    carbs_g: float
    carbs_source: str
    carbs_confidence: str | None
    dose_units: float
    eligible: bool
    clean_observational_triple: bool
    reason: str
    reconstruction_flags: tuple[str, ...]
    iob_provenance: str
    cgm_feature_provenance: str
    outcome_provenance: str
    causal_iob_units: float | None
    cgm_at_decision_mmol: float | None
    cgm_slope_mmol_per_min: float | None
    outcome_tir_pct: float | None
    outcome_coverage_pct: float | None
    outcome_point_count: int
    postmeal_hypo_l1: bool | None
    postmeal_hypo_l2: bool | None
    postmeal_rapid_change: bool | None
    next_meal_confounder: bool
    later_bolus_confounder: bool
    time_of_day: str


def _time_of_day(at: datetime, timezone_name: str) -> str:
    from zoneinfo import ZoneInfo

    hour = at.astimezone(ZoneInfo(timezone_name)).hour
    if 4 <= hour < 10:
        return "morning"
    if 10 <= hour < 16:
        return "midday"
    if 16 <= hour < 22:
        return "evening"
    return "night"


def _causal_iob_at(
    subject: PublicSubject,
    at: datetime,
    *,
    config: ModelBContractConfig,
) -> float | None:
    """Reconstruct IOB strictly before the observed action at ``at``."""

    if not any(
        interval.covers_iob_at(at, dia=config.iob_lookback)
        for interval in subject.insulin_coverage
    ):
        return None
    start = at - config.iob_lookback
    if (
        not config.reconstruct_iob_from_delivery_time
        and any(
            start < event.timestamp < at and event.available_at > at
            for event in subject.insulin
        )
    ):
        # A later backfill proves that the point-in-time event stream was
        # incomplete, even though the final export contains the dose.
        return None
    total = 0.0
    for event in subject.insulin:
        if not (
            start < event.timestamp < at
            and (
                config.reconstruct_iob_from_delivery_time
                or event.available_at <= at
            )
        ):
            continue
        params = _get_iob_params_for_subtype(event.insulin_subtype)
        age_minutes = (at - event.timestamp).total_seconds() / 60.0
        if not 0 <= age_minutes < params["dia"]:
            continue
        total += event.amount_units * _iob_fraction_biexp(
            age_minutes,
            params["dia"],
            params["peak"],
        )
    return round(total, 6)


def causal_iob_at(
    subject: PublicSubject,
    at: datetime,
    *,
    config: ModelBContractConfig | None = None,
) -> float | None:
    """Public entry point for the frozen point-in-time Model B IOB feature."""

    return _causal_iob_at(
        subject,
        at,
        config=config or ModelBContractConfig(),
    )


def _cadence(readings: Sequence[ContractReading], maximum_gap: timedelta) -> timedelta | None:
    gaps = [
        right.timestamp - left.timestamp
        for left, right in zip(readings, readings[1:])
        if timedelta(0) < right.timestamp - left.timestamp <= maximum_gap
    ]
    if not gaps:
        return None
    return timedelta(seconds=statistics.median(gap.total_seconds() for gap in gaps))


@dataclass(frozen=True)
class _WindowResult:
    readings: tuple[ContractReading, ...]
    coverage_pct: float
    reason: str
    real_point_count: int
    reconstructed: bool = False


def _continuous_window(
    readings: Sequence[ContractReading],
    *,
    start: datetime,
    end: datetime,
    maximum_gap: timedelta,
) -> _WindowResult:
    selected = tuple(item for item in readings if start <= item.timestamp <= end)
    cadence = _cadence(readings, maximum_gap)
    if not selected or cadence is None:
        return _WindowResult(
            selected,
            0.0,
            "outcome_cgm_unavailable",
            len(selected),
        )
    edge_tolerance = cadence / 2
    if (
        selected[0].timestamp - start > edge_tolerance
        or end - selected[-1].timestamp > edge_tolerance
    ):
        return _WindowResult(
            selected,
            0.0,
            "outcome_window_edges_uncovered",
            len(selected),
        )
    if any(
        right.timestamp - left.timestamp > maximum_gap
        for left, right in zip(selected, selected[1:])
    ):
        return _WindowResult(
            selected,
            0.0,
            "outcome_path_crosses_gap",
            len(selected),
        )
    expected = math.floor((end - start) / cadence) + 1
    coverage = min(100.0, 100.0 * len(selected) / expected) if expected else 0.0
    return _WindowResult(
        selected,
        round(coverage, 4),
        "available",
        len(selected),
    )


def _interpolated_boundary(
    readings: Sequence[ContractReading],
    *,
    at: datetime,
    maximum_gap: timedelta,
) -> ContractReading | None:
    left = [item for item in readings if item.timestamp <= at]
    right = [item for item in readings if item.timestamp >= at]
    if not left or not right:
        return None
    before = max(left, key=lambda item: (item.timestamp, str(item.reading_id)))
    after = min(right, key=lambda item: (item.timestamp, str(item.reading_id)))
    if before.timestamp == at:
        return before
    if after.timestamp == at:
        return after
    gap = after.timestamp - before.timestamp
    if gap <= timedelta(0) or gap > maximum_gap:
        return None
    ratio = (at - before.timestamp).total_seconds() / gap.total_seconds()
    return ContractReading(
        reading_id=f"model-b-outcome-boundary:{at.isoformat()}",
        value=before.value + ratio * (after.value - before.value),
        timestamp=at,
        available_at=max(before.available_at, after.available_at),
        source=before.source,
        source_family=before.source_family,
        sensor_key=before.sensor_key,
        session_id=before.session_id,
    )


def _reconstructed_window(
    readings: Sequence[ContractReading],
    *,
    start: datetime,
    end: datetime,
    maximum_gap: timedelta,
    minimum_real_points: int,
) -> _WindowResult:
    """Interpolate only bounded label-window edges; never bridge a real gap."""

    ordered = tuple(
        sorted(readings, key=lambda item: (item.timestamp, str(item.reading_id)))
    )
    local = tuple(
        item
        for item in ordered
        if start - maximum_gap <= item.timestamp <= end + maximum_gap
    )
    cadence = _cadence(local, maximum_gap)
    selected = tuple(item for item in ordered if start <= item.timestamp <= end)
    if cadence is None or len(selected) < minimum_real_points:
        return _WindowResult(
            selected,
            0.0,
            "outcome_reconstruction_real_points_below_minimum",
            len(selected),
            True,
        )
    start_reading = _interpolated_boundary(
        ordered,
        at=start,
        maximum_gap=maximum_gap,
    )
    end_reading = _interpolated_boundary(
        ordered,
        at=end,
        maximum_gap=maximum_gap,
    )
    if start_reading is None or end_reading is None:
        return _WindowResult(
            selected,
            0.0,
            "outcome_reconstruction_edges_unbracketed",
            len(selected),
            True,
        )
    path = tuple(
        sorted(
            {
                (item.timestamp, str(item.reading_id)): item
                for item in (start_reading, *selected, end_reading)
            }.values(),
            key=lambda item: (item.timestamp, str(item.reading_id)),
        )
    )
    if any(
        right.timestamp - left.timestamp > maximum_gap
        for left, right in zip(path, path[1:])
    ):
        return _WindowResult(
            selected,
            0.0,
            "outcome_reconstruction_path_crosses_gap",
            len(selected),
            True,
        )
    expected = math.floor((end - start) / cadence) + 1
    coverage = min(100.0, 100.0 * len(selected) / expected) if expected else 0.0
    return _WindowResult(
        path,
        round(coverage, 4),
        "available",
        len(selected),
        True,
    )


def _window_with_optional_reconstruction(
    readings: Sequence[ContractReading],
    *,
    start: datetime,
    end: datetime,
    maximum_gap: timedelta,
    config: ModelBContractConfig,
    minimum_real_points: int,
) -> _WindowResult:
    strict = _continuous_window(
        readings,
        start=start,
        end=end,
        maximum_gap=maximum_gap,
    )
    if (
        strict.reason == "available"
        and strict.coverage_pct >= config.minimum_outcome_coverage_pct
    ):
        return strict
    if not config.reconstruct_outcome_window:
        return strict
    return _reconstructed_window(
        readings,
        start=start,
        end=end,
        maximum_gap=maximum_gap,
        minimum_real_points=minimum_real_points,
    )


def _physical_source_decision(
    contract: CgmDataContract,
    at: datetime,
) -> SourceDecision:
    """Select a source from physical timestamps only, with per-source freshness."""

    latest_by_session: dict[str, ContractReading] = {}
    start = bisect_left(
        contract._timestamps,
        at - contract.config.session_gap,
    )
    end = bisect_right(contract._timestamps, at)
    for reading in contract.readings[start:end]:
        freshness = contract.config.path_gap_for(reading.source_family)
        if at - reading.timestamp > freshness:
            continue
        previous = latest_by_session.get(reading.session_id)
        if previous is None or (
            reading.timestamp,
            str(reading.reading_id),
        ) > (
            previous.timestamp,
            str(previous.reading_id),
        ):
            latest_by_session[reading.session_id] = reading
    candidates = tuple(
        sorted(
            latest_by_session.values(),
            key=lambda item: (
                item.timestamp,
                item.source,
                item.session_id,
                str(item.reading_id),
            ),
        )
    )
    if not candidates:
        return SourceDecision(at, None, "no_physical_past_candidate")
    if len(candidates) > 1:
        values = [item.value for item in candidates]
        if max(values) - min(values) > contract.config.conflict_delta_mmol:
            return SourceDecision(
                at,
                None,
                "concurrent_sensor_conflict",
                candidates,
            )
    selected = max(
        candidates,
        key=lambda item: (
            item.timestamp,
            item.source,
            item.session_id,
            str(item.reading_id),
        ),
    )
    return SourceDecision(
        at,
        selected,
        "model_b_physical_past_source",
        candidates,
    )


def _past_only_value(
    readings: Sequence[ContractReading],
    *,
    wanted: datetime,
    decision_at: datetime,
    maximum_gap: timedelta,
) -> tuple[float, str] | None:
    causal = tuple(item for item in readings if item.timestamp <= decision_at)
    left = [item for item in causal if item.timestamp <= wanted]
    if not left:
        return None
    before = max(left, key=lambda item: (item.timestamp, str(item.reading_id)))
    if before.timestamp == wanted:
        return before.value, "observed"
    right = [item for item in causal if item.timestamp >= wanted]
    if right:
        after = min(right, key=lambda item: (item.timestamp, str(item.reading_id)))
        gap = after.timestamp - before.timestamp
        if timedelta(0) < gap <= maximum_gap:
            ratio = (wanted - before.timestamp).total_seconds() / gap.total_seconds()
            return before.value + ratio * (after.value - before.value), "interpolated"
    if wanted - before.timestamp <= maximum_gap:
        return before.value, "carry_forward"
    return None


def _reconstructed_cgm_features(
    contract: CgmDataContract,
    at: datetime,
    *,
    lookback: timedelta,
) -> FeatureResult:
    """Build 5-minute lags from observed past only; no reading after ``at``."""

    decision = _physical_source_decision(contract, at)
    physical_anchor = decision.selected
    if physical_anchor is None:
        return FeatureResult(at, decision, None, decision.reason)
    maximum_gap = contract.config.path_gap_for(physical_anchor.source_family)
    history_start = bisect_left(
        contract._timestamps,
        at - lookback - maximum_gap,
    )
    history_end = bisect_right(contract._timestamps, at)
    history = tuple(
        item
        for item in contract.readings[history_start:history_end]
        if item.session_id == physical_anchor.session_id
    )
    real_in_lookback = {
        item.reading_id
        for item in history
        if at - lookback <= item.timestamp <= at
    }
    if len(real_in_lookback) < 2:
        return FeatureResult(
            at,
            SourceDecision(
                at,
                None,
                "reconstructed_cgm_real_points_below_minimum",
                decision.candidates,
            ),
            None,
            "reconstructed_cgm_real_points_below_minimum",
        )
    synthetic = []
    for lag_minutes in (30, 25, 20, 15, 10, 5, 0):
        wanted = at - timedelta(minutes=lag_minutes)
        value = _past_only_value(
            history,
            wanted=wanted,
            decision_at=at,
            maximum_gap=maximum_gap,
        )
        if value is None:
            return FeatureResult(
                at,
                SourceDecision(
                    at,
                    None,
                    "reconstructed_cgm_lag_unavailable",
                    decision.candidates,
                ),
                None,
                "reconstructed_cgm_lag_unavailable",
            )
        glucose, method = value
        synthetic.append(
            ContractReading(
                reading_id=(
                    f"model-b-cgm:{method}:{wanted.isoformat()}"
                ),
                value=glucose,
                timestamp=wanted,
                available_at=at,
                source=physical_anchor.source,
                source_family=physical_anchor.source_family,
                sensor_key=physical_anchor.sensor_key,
                session_id=physical_anchor.session_id,
            )
        )
    ordered = tuple(
        sorted(synthetic, key=lambda item: (item.timestamp, str(item.reading_id)))
    )
    anchor = ordered[-1]
    values = feature_vector_from_history(
        decision_at=at,
        anchor=anchor,
        history=ordered,
    )
    if values is None:
        return FeatureResult(
            at,
            SourceDecision(
                at,
                None,
                "reconstructed_cgm_vector_unavailable",
                decision.candidates,
            ),
            None,
            "reconstructed_cgm_vector_unavailable",
        )
    return FeatureResult(
        at,
        SourceDecision(
            at,
            anchor,
            "model_b_past_only_reconstruction",
            decision.candidates,
        ),
        values,
        "available",
    )


def _has_hypo_episode(
    readings: Sequence[ContractReading],
    *,
    threshold: float,
    minimum_duration: timedelta,
    maximum_gap: timedelta,
) -> bool:
    current: list[ContractReading] = []
    for reading in readings:
        if reading.value >= threshold:
            if (
                current
                and current[-1].timestamp - current[0].timestamp >= minimum_duration
            ):
                return True
            current = []
            continue
        if current and reading.timestamp - current[-1].timestamp > maximum_gap:
            if current[-1].timestamp - current[0].timestamp >= minimum_duration:
                return True
            current = []
        current.append(reading)
    return bool(
        current
        and current[-1].timestamp - current[0].timestamp >= minimum_duration
    )


def _has_rapid_change(
    readings: Sequence[ContractReading],
    *,
    threshold: float,
) -> bool:
    for anchor in readings:
        history = [
            item
            for item in readings
            if anchor.timestamp - timedelta(minutes=30)
            <= item.timestamp
            <= anchor.timestamp
        ]
        slope = linear_slope(history)
        if slope is not None and abs(slope) >= threshold:
            return True
    return False


def evaluate_observed_episode(
    action: ObservedMealAction,
    subject: PublicSubject,
    *,
    all_meal_times: Sequence[datetime],
    config: ModelBContractConfig | None = None,
    feature_contract: CgmDataContract | None = None,
    readings_by_session: Mapping[str, Sequence[ContractReading]] | None = None,
) -> ModelBEpisode:
    """Evaluate one observed action without assigning it causal benefit."""

    cfg = config or ModelBContractConfig()
    outcome_start = action.meal_at + cfg.outcome_start
    outcome_end = action.meal_at + cfg.outcome_end
    time_band = _time_of_day(action.meal_at, subject.timezone_name)
    base = {
        "subject_key": action.subject_key,
        "event_id": action.event_id,
        "action_id": action.action_id,
        "source_dataset": action.source_dataset,
        "meal_at": action.meal_at,
        "decision_at": action.dose_at,
        "feature_window_start": action.dose_at - cfg.feature_lookback,
        "outcome_window_start": outcome_start,
        "outcome_window_end": outcome_end,
        "carbs_g": action.carbs_g,
        "carbs_source": action.carbs_source,
        "carbs_confidence": action.carbs_confidence,
        "dose_units": action.dose_units,
        "next_meal_confounder": any(
            action.meal_at < value <= outcome_end
            for value in all_meal_times
        ),
        "later_bolus_confounder": any(
            event.delivery_kind == "bolus"
            and action.dose_at < event.timestamp <= outcome_end
            for event in subject.insulin
        ),
        "time_of_day": time_band,
    }

    def unavailable(reason: str, **values) -> ModelBEpisode:
        payload = {
            **base,
            "eligible": False,
            "clean_observational_triple": False,
            "reason": reason,
            "reconstruction_flags": (),
            "iob_provenance": "unavailable",
            "cgm_feature_provenance": "unavailable",
            "outcome_provenance": "unavailable",
            "causal_iob_units": None,
            "cgm_at_decision_mmol": None,
            "cgm_slope_mmol_per_min": None,
            "outcome_tir_pct": None,
            "outcome_coverage_pct": None,
            "outcome_point_count": 0,
            "postmeal_hypo_l1": None,
            "postmeal_hypo_l2": None,
            "postmeal_rapid_change": None,
            **values,
        }
        return ModelBEpisode(**payload)

    if not (
        math.isfinite(action.carbs_g)
        and action.carbs_g > 0
        and math.isfinite(action.dose_units)
        and action.dose_units > 0
    ):
        return unavailable("invalid_carbs_or_dose")
    if action.meal_available_at > action.dose_at:
        return unavailable("carbs_not_available_at_decision")

    feature_contract = feature_contract or CgmDataContract(subject.cgm)
    feature_result = features_at(
        feature_contract,
        action.dose_at,
        lookback=cfg.feature_lookback,
    )
    reconstruction_flags: list[str] = []
    cgm_provenance = "measured"
    if (
        (not feature_result.available or feature_result.decision.selected is None)
        and cfg.reconstruct_cgm_from_past_only
    ):
        feature_result = _reconstructed_cgm_features(
            feature_contract,
            action.dose_at,
            lookback=cfg.feature_lookback,
        )
        if feature_result.available and feature_result.decision.selected is not None:
            reconstruction_flags.append("cgm_past_only")
            cgm_provenance = "ai_reconstructed"
    if not feature_result.available or feature_result.decision.selected is None:
        return unavailable(
            feature_result.reason,
            reconstruction_flags=tuple(reconstruction_flags),
            cgm_feature_provenance=cgm_provenance,
        )

    strict_iob = _causal_iob_at(
        subject,
        action.dose_at,
        config=replace(cfg, reconstruct_iob_from_delivery_time=False),
    )
    iob = strict_iob
    iob_provenance = "measured"
    if iob is None and cfg.reconstruct_iob_from_delivery_time:
        iob = _causal_iob_at(subject, action.dose_at, config=cfg)
        if iob is not None:
            reconstruction_flags.append("iob_delivery_time")
            iob_provenance = "ai_reconstructed"
    if iob is None:
        return unavailable(
            "causal_iob_stream_not_fully_covered",
            reconstruction_flags=tuple(reconstruction_flags),
            iob_provenance="unavailable",
            cgm_feature_provenance=cgm_provenance,
            cgm_at_decision_mmol=feature_result.values[0],
            cgm_slope_mmol_per_min=feature_result.values[7],
        )

    anchor = feature_result.decision.selected
    same_session = tuple(
        readings_by_session.get(anchor.session_id, ())
        if readings_by_session is not None
        else (
            item
            for item in feature_contract.readings
            if item.session_id == anchor.session_id
        )
    )
    maximum_gap = feature_contract.config.path_gap_for(anchor.source_family)
    safety = _window_with_optional_reconstruction(
        same_session,
        start=action.meal_at + cfg.safety_start,
        end=outcome_end,
        maximum_gap=maximum_gap,
        config=cfg,
        minimum_real_points=cfg.reconstructed_minimum_safety_real_points,
    )
    if safety.reconstructed:
        reconstruction_flags.append("outcome_window")
    outcome_provenance = (
        "ai_reconstructed" if safety.reconstructed else "measured"
    )
    if safety.reason != "available":
        return unavailable(
            f"safety_{safety.reason}",
            reconstruction_flags=tuple(dict.fromkeys(reconstruction_flags)),
            iob_provenance=iob_provenance,
            cgm_feature_provenance=cgm_provenance,
            outcome_provenance=outcome_provenance,
            causal_iob_units=iob,
            cgm_at_decision_mmol=feature_result.values[0],
            cgm_slope_mmol_per_min=feature_result.values[7],
            outcome_coverage_pct=safety.coverage_pct,
            outcome_point_count=safety.real_point_count,
        )
    safety_minimum = (
        cfg.reconstructed_minimum_outcome_coverage_pct
        if safety.reconstructed
        else cfg.minimum_outcome_coverage_pct
    )
    if safety.coverage_pct < safety_minimum:
        return unavailable(
            "safety_coverage_below_minimum",
            reconstruction_flags=tuple(dict.fromkeys(reconstruction_flags)),
            iob_provenance=iob_provenance,
            cgm_feature_provenance=cgm_provenance,
            outcome_provenance=outcome_provenance,
            causal_iob_units=iob,
            cgm_at_decision_mmol=feature_result.values[0],
            cgm_slope_mmol_per_min=feature_result.values[7],
            outcome_coverage_pct=safety.coverage_pct,
            outcome_point_count=safety.real_point_count,
        )
    outcome = _window_with_optional_reconstruction(
        same_session,
        start=outcome_start,
        end=outcome_end,
        maximum_gap=maximum_gap,
        config=cfg,
        minimum_real_points=cfg.reconstructed_minimum_outcome_real_points,
    )
    if outcome.reconstructed and "outcome_window" not in reconstruction_flags:
        reconstruction_flags.append("outcome_window")
    outcome_provenance = (
        "ai_reconstructed"
        if safety.reconstructed or outcome.reconstructed
        else "measured"
    )
    if outcome.reason != "available":
        return unavailable(
            outcome.reason,
            reconstruction_flags=tuple(dict.fromkeys(reconstruction_flags)),
            iob_provenance=iob_provenance,
            cgm_feature_provenance=cgm_provenance,
            outcome_provenance=outcome_provenance,
            causal_iob_units=iob,
            cgm_at_decision_mmol=feature_result.values[0],
            cgm_slope_mmol_per_min=feature_result.values[7],
            outcome_coverage_pct=outcome.coverage_pct,
            outcome_point_count=outcome.real_point_count,
        )
    outcome_minimum = (
        cfg.reconstructed_minimum_outcome_coverage_pct
        if outcome.reconstructed
        else cfg.minimum_outcome_coverage_pct
    )
    if outcome.coverage_pct < outcome_minimum:
        return unavailable(
            "outcome_coverage_below_minimum",
            reconstruction_flags=tuple(dict.fromkeys(reconstruction_flags)),
            iob_provenance=iob_provenance,
            cgm_feature_provenance=cgm_provenance,
            outcome_provenance=outcome_provenance,
            causal_iob_units=iob,
            cgm_at_decision_mmol=feature_result.values[0],
            cgm_slope_mmol_per_min=feature_result.values[7],
            outcome_coverage_pct=outcome.coverage_pct,
            outcome_point_count=outcome.real_point_count,
        )

    tir = 100.0 * sum(
        cfg.target_low_mmol <= item.value <= cfg.target_high_mmol
        for item in outcome.readings
    ) / len(outcome.readings)
    l1 = _has_hypo_episode(
        safety.readings,
        threshold=cfg.target_low_mmol,
        minimum_duration=cfg.minimum_hypo_duration,
        maximum_gap=maximum_gap,
    )
    l2 = _has_hypo_episode(
        safety.readings,
        threshold=cfg.level2_hypo_mmol,
        minimum_duration=cfg.minimum_hypo_duration,
        maximum_gap=maximum_gap,
    )
    rapid = _has_rapid_change(
        safety.readings,
        threshold=cfg.rapid_rate_mmol_per_min,
    )
    confounded = base["next_meal_confounder"] or base["later_bolus_confounder"]
    return ModelBEpisode(
        **base,
        eligible=True,
        clean_observational_triple=not confounded,
        reason="available_confounded" if confounded else "clean_observational_triple",
        reconstruction_flags=tuple(dict.fromkeys(reconstruction_flags)),
        iob_provenance=iob_provenance,
        cgm_feature_provenance=cgm_provenance,
        outcome_provenance=outcome_provenance,
        causal_iob_units=iob,
        cgm_at_decision_mmol=round(float(feature_result.values[0]), 6),
        cgm_slope_mmol_per_min=round(float(feature_result.values[7]), 9),
        outcome_tir_pct=round(tir, 4),
        outcome_coverage_pct=outcome.coverage_pct,
        outcome_point_count=outcome.real_point_count,
        postmeal_hypo_l1=l1,
        postmeal_hypo_l2=l2,
        postmeal_rapid_change=rapid,
    )


def independent_episode_block_count(episodes: Sequence[ModelBEpisode]) -> int:
    """Count connected raw-data windows, not overlapping meal rows."""

    by_subject: dict[str, list[ModelBEpisode]] = {}
    for episode in episodes:
        by_subject.setdefault(episode.subject_key, []).append(episode)
    blocks = 0
    for values in by_subject.values():
        ordered = sorted(values, key=lambda item: (item.feature_window_start, item.event_id))
        current_end: datetime | None = None
        for episode in ordered:
            if current_end is None or episode.feature_window_start > current_end:
                blocks += 1
                current_end = episode.outcome_window_end
            else:
                current_end = max(current_end, episode.outcome_window_end)
    return blocks

"""Leakage-safe data contract for Model C dose-to-L2 risk.

Model C is independent of the Model B meal pipeline.  Carbohydrates are not a
required input.  Every feature is available at the physical dose time ``t``;
the gap-aware L2 outcome is observed only after ``t`` and is never reused as a
feature.

This module builds training examples only.  It does not recommend a dose,
produce a user-visible warning, or establish that a dose caused a later hypo.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from typing import Sequence

import numpy as np

from services.cgm_data_contract import CgmDataContract
# ⭐ B7 (2. 10. 2026): GLOBÁLNÍ VERZE parametrů IOB (= hodnoty před B7, `iob_service.INSULIN_SUBTYPE_PARAMS`) — vědomě, výzkumný model / featury natrénovaného bundlu; ⛔ ne per-uživatelské `user_iob_settings` (runbook B7.5).
from services.iob_service import _get_iob_params_for_subtype, _iob_fraction_biexp
from services.model_a_features import FEATURE_VERSION as MODEL_A_FEATURE_VERSION
from services.model_a_features import features_at
from services.public_data import PublicSubject


MODEL_C_CONTRACT_VERSION = "model-c-contract-v1-dose-l2-240"
# V6-A / INT07 (2026-09-26): v2 = jediná definice labelu pro přísnou cestu
# (evaluate_dose_action) i hustý builder (model_c_risk): celých >= 15 min pod
# 3,0 mmol/l musí ležet UVNITŘ okna (dávka, dávka + 240 min]. Potvrzení běhu
# se nikdy nepůjčuje z doby za hranicí. Přísná cesta to tak dělala už ve v1;
# změnil se hustý builder ⇒ nová verze, staré výstupy/cache (klíč nese verzi)
# se nepřepisují. Historická v1 zůstává jen jako rodokmen zmrazených M2/M3.
MODEL_C_LABEL_VERSION = "l2-below3-15m-complete-within240-v2"
MODEL_C_HISTORICAL_LABEL_VERSION_V1 = "l2-below3-15m-within240-v1"


def require_historical_label_lineage(protocol: str) -> None:
    """V6-Z (Předat V6-A 1 a 3): zmrazený protokol patří k labelu v1.

    Opravený label (v2) nesmí potichu zdědit autoritu historického protokolu
    (M2 sealed holdout, noční potvrzení kohort) ani přepsat jeho výsledky ⇒
    ``RuntimeError`` dřív, než se otevřou data. Nové hodnocení s v2 = nový,
    předem zmrazený protokol (stejná pojistka jako M3 v V6-A).
    """
    if MODEL_C_LABEL_VERSION != MODEL_C_HISTORICAL_LABEL_VERSION_V1:
        raise RuntimeError(
            f"Historical {protocol} protocol was frozen with label "
            f"{MODEL_C_HISTORICAL_LABEL_VERSION_V1}; current label "
            f"{MODEL_C_LABEL_VERSION} needs a reviewed new lineage. "
            "Data remains closed."
        )
L2_THRESHOLD_MMOL = 3.0
MINIMUM_L2_DURATION = timedelta(minutes=15)
FEATURE_LOOKBACK = timedelta(minutes=30)
IOB_LOOKBACK = timedelta(minutes=300)
OUTCOME_HORIZON = timedelta(minutes=240)
DEFAULT_MAXIMUM_GAP = timedelta(minutes=10)
DEFAULT_EDGE_TOLERANCE = timedelta(minutes=3)
INDEPENDENT_WINDOW = OUTCOME_HORIZON
UTC = timezone.utc


@dataclass(frozen=True)
class ModelCContractConfig:
    feature_lookback: timedelta = FEATURE_LOOKBACK
    iob_lookback: timedelta = IOB_LOOKBACK
    outcome_horizon: timedelta = OUTCOME_HORIZON
    l2_threshold_mmol: float = L2_THRESHOLD_MMOL
    minimum_l2_duration: timedelta = MINIMUM_L2_DURATION
    maximum_dense_cgm_gap: timedelta = DEFAULT_MAXIMUM_GAP
    dense_edge_tolerance: timedelta = DEFAULT_EDGE_TOLERANCE
    independent_window: timedelta = INDEPENDENT_WINDOW


@dataclass(frozen=True)
class DoseAction:
    subject_key: str
    action_id: str
    dose_at: datetime
    available_at: datetime
    amount_units: float
    insulin_subtype: str
    source_dataset: str


@dataclass(frozen=True)
class LowRun:
    start: datetime
    end: datetime
    duration_minutes: float
    minimum_value_mmol: float
    point_count: int
    pre_gap_minutes: float | None
    post_gap_minutes: float | None
    left_boundary_truncated: bool
    right_boundary_truncated: bool

    @property
    def boundary_truncated(self) -> bool:
        return self.left_boundary_truncated or self.right_boundary_truncated


@dataclass(frozen=True)
class LowRunAudit:
    confirmed: tuple[LowRun, ...]
    short_fragments: tuple[LowRun, ...]
    ambiguous_short_fragments: tuple[LowRun, ...]


@dataclass(frozen=True)
class ModelCExample:
    subject_key: str
    action_id: str
    source_dataset: str
    decision_at: datetime
    outcome_end: datetime
    dose_units: float
    eligible: bool
    reason: str
    label_l2: bool | None
    positive_episode_count: int
    causal_iob_units: float | None
    cgm_feature_values: tuple[float, ...] | None
    cgm_feature_version: str
    later_dose_confounder: bool
    outcome_point_count: int


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(UTC)


def _to_utc_datetime(value: np.datetime64) -> datetime:
    nanoseconds = int(value.astype("datetime64[ns]").astype(np.int64))
    return datetime.fromtimestamp(nanoseconds / 1_000_000_000, tz=UTC)


def detect_low_runs(
    timestamps: Sequence[datetime] | np.ndarray,
    values_mmol: Sequence[float] | np.ndarray,
    *,
    threshold_mmol: float = L2_THRESHOLD_MMOL,
    minimum_duration: timedelta = MINIMUM_L2_DURATION,
    maximum_gap: timedelta = DEFAULT_MAXIMUM_GAP,
) -> LowRunAudit:
    """Detect observed continuous L2 runs without bridging a CGM gap."""

    if len(timestamps) != len(values_mmol):
        raise ValueError("timestamps and values must have equal length")
    if len(timestamps) == 0:
        return LowRunAudit((), (), ())
    if isinstance(timestamps, np.ndarray) and np.issubdtype(
        timestamps.dtype,
        np.datetime64,
    ):
        times_ns = timestamps.astype("datetime64[ns]").astype(np.int64)
    else:
        times_ns = np.asarray(
            [
                int(_aware_utc(value).timestamp() * 1_000_000_000)
                for value in timestamps
            ],
            dtype=np.int64,
        )
    values = np.asarray(values_mmol, dtype=np.float64)
    valid = np.isfinite(values) & (times_ns != np.iinfo(np.int64).min)
    times_ns = times_ns[valid]
    values = values[valid]
    if times_ns.size == 0:
        return LowRunAudit((), (), ())
    if np.any(np.diff(times_ns) < 0):
        raise ValueError("CGM timestamps must be sorted")

    gap_ns = int(maximum_gap.total_seconds() * 1_000_000_000)
    minimum_ns = int(minimum_duration.total_seconds() * 1_000_000_000)
    below = values < threshold_mmol
    boundaries = (
        np.flatnonzero((below[1:] != below[:-1]) | (np.diff(times_ns) > gap_ns)) + 1
    )
    starts = np.concatenate((np.array([0], dtype=np.int64), boundaries))
    ends = np.concatenate((boundaries, np.array([len(values)], dtype=np.int64)))
    confirmed: list[LowRun] = []
    short: list[LowRun] = []
    ambiguous: list[LowRun] = []
    for start_index, end_index in zip(starts, ends):
        start_index = int(start_index)
        end_index = int(end_index)
        if not below[start_index]:
            continue
        last_index = end_index - 1
        duration_ns = int(times_ns[last_index] - times_ns[start_index])
        pre_gap = (
            None
            if start_index == 0
            else (times_ns[start_index] - times_ns[start_index - 1]) / 60_000_000_000
        )
        post_gap = (
            None
            if end_index == len(values)
            else (times_ns[end_index] - times_ns[last_index]) / 60_000_000_000
        )
        maximum_gap_minutes = maximum_gap.total_seconds() / 60.0
        run = LowRun(
            start=_to_utc_datetime(np.datetime64(int(times_ns[start_index]), "ns")),
            end=_to_utc_datetime(np.datetime64(int(times_ns[last_index]), "ns")),
            duration_minutes=round(duration_ns / 60_000_000_000, 6),
            minimum_value_mmol=round(
                float(np.min(values[start_index:end_index])),
                6,
            ),
            point_count=end_index - start_index,
            pre_gap_minutes=round(float(pre_gap), 6) if pre_gap is not None else None,
            post_gap_minutes=(
                round(float(post_gap), 6) if post_gap is not None else None
            ),
            left_boundary_truncated=pre_gap is None or pre_gap > maximum_gap_minutes,
            right_boundary_truncated=post_gap is None or post_gap > maximum_gap_minutes,
        )
        if duration_ns >= minimum_ns:
            confirmed.append(run)
        else:
            short.append(run)
            if run.boundary_truncated:
                ambiguous.append(run)
    return LowRunAudit(tuple(confirmed), tuple(short), tuple(ambiguous))


def causal_iob_at(
    subject: PublicSubject,
    at: datetime,
    *,
    config: ModelCContractConfig | None = None,
) -> float | None:
    """Reconstruct IOB from physical doses strictly before ``at``."""

    cfg = config or ModelCContractConfig()
    decision_at = _aware_utc(at)
    if not any(
        interval.covers_iob_at(decision_at, dia=cfg.iob_lookback)
        for interval in subject.insulin_coverage
    ):
        return None
    start = decision_at - cfg.iob_lookback
    total = 0.0
    for event in subject.insulin:
        if not (start < event.timestamp < decision_at):
            continue
        params = _get_iob_params_for_subtype(event.insulin_subtype)
        age_minutes = (decision_at - event.timestamp).total_seconds() / 60.0
        if not 0 <= age_minutes < params["dia"]:
            continue
        total += event.amount_units * _iob_fraction_biexp(
            age_minutes,
            params["dia"],
            params["peak"],
        )
    return round(total, 6)


def evaluate_dose_action(
    action: DoseAction,
    subject: PublicSubject,
    *,
    cgm_contract: CgmDataContract | None = None,
    all_dose_times: Sequence[datetime] = (),
    config: ModelCContractConfig | None = None,
) -> ModelCExample:
    """Build one strict, fully observed dose-to-L2 example."""

    cfg = config or ModelCContractConfig()
    dose_at = _aware_utc(action.dose_at)
    outcome_end = dose_at + cfg.outcome_horizon
    base = {
        "subject_key": action.subject_key,
        "action_id": action.action_id,
        "source_dataset": action.source_dataset,
        "decision_at": dose_at,
        "outcome_end": outcome_end,
        "dose_units": action.amount_units,
        "cgm_feature_version": MODEL_A_FEATURE_VERSION,
        "later_dose_confounder": any(
            dose_at < _aware_utc(value) <= outcome_end for value in all_dose_times
        ),
    }

    def unavailable(reason: str, **values) -> ModelCExample:
        payload = {
            **base,
            "eligible": False,
            "reason": reason,
            "label_l2": None,
            "positive_episode_count": 0,
            "causal_iob_units": None,
            "cgm_feature_values": None,
            "outcome_point_count": 0,
        }
        payload.update(values)
        return ModelCExample(**payload)

    if (
        not math.isfinite(action.amount_units)
        or action.amount_units <= 0
        or _aware_utc(action.available_at) > dose_at
    ):
        return unavailable("invalid_or_unavailable_dose")
    contract = cgm_contract or CgmDataContract(subject.cgm)
    feature_result = features_at(contract, dose_at, lookback=cfg.feature_lookback)
    if not feature_result.available or feature_result.decision.selected is None:
        return unavailable(feature_result.reason)
    iob = causal_iob_at(subject, dose_at, config=cfg)
    if iob is None:
        return unavailable(
            "causal_iob_stream_not_fully_covered",
            cgm_feature_values=feature_result.values,
        )
    anchor = feature_result.decision.selected
    same_session = tuple(
        item
        for item in contract.readings
        if item.session_id == anchor.session_id
        and dose_at <= item.timestamp <= outcome_end
    )
    maximum_gap = contract.config.path_gap_for(anchor.source_family)
    if not same_session:
        return unavailable(
            "outcome_cgm_unavailable",
            causal_iob_units=iob,
            cgm_feature_values=feature_result.values,
        )
    if same_session[0].timestamp - dose_at > maximum_gap / 2:
        return unavailable(
            "outcome_start_uncovered",
            causal_iob_units=iob,
            cgm_feature_values=feature_result.values,
            outcome_point_count=len(same_session),
        )
    if outcome_end - same_session[-1].timestamp > maximum_gap / 2:
        return unavailable(
            "outcome_end_uncovered",
            causal_iob_units=iob,
            cgm_feature_values=feature_result.values,
            outcome_point_count=len(same_session),
        )
    if any(
        right.timestamp - left.timestamp > maximum_gap
        for left, right in zip(same_session, same_session[1:])
    ):
        return unavailable(
            "outcome_path_crosses_gap",
            causal_iob_units=iob,
            cgm_feature_values=feature_result.values,
            outcome_point_count=len(same_session),
        )
    low_audit = detect_low_runs(
        [item.timestamp for item in same_session],
        [item.value for item in same_session],
        threshold_mmol=cfg.l2_threshold_mmol,
        minimum_duration=cfg.minimum_l2_duration,
        maximum_gap=maximum_gap,
    )
    positives = [
        item for item in low_audit.confirmed if dose_at < item.start <= outcome_end
    ]
    return ModelCExample(
        **base,
        eligible=True,
        reason="available",
        label_l2=bool(positives),
        positive_episode_count=len(positives),
        causal_iob_units=iob,
        cgm_feature_values=feature_result.values,
        outcome_point_count=len(same_session),
    )


def _nearest_indices(
    sorted_times_ns: np.ndarray,
    targets_ns: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    right = np.searchsorted(sorted_times_ns, targets_ns, side="left")
    right_clipped = np.clip(right, 0, max(len(sorted_times_ns) - 1, 0))
    left_clipped = np.clip(right - 1, 0, max(len(sorted_times_ns) - 1, 0))
    right_distance = np.abs(sorted_times_ns[right_clipped] - targets_ns)
    left_distance = np.abs(sorted_times_ns[left_clipped] - targets_ns)
    choose_left = left_distance <= right_distance
    indices = np.where(choose_left, left_clipped, right_clipped)
    distances = np.where(choose_left, left_distance, right_distance)
    return indices, distances


def _greedy_independent_count(times_ns: np.ndarray, window_ns: int) -> int:
    count = 0
    next_allowed = np.iinfo(np.int64).min
    for value in times_ns:
        numeric = int(value)
        if numeric < next_allowed:
            continue
        count += 1
        next_allowed = numeric + window_ns
    return count


def audit_dense_dose_windows(
    *,
    cgm_times_ns: np.ndarray,
    cgm_values_mgdl: np.ndarray,
    dose_times_ns: np.ndarray,
    dose_amounts: np.ndarray,
    positive_window_mask: np.ndarray,
    config: ModelCContractConfig | None = None,
) -> dict[str, object]:
    """Vectorized public-data eligibility audit with Model A CGM lags.

    Inputs must already be sorted and deduplicated within one subject.  The
    function deliberately reports later-dose confounding instead of pretending
    that an observed dose caused the outcome.
    """

    cfg = config or ModelCContractConfig()
    cgm_times = np.asarray(cgm_times_ns, dtype=np.int64)
    cgm_values = np.asarray(cgm_values_mgdl, dtype=float)
    dose_times = np.asarray(dose_times_ns, dtype=np.int64)
    amounts = np.asarray(dose_amounts, dtype=float)
    positives = np.asarray(positive_window_mask, dtype=bool)
    if len(dose_times) != len(amounts) or len(dose_times) != len(positives):
        raise ValueError("dose arrays and positive_window_mask must align")
    if len(cgm_times) == 0 or len(dose_times) == 0:
        return {
            "candidate_dose_count": int(len(dose_times)),
            "clean_example_count": 0,
            "positive_clean_example_count": 0,
            "negative_clean_example_count": 0,
            "positive_rate_pct": 0.0,
            "negative_to_positive_ratio": None,
            "effective_independent_window_count": 0,
            "later_dose_confounder_count": 0,
            "later_dose_confounder_pct": 0.0,
            "exclusion_reasons": {
                "invalid_dose": 0,
                "required_model_a_cgm_lags_unavailable": 0,
                "causal_iob_stream_not_fully_covered": 0,
                "outcome_window_not_fully_observed": 0,
                "cgm_or_dose_stream_empty": int(len(dose_times)),
            },
            "positive_current_cgm_zone_counts": {},
        }

    valid_dose = np.isfinite(amounts) & (amounts > 0)
    lag_tolerance_ns = int(2.5 * 60 * 1_000_000_000)
    feature_ok = valid_dose.copy()
    anchor_indices = np.zeros(len(dose_times), dtype=np.int64)
    for lag_minutes in (0, 5, 10, 15, 20, 25, 30):
        targets = dose_times - int(lag_minutes * 60 * 1_000_000_000)
        indices, distances = _nearest_indices(cgm_times, targets)
        feature_ok &= distances <= lag_tolerance_ns
        if lag_minutes == 0:
            anchor_indices = indices

    lookback_ns = int(cfg.iob_lookback.total_seconds() * 1_000_000_000)
    iob_ok = dose_times - lookback_ns >= int(cgm_times[0])
    horizon_ns = int(cfg.outcome_horizon.total_seconds() * 1_000_000_000)
    edge_ns = int(cfg.dense_edge_tolerance.total_seconds() * 1_000_000_000)
    maximum_gap_ns = int(cfg.maximum_dense_cgm_gap.total_seconds() * 1_000_000_000)
    starts = np.searchsorted(cgm_times, dose_times, side="left")
    ends = np.searchsorted(cgm_times, dose_times + horizon_ns, side="right") - 1
    valid_edges = (starts < len(cgm_times)) & (ends >= starts)
    start_clipped = np.clip(starts, 0, len(cgm_times) - 1)
    end_clipped = np.clip(ends, 0, len(cgm_times) - 1)
    valid_edges &= cgm_times[start_clipped] - dose_times <= edge_ns
    valid_edges &= dose_times + horizon_ns - cgm_times[end_clipped] <= edge_ns

    bad_gap = np.diff(cgm_times) > maximum_gap_ns
    bad_gap_prefix = np.concatenate(
        (np.array([0], dtype=np.int64), np.cumsum(bad_gap, dtype=np.int64))
    )
    path_ok = valid_edges.copy()
    valid_index = np.flatnonzero(valid_edges)
    if valid_index.size:
        path_ok[valid_index] &= (
            bad_gap_prefix[end_clipped[valid_index]]
            - bad_gap_prefix[start_clipped[valid_index]]
            == 0
        )
    clean = valid_dose & feature_ok & iob_ok & path_ok
    clean_positive = clean & positives
    clean_negative = clean & ~positives

    next_indices = np.searchsorted(dose_times, dose_times, side="right")
    has_next = next_indices < len(dose_times)
    next_clipped = np.clip(next_indices, 0, len(dose_times) - 1)
    later_dose = has_next & (dose_times[next_clipped] <= dose_times + horizon_ns)
    clean_times = dose_times[clean]
    independent_count = _greedy_independent_count(
        clean_times,
        int(cfg.independent_window.total_seconds() * 1_000_000_000),
    )

    anchor_mmol = cgm_values[anchor_indices] / 18.0
    zone_names = np.full(len(dose_times), "above_10_0", dtype=object)
    zone_names[anchor_mmol < 10.0] = "5_5_to_9_99"
    zone_names[anchor_mmol < 5.5] = "3_9_to_5_49"
    zone_names[anchor_mmol < 3.9] = "below_3_9"
    zone_counts = {
        str(zone): int(np.sum(clean_positive & (zone_names == zone)))
        for zone in sorted(set(zone_names[clean_positive]))
    }
    exclusions = {
        "invalid_dose": int(np.sum(~valid_dose)),
        "required_model_a_cgm_lags_unavailable": int(
            np.sum(valid_dose & ~feature_ok)
        ),
        "causal_iob_stream_not_fully_covered": int(
            np.sum(valid_dose & feature_ok & ~iob_ok)
        ),
        "outcome_window_not_fully_observed": int(
            np.sum(valid_dose & feature_ok & iob_ok & ~path_ok)
        ),
    }
    return {
        "candidate_dose_count": int(len(dose_times)),
        "clean_example_count": int(np.sum(clean)),
        "positive_clean_example_count": int(np.sum(clean_positive)),
        "negative_clean_example_count": int(np.sum(clean_negative)),
        "positive_rate_pct": (
            round(100.0 * float(np.sum(clean_positive)) / float(np.sum(clean)), 6)
            if np.any(clean)
            else 0.0
        ),
        "negative_to_positive_ratio": (
            round(float(np.sum(clean_negative)) / float(np.sum(clean_positive)), 6)
            if np.any(clean_positive)
            else None
        ),
        "effective_independent_window_count": independent_count,
        "later_dose_confounder_count": int(np.sum(clean & later_dose)),
        "later_dose_confounder_pct": (
            round(100.0 * float(np.sum(clean & later_dose)) / float(np.sum(clean)), 6)
            if np.any(clean)
            else 0.0
        ),
        "exclusion_reasons": exclusions,
        "positive_current_cgm_zone_counts": zone_counts,
    }

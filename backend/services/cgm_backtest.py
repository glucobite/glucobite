"""Leakage-safe M1 backtest primitives for Model A.

The module deliberately contains no database access, serving code or user-facing
logic.  It builds causal ``CGM(t+30)`` samples on ``cgm-contract-v2``, freezes a
session-grouped rolling-origin split, evaluates the six M1 baselines and reports
block-bootstrap uncertainty.  The final holdout is represented in the split
manifest but is never evaluated here.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import math
import random
from typing import Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo

import numpy as np

from services.cgm_data_contract import (
    CONTRACT_VERSION,
    CgmDataContract,
    ContractConfig,
    ContractReading,
    RawCgmReading,
)


BACKTEST_VERSION = "m1-baseline-backtest-v2"
SPLIT_VERSION = "m1-split-manifest-v2"
UTC = timezone.utc

LOOKBACK = timedelta(minutes=30)
HORIZON = timedelta(minutes=30)
EMBARGO = LOOKBACK + HORIZON
LAG_MINUTES = (0, 5, 10, 15, 20, 25, 30)
LAG_TOLERANCE = timedelta(minutes=2, seconds=30)
RAPID_RATE_MMOL_PER_MIN = 0.10
HOLDOUT_FRACTION = 0.20
ROLLING_FOLDS = 4
MIN_INITIAL_TRAIN = timedelta(days=30)
MIN_COMPARABLE_COVERAGE_PCT = 80.0
M2_RAPID_CHANGE_DELTA_PCT = 10.0
MIN_M2_RAPID_SESSION_DAY_BLOCKS = 20
MIN_M2_VALIDATION_SAMPLES_PER_OBSERVED_SOURCE = 30


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _digest_lines(values: Iterable[str]) -> str:
    digest = sha256()
    for value in sorted(values):
        digest.update(value.encode("utf-8"))
        digest.update(b"\n")
    return f"sha256:{digest.hexdigest()}"


def _percent(numerator: int | float, denominator: int | float) -> float:
    return round(100.0 * numerator / denominator, 4) if denominator else 0.0


@dataclass(frozen=True)
class CgmSample:
    """One causal feature window and one observed same-session +30m label."""

    sample_id: str
    decision_at: datetime
    target_at: datetime
    anchor: ContractReading
    label: ContractReading
    history: tuple[ContractReading, ...]
    slope_mmol_per_min: float | None

    @property
    def session_id(self) -> str:
        return self.anchor.session_id

    @property
    def source(self) -> str:
        return self.anchor.source

    @property
    def source_family(self) -> str:
        return self.anchor.source_family

    @property
    def observed(self) -> float:
        return self.label.value

    @property
    def feature_start(self) -> datetime:
        return self.history[0].timestamp

    @property
    def raw_refs(self) -> frozenset[str]:
        readings = (*self.history, self.label)
        return frozenset(
            f"{item.session_id}|{item.reading_id}" for item in readings
        )

@dataclass(frozen=True)
class Prediction:
    baseline: str
    fold_id: str
    sample: CgmSample
    predicted: float


def _sample_id(
    decision_at: datetime,
    anchor: ContractReading,
    label: ContractReading,
    history: Sequence[ContractReading],
) -> str:
    payload = "|".join(
        [
            BACKTEST_VERSION,
            CONTRACT_VERSION,
            _iso(decision_at),
            anchor.session_id,
            str(anchor.reading_id),
            str(label.reading_id),
            ",".join(str(item.reading_id) for item in history),
        ]
    )
    return sha256(payload.encode("utf-8")).hexdigest()[:24]


def _history_is_continuous(
    history: Sequence[ContractReading],
    *,
    max_gap: timedelta = timedelta(minutes=10),
) -> bool:
    return bool(history) and all(
        right.timestamp - left.timestamp <= max_gap
        for left, right in zip(history, history[1:])
    )


def linear_slope(
    history: Sequence[ContractReading],
    *,
    minimum_points: int = 3,
    minimum_span: timedelta = timedelta(minutes=10),
) -> float | None:
    """OLS slope over actual UTC timestamps, with a frozen continuity guard."""

    if len(history) < minimum_points or not _history_is_continuous(history):
        return None
    if history[-1].timestamp - history[0].timestamp < minimum_span:
        return None
    origin = history[-1].timestamp
    xs = np.asarray(
        [(item.timestamp - origin).total_seconds() / 60.0 for item in history],
        dtype=float,
    )
    ys = np.asarray([item.value for item in history], dtype=float)
    centered = xs - xs.mean()
    denominator = float(centered @ centered)
    if denominator <= 0:
        return None
    return float(centered @ (ys - ys.mean()) / denominator)


def build_samples(
    raw_readings: Iterable[RawCgmReading],
    *,
    config: ContractConfig | None = None,
) -> tuple[CgmDataContract, tuple[CgmSample, ...], dict]:
    """Construct all valid causal M1 samples without opening any split."""

    cfg = config or ContractConfig()
    if cfg.label_horizon != HORIZON:
        raise ValueError("M1 v0 requires the frozen +30 minute label horizon")
    contract = CgmDataContract(raw_readings, config=cfg)
    by_session: dict[str, list[ContractReading]] = defaultdict(list)
    session_times: dict[str, list[datetime]] = {}
    for reading in contract.readings:
        by_session[reading.session_id].append(reading)
    for session_id, values in by_session.items():
        values.sort(key=lambda item: (item.timestamp, str(item.reading_id)))
        session_times[session_id] = [item.timestamp for item in values]

    label_reasons: Counter[str] = Counter()
    samples: list[CgmSample] = []
    decisions = [contract.select_source(at) for at in contract.decision_times()]
    for decision in decisions:
        label_result = contract.construct_label(decision)
        label_reasons[label_result.reason] += 1
        if decision.selected is None or label_result.reading is None:
            continue
        anchor = decision.selected
        session = by_session[anchor.session_id]
        timestamps = session_times[anchor.session_id]
        left = bisect_left(timestamps, decision.at - LOOKBACK)
        right = bisect_right(timestamps, decision.at)
        history = tuple(
            item
            for item in session[left:right]
            if item.available_at <= decision.at and item.timestamp <= anchor.timestamp
        )
        if not history or anchor not in history:
            raise AssertionError("selected anchor missing from its causal history")
        sample = CgmSample(
            sample_id=_sample_id(
                decision.at, anchor, label_result.reading, history
            ),
            decision_at=decision.at,
            target_at=decision.at + HORIZON,
            anchor=anchor,
            label=label_result.reading,
            history=history,
            slope_mmol_per_min=linear_slope(history),
        )
        samples.append(sample)

    samples.sort(key=lambda item: (item.decision_at, item.sample_id))
    if len({item.sample_id for item in samples}) != len(samples):
        raise AssertionError("sample IDs are not unique")
    diagnostics = {
        "contract_decision_times": len(decisions),
        "valid_samples": len(samples),
        "label_reasons": dict(sorted(label_reasons.items())),
        "history_rule": (
            "same selected sensor session; timestamp<=t; available_at<=t; "
            "last 30 minutes; no interpolation"
        ),
    }
    return contract, tuple(samples), diagnostics


def lag_vector(sample: CgmSample) -> tuple[float, ...] | None:
    """Return deterministic 0..30m CGM lags; missing lag means ridge abstains."""

    values: list[float] = []
    for lag in LAG_MINUTES:
        if lag == 0:
            values.append(sample.anchor.value)
            continue
        wanted = sample.decision_at - timedelta(minutes=lag)
        candidates = [
            item
            for item in sample.history
            if abs(item.timestamp - wanted) <= LAG_TOLERANCE
        ]
        if not candidates:
            return None
        selected = min(
            candidates,
            key=lambda item: (
                abs((item.timestamp - wanted).total_seconds()),
                -item.timestamp.timestamp(),
                str(item.reading_id),
            ),
        )
        values.append(selected.value)
    return tuple(values)


def _session_stats(samples: Sequence[CgmSample]) -> dict[str, dict]:
    grouped: dict[str, list[CgmSample]] = defaultdict(list)
    for sample in samples:
        grouped[sample.session_id].append(sample)
    result = {}
    for session_id, values in grouped.items():
        ordered = sorted(values, key=lambda item: item.decision_at)
        result[session_id] = {
            "session_id": session_id,
            "source": ordered[0].source,
            "sample_count": len(ordered),
            "feature_start": min(item.feature_start for item in ordered),
            "decision_start": ordered[0].decision_at,
            "decision_end": ordered[-1].decision_at,
            "raw_end": max(item.label.timestamp for item in ordered),
        }
    return result


def _contiguous_partitions(
    session_ids: Sequence[str],
    stats: Mapping[str, dict],
    requested: int,
) -> list[list[str]]:
    """Split ordered sessions into non-empty, sample-balanced contiguous blocks."""

    if not session_ids:
        return []
    count = min(requested, len(session_ids))
    remaining = list(session_ids)
    partitions: list[list[str]] = []
    for partition_index in range(count):
        blocks_left = count - partition_index
        if blocks_left == 1:
            partitions.append(remaining)
            break
        remaining_weight = sum(stats[item]["sample_count"] for item in remaining)
        target = remaining_weight / blocks_left
        block: list[str] = []
        weight = 0
        max_take = len(remaining) - (blocks_left - 1)
        while remaining and len(block) < max_take:
            candidate = remaining[0]
            candidate_weight = stats[candidate]["sample_count"]
            if block and weight + candidate_weight > target:
                break
            block.append(remaining.pop(0))
            weight += candidate_weight
        if not block:
            block.append(remaining.pop(0))
        partitions.append(block)
    return partitions


def _raw_ref_union(samples: Sequence[CgmSample]) -> set[str]:
    result: set[str] = set()
    for sample in samples:
        result.update(sample.raw_refs)
    return result


def build_split_manifest(
    samples: Sequence[CgmSample],
    *,
    dataset_fingerprint: str,
) -> dict:
    """Freeze session-closed final holdout and rolling development folds.

    Holdout closure expands backwards until every sensor session touching the
    final time block belongs wholly to holdout.  Development samples next to the
    boundary are purged by the full lookback+horizon embargo.
    """

    if not samples:
        raise ValueError("cannot split an empty sample set")
    ordered = sorted(samples, key=lambda item: (item.decision_at, item.sample_id))
    stats = _session_stats(ordered)
    start = ordered[0].decision_at
    end = ordered[-1].decision_at
    cutoff = start + (end - start) * (1.0 - HOLDOUT_FRACTION)

    holdout_sessions = {
        item.session_id for item in ordered if item.decision_at >= cutoff
    }
    if not holdout_sessions:
        holdout_sessions = {ordered[-1].session_id}
    while True:
        holdout_feature_start = min(
            stats[item]["feature_start"] for item in holdout_sessions
        )
        expanded = {
            session_id
            for session_id, values in stats.items()
            if values["raw_end"] >= holdout_feature_start
        }
        if expanded <= holdout_sessions:
            break
        holdout_sessions.update(expanded)

    holdout = [item for item in ordered if item.session_id in holdout_sessions]
    holdout_feature_start = min(item.feature_start for item in holdout)
    development_boundary = holdout_feature_start - EMBARGO
    development = [
        item
        for item in ordered
        if item.session_id not in holdout_sessions
        and item.label.timestamp <= development_boundary
    ]
    development_sample_ids = {item.sample_id for item in development}
    purged = [
        item
        for item in ordered
        if item.session_id not in holdout_sessions
        and item.sample_id not in development_sample_ids
    ]
    if not development:
        raise ValueError("holdout closure/embargo left no development samples")

    dev_stats = _session_stats(development)
    initial_train_cutoff = development[0].decision_at + MIN_INITIAL_TRAIN
    validation_sessions = [
        session_id
        for session_id, values in sorted(
            dev_stats.items(), key=lambda item: (item[1]["decision_start"], item[0])
        )
        if values["decision_start"] >= initial_train_cutoff
    ]
    partitions = _contiguous_partitions(
        validation_sessions, dev_stats, ROLLING_FOLDS
    )
    folds: list[dict] = []
    assigned_validation: set[str] = set()
    for block in partitions:
        validation = [item for item in development if item.session_id in block]
        if not validation:
            continue
        validation_feature_start = min(item.feature_start for item in validation)
        train_boundary = validation_feature_start - EMBARGO
        train_session_ids = {
            session_id
            for session_id, values in dev_stats.items()
            if session_id not in block and values["raw_end"] <= train_boundary
        }
        train = [
            item
            for item in development
            if item.session_id in train_session_ids
            and item.label.timestamp <= train_boundary
        ]
        if not train:
            continue
        if train[-1].decision_at - train[0].decision_at < MIN_INITIAL_TRAIN:
            continue
        raw_overlap = _raw_ref_union(train) & _raw_ref_union(validation)
        session_overlap = {item.session_id for item in train} & set(block)
        if raw_overlap or session_overlap:
            raise AssertionError("leakage detected while constructing rolling fold")
        fold_id = f"fold-{len(folds) + 1}"
        assigned_validation.update(item.sample_id for item in validation)
        folds.append(
            {
                "fold_id": fold_id,
                "train_sample_ids": [item.sample_id for item in train],
                "validation_sample_ids": [item.sample_id for item in validation],
                "train_session_ids": sorted(train_session_ids),
                "validation_session_ids": sorted(block),
                "train_range": {
                    "from": _iso(train[0].decision_at),
                    "to": _iso(train[-1].decision_at),
                },
                "validation_range": {
                    "from": _iso(min(item.decision_at for item in validation)),
                    "to": _iso(max(item.decision_at for item in validation)),
                },
                "validation_feature_start": _iso(validation_feature_start),
                "embargo_boundary": _iso(train_boundary),
                "invariants": {
                    "session_overlap_count": 0,
                    "raw_cgm_ref_overlap_count": 0,
                    "train_strictly_precedes_validation_after_embargo": True,
                },
            }
        )
    if len(folds) < 2:
        raise ValueError("fewer than two valid rolling-origin folds")

    holdout_ids = [item.sample_id for item in holdout]
    fold_validation_ids = {
        sample_id
        for fold in folds
        for sample_id in fold["validation_sample_ids"]
    }
    if fold_validation_ids & set(holdout_ids):
        raise AssertionError("holdout was assigned to a development fold")

    manifest = {
        "metadata": {
            "split_version": SPLIT_VERSION,
            "backtest_version": BACKTEST_VERSION,
            "contract_version": CONTRACT_VERSION,
            "dataset_fingerprint": dataset_fingerprint,
            "deterministic": True,
        },
        "protocol": {
            "lookback_minutes": LOOKBACK.total_seconds() / 60,
            "horizon_minutes": HORIZON.total_seconds() / 60,
            "embargo_minutes": EMBARGO.total_seconds() / 60,
            "session_grouping": True,
            "raw_cgm_reuse_across_train_validation": False,
            "rolling_origin": True,
            "requested_folds": ROLLING_FOLDS,
            "actual_folds": len(folds),
            "minimum_initial_train_days": MIN_INITIAL_TRAIN.total_seconds() / 86400,
            "holdout_fraction_by_time": HOLDOUT_FRACTION,
            "holdout_session_closure": True,
        },
        "population": {
            "all_valid_sample_count": len(ordered),
            "development_eligible_count": len(development),
            "boundary_purged_count": len(purged),
            "rolling_validation_unique_count": len(fold_validation_ids),
            "rolling_validation_ids_sha256": _digest_lines(fold_validation_ids),
        },
        "folds": folds,
        "holdout": {
            "status": "SEALED",
            "opened": False,
            "metrics_computed": False,
            "label_values_in_manifest": False,
            "sample_count": len(holdout),
            "session_ids": sorted(holdout_sessions),
            "feature_block_from": _iso(holdout_feature_start),
            "decision_block_from": _iso(min(item.decision_at for item in holdout)),
            "decision_block_to": _iso(max(item.decision_at for item in holdout)),
            "sample_ids": holdout_ids,
            "sample_ids_sha256": _digest_lines(holdout_ids),
        },
        "invariants": {
            "holdout_disjoint_from_all_fold_validation": True,
            "all_folds_raw_cgm_disjoint": all(
                fold["invariants"]["raw_cgm_ref_overlap_count"] == 0
                for fold in folds
            ),
            "all_folds_session_disjoint": all(
                fold["invariants"]["session_overlap_count"] == 0
                for fold in folds
            ),
            "holdout_never_evaluated_by_this_harness": True,
        },
    }
    manifest_payload = json.dumps(
        manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    manifest["metadata"]["manifest_content_sha256"] = (
        f"sha256:{sha256(manifest_payload).hexdigest()}"
    )
    return manifest


def persistence_prediction(sample: CgmSample) -> float:
    return sample.anchor.value


def trend_prediction(sample: CgmSample) -> float | None:
    slope = sample.slope_mmol_per_min
    if slope is None:
        return None
    minutes = (sample.target_at - sample.anchor.timestamp).total_seconds() / 60.0
    return sample.anchor.value + slope * minutes


@dataclass(frozen=True)
class RidgeModel:
    mean_x: np.ndarray
    scale_x: np.ndarray
    coefficients: np.ndarray
    mean_y: float
    alpha: float

    def predict(self, vector: Sequence[float]) -> float:
        values = np.asarray(vector, dtype=float)
        return float(self.mean_y + ((values - self.mean_x) / self.scale_x) @ self.coefficients)


def fit_ridge(
    samples: Sequence[CgmSample],
    *,
    alpha: float = 1.0,
) -> RidgeModel | None:
    rows = [(sample, lag_vector(sample)) for sample in samples]
    usable = [(sample, vector) for sample, vector in rows if vector is not None]
    if len(usable) < max(30, len(LAG_MINUTES) * 3):
        return None
    matrix = np.asarray([vector for _, vector in usable], dtype=float)
    targets = np.asarray([sample.observed for sample, _ in usable], dtype=float)
    mean_x = matrix.mean(axis=0)
    scale_x = matrix.std(axis=0)
    scale_x[scale_x < 1e-9] = 1.0
    standardized = (matrix - mean_x) / scale_x
    mean_y = float(targets.mean())
    system = standardized.T @ standardized + alpha * np.eye(standardized.shape[1])
    rhs = standardized.T @ (targets - mean_y)
    try:
        coefficients = np.linalg.solve(system, rhs)
    except np.linalg.LinAlgError:
        coefficients = np.linalg.lstsq(system, rhs, rcond=None)[0]
    return RidgeModel(mean_x, scale_x, coefficients, mean_y, alpha)


def kalman_prediction(
    sample: CgmSample,
    *,
    process_variance: float = 0.001,
    measurement_variance: float = 0.09,
) -> float | None:
    """Fixed constant-velocity two-state Kalman baseline."""

    history = sample.history
    if len(history) < 3 or not _history_is_continuous(history):
        return None
    state = np.asarray([history[0].value, 0.0], dtype=float)
    covariance = np.diag([1.0, 0.01])
    observation = np.asarray([[1.0, 0.0]])
    for previous, current in zip(history, history[1:]):
        dt = (current.timestamp - previous.timestamp).total_seconds() / 60.0
        if dt <= 0:
            return None
        transition = np.asarray([[1.0, dt], [0.0, 1.0]])
        process = process_variance * np.asarray(
            [[dt ** 3 / 3.0, dt ** 2 / 2.0], [dt ** 2 / 2.0, dt]]
        )
        state = transition @ state
        covariance = transition @ covariance @ transition.T + process
        innovation = current.value - (observation @ state).item()
        innovation_variance = (
            (observation @ covariance @ observation.T).item()
            + measurement_variance
        )
        gain = (covariance @ observation.T)[:, 0] / innovation_variance
        state = state + gain * innovation
        covariance = (np.eye(2) - np.outer(gain, observation[0])) @ covariance
    minutes = (sample.target_at - history[-1].timestamp).total_seconds() / 60.0
    return float(state[0] + state[1] * minutes)


def server_m278_prediction(
    sample: CgmSample,
    *,
    point_in_time_iob: float | None,
) -> float | None:
    """Legacy server M278 guards/math on shared causal CGM input.

    The export has no point-in-time ISF history, so the existing server fallback
    applies: IOB contribution is zero.  Missing IOB is coerced to zero and makes
    this baseline abstain, exactly as the runtime implementation does.
    """

    readings = sorted(sample.history, key=lambda item: item.timestamp, reverse=True)[:5]
    if len(readings) < 2:
        return None
    current = readings[0]
    oldest = readings[-1]
    minutes = (current.timestamp - oldest.timestamp).total_seconds() / 60.0
    if minutes <= 0:
        return None
    rate = (current.value - oldest.value) / minutes
    if rate >= 0:
        return None
    falling = sum(
        readings[index].value < readings[index + 1].value
        for index in range(len(readings) - 1)
    )
    if falling < 2 or (point_in_time_iob or 0.0) < 1.0:
        return None
    predicted = round(current.value + rate * 30.0, 1)
    return predicted if predicted < 3.9 else None


def mobile_m278_prediction(
    sample: CgmSample,
    *,
    point_in_time_iob: float | None,
) -> float | None:
    """Legacy mobile M278 alert branch on shared causal same-session input."""

    readings = sorted(sample.history, key=lambda item: item.timestamp, reverse=True)
    if len(readings) < 3:
        return None
    current, previous = readings[:2]
    minutes = int((current.timestamp - previous.timestamp).total_seconds() / 60.0)
    if minutes <= 0 or minutes >= 30:
        return None
    rate = (current.value - previous.value) / minutes
    falling = sum(
        readings[index].value < readings[index + 1].value
        for index in range(min(len(readings) - 1, 4))
    )
    predicted = current.value + rate * 30.0
    if (
        rate < 0
        and falling >= 2
        and predicted < 3.9
        and (point_in_time_iob is None or point_in_time_iob >= 1.0)
    ):
        return predicted
    return None


def evaluate_folds(
    samples: Sequence[CgmSample],
    manifest: Mapping,
    *,
    point_in_time_iob: Mapping[str, float] | None = None,
) -> tuple[dict[str, tuple[Prediction, ...]], dict]:
    """Evaluate development folds only; sealed holdout IDs cause a hard fail."""

    by_id = {item.sample_id: item for item in samples}
    holdout_ids = set(manifest["holdout"]["sample_ids"])
    iob = point_in_time_iob or {}
    predictions: dict[str, list[Prediction]] = defaultdict(list)
    fold_diagnostics: list[dict] = []
    for fold in manifest["folds"]:
        fold_id = fold["fold_id"]
        train_ids = fold["train_sample_ids"]
        validation_ids = fold["validation_sample_ids"]
        if set(train_ids) & holdout_ids or set(validation_ids) & holdout_ids:
            raise AssertionError("attempt to open sealed holdout")
        train = [by_id[item] for item in train_ids]
        validation = [by_id[item] for item in validation_ids]
        ridge = fit_ridge(train)
        coverage = Counter()
        for sample in validation:
            candidates = {
                "persistence": persistence_prediction(sample),
                "linear_trend": trend_prediction(sample),
                "ridge_ar": ridge.predict(lag_vector(sample))
                if ridge is not None and lag_vector(sample) is not None
                else None,
                "kalman": kalman_prediction(sample),
                "server_m278": server_m278_prediction(
                    sample, point_in_time_iob=iob.get(sample.sample_id)
                ),
                "mobile_m278": mobile_m278_prediction(
                    sample, point_in_time_iob=iob.get(sample.sample_id)
                ),
            }
            for name, predicted in candidates.items():
                if predicted is None or not math.isfinite(predicted):
                    continue
                predictions[name].append(Prediction(name, fold_id, sample, float(predicted)))
                coverage[name] += 1
        fold_diagnostics.append(
            {
                "fold_id": fold_id,
                "train_count": len(train),
                "validation_count": len(validation),
                "ridge_train_usable": sum(lag_vector(item) is not None for item in train),
                "predictions": dict(sorted(coverage.items())),
            }
        )
    return (
        {name: tuple(values) for name, values in sorted(predictions.items())},
        {"folds": fold_diagnostics},
    )


def _quantile(values: Sequence[float], probability: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _clarke_zone(observed_mmol: float, predicted_mmol: float) -> str:
    """Classic Clarke Error Grid zone after exact mmol/L -> mg/dL conversion."""

    observed = observed_mmol * 18.0
    predicted = predicted_mmol * 18.0
    if (observed < 70 and predicted < 70) or abs(predicted - observed) <= 0.2 * observed:
        return "A"
    if (observed >= 180 and predicted <= 70) or (observed <= 70 and predicted >= 180):
        return "E"
    if (
        (70 <= observed <= 290 and predicted >= observed + 110)
        or (130 <= observed <= 180 and predicted <= (7.0 / 5.0) * observed - 182)
    ):
        return "C"
    if (
        (observed >= 240 and 70 <= predicted <= 180)
        or (observed <= 175.0 / 3.0 and 70 <= predicted <= 180)
        or (175.0 / 3.0 <= observed <= 70 and predicted >= (6.0 / 5.0) * observed)
    ):
        return "D"
    return "B"


def _block_key(sample: CgmSample, timezone_info: ZoneInfo) -> str:
    local_date = sample.decision_at.astimezone(timezone_info).date().isoformat()
    return f"{sample.session_id}|{local_date}"


def _bootstrap_metrics(
    predictions: Sequence[Prediction],
    persistence_by_id: Mapping[str, Prediction],
    *,
    timezone_info: ZoneInfo,
    replicates: int,
    seed_key: str,
) -> dict:
    blocks: dict[str, list[Prediction]] = defaultdict(list)
    for prediction in predictions:
        blocks[_block_key(prediction.sample, timezone_info)].append(prediction)
    block_values = list(sorted(blocks.items()))
    if not block_values:
        return {
            "block_count": 0,
            "replicates": replicates,
            "mae_95_ci": None,
            "paired_relative_improvement_95_ci_pct": None,
        }
    summaries = []
    for _, values in block_values:
        absolute = sum(abs(item.predicted - item.sample.observed) for item in values)
        persistence_absolute = sum(
            abs(persistence_by_id[item.sample.sample_id].predicted - item.sample.observed)
            for item in values
        )
        summaries.append((len(values), absolute, persistence_absolute))
    seed = int.from_bytes(sha256(seed_key.encode("utf-8")).digest()[:8], "big")
    rng = random.Random(seed)
    mae_values: list[float] = []
    improvement_values: list[float] = []
    for _ in range(replicates):
        count = absolute = persistence_absolute = 0.0
        for _ in summaries:
            block_count, block_absolute, block_persistence = summaries[
                rng.randrange(len(summaries))
            ]
            count += block_count
            absolute += block_absolute
            persistence_absolute += block_persistence
        if count <= 0:
            continue
        mae_values.append(absolute / count)
        if persistence_absolute > 0:
            improvement_values.append(
                100.0 * (persistence_absolute - absolute) / persistence_absolute
            )
    return {
        "block_count": len(summaries),
        "replicates": replicates,
        "mae_95_ci": [
            round(_quantile(mae_values, 0.025), 4),
            round(_quantile(mae_values, 0.975), 4),
        ]
        if mae_values
        else None,
        "paired_relative_improvement_95_ci_pct": [
            round(_quantile(improvement_values, 0.025), 3),
            round(_quantile(improvement_values, 0.975), 3),
        ]
        if improvement_values
        else None,
    }


def _metric_summary(
    predictions: Sequence[Prediction],
    persistence_by_id: Mapping[str, Prediction],
    *,
    timezone_info: ZoneInfo,
    bootstrap_replicates: int,
    seed_key: str,
) -> dict:
    if not predictions:
        return {
            "n": 0,
            "mae_mmol": None,
            "rmse_mmol": None,
            "bias_mmol": None,
            "paired_persistence_mae_mmol": None,
            "paired_relative_improvement_pct": None,
            "clarke_error_grid_pct": None,
            "bootstrap": _bootstrap_metrics(
                [], persistence_by_id, timezone_info=timezone_info,
                replicates=bootstrap_replicates, seed_key=seed_key,
            ),
        }
    errors = [item.predicted - item.sample.observed for item in predictions]
    absolute = [abs(item) for item in errors]
    persistence_absolute = [
        abs(persistence_by_id[item.sample.sample_id].predicted - item.sample.observed)
        for item in predictions
    ]
    persistence_mae = sum(persistence_absolute) / len(persistence_absolute)
    zones = Counter(
        _clarke_zone(item.sample.observed, item.predicted) for item in predictions
    )
    return {
        "n": len(predictions),
        "mae_mmol": round(sum(absolute) / len(absolute), 4),
        "rmse_mmol": round(math.sqrt(sum(item * item for item in errors) / len(errors)), 4),
        "bias_mmol": round(sum(errors) / len(errors), 4),
        "paired_persistence_mae_mmol": round(persistence_mae, 4),
        "paired_relative_improvement_pct": round(
            100.0 * (persistence_mae - sum(absolute) / len(absolute)) / persistence_mae,
            3,
        )
        if persistence_mae > 0
        else None,
        "clarke_error_grid_pct": {
            zone: round(100.0 * zones[zone] / len(predictions), 3)
            for zone in "ABCDE"
        },
        "bootstrap": _bootstrap_metrics(
            predictions,
            persistence_by_id,
            timezone_info=timezone_info,
            replicates=bootstrap_replicates,
            seed_key=seed_key,
        ),
    }


def _speed_band(sample: CgmSample) -> str:
    slope = sample.slope_mmol_per_min
    if slope is None:
        return "unknown"
    if slope <= -RAPID_RATE_MMOL_PER_MIN:
        return "rapid_fall"
    if slope >= RAPID_RATE_MMOL_PER_MIN:
        return "rapid_rise"
    return "stable_or_moderate"


def _glucose_zone(sample: CgmSample) -> str:
    if sample.observed < 3.9:
        return "low_lt_3_9"
    if sample.observed > 10.0:
        return "high_gt_10"
    return "in_range_3_9_to_10"


def _time_block(sample: CgmSample, timezone_info: ZoneInfo) -> str:
    hour = sample.decision_at.astimezone(timezone_info).hour
    if hour < 6:
        return "night_00_06"
    if hour < 12:
        return "morning_06_12"
    if hour < 18:
        return "afternoon_12_18"
    return "evening_18_24"


def summarize_predictions(
    predictions: Mapping[str, Sequence[Prediction]],
    manifest: Mapping,
    *,
    timezone_name: str,
    bootstrap_replicates: int = 2000,
    baseline_names: Sequence[str] | None = None,
) -> dict:
    """Metrics, clinical slices and deterministic block-bootstrap CIs."""

    timezone_info = ZoneInfo(timezone_name)
    persistence = predictions.get("persistence", ())
    persistence_by_id = {item.sample.sample_id: item for item in persistence}
    validation_ids = {
        sample_id
        for fold in manifest["folds"]
        for sample_id in fold["validation_sample_ids"]
    }
    if set(persistence_by_id) != validation_ids:
        raise AssertionError("persistence must cover every rolling validation sample")
    report: dict[str, dict] = {}
    names = baseline_names or (
        "persistence",
        "linear_trend",
        "ridge_ar",
        "kalman",
        "server_m278",
        "mobile_m278",
    )
    if "persistence" not in names:
        raise ValueError("persistence must be included as the paired comparator")
    for baseline in names:
        values = tuple(predictions.get(baseline, ()))
        by_zone = {
            zone: [item for item in values if _glucose_zone(item.sample) == zone]
            for zone in ("low_lt_3_9", "in_range_3_9_to_10", "high_gt_10")
        }
        by_speed = {
            band: [item for item in values if _speed_band(item.sample) == band]
            for band in ("rapid_fall", "stable_or_moderate", "rapid_rise", "unknown")
        }
        by_speed["rapid_change_abs"] = [
            item
            for item in values
            if _speed_band(item.sample) in {"rapid_fall", "rapid_rise"}
        ]
        sources = sorted({item.sample.source_family for item in values})
        by_source = {
            source: [item for item in values if item.sample.source_family == source]
            for source in sources
        }
        blocks = ("night_00_06", "morning_06_12", "afternoon_12_18", "evening_18_24")
        by_time = {
            block: [
                item for item in values
                if _time_block(item.sample, timezone_info) == block
            ]
            for block in blocks
        }

        def summarize(group: Sequence[Prediction], suffix: str) -> dict:
            return _metric_summary(
                group,
                persistence_by_id,
                timezone_info=timezone_info,
                bootstrap_replicates=bootstrap_replicates,
                seed_key=(
                    f"{manifest['metadata']['manifest_content_sha256']}|"
                    f"{baseline}|{suffix}|{bootstrap_replicates}"
                ),
            )

        fold_rows = []
        for fold in manifest["folds"]:
            fold_values = [item for item in values if item.fold_id == fold["fold_id"]]
            fold_rows.append(
                {
                    "fold_id": fold["fold_id"],
                    **summarize(fold_values, f"fold:{fold['fold_id']}"),
                }
            )
        report[baseline] = {
            "kind": "legacy_conditional_alert"
            if baseline in {"server_m278", "mobile_m278"}
            else "trajectory_baseline",
            "eligible_for_global_winner": baseline not in {"server_m278", "mobile_m278"},
            "coverage": {
                "predictions": len(values),
                "rolling_validation_samples": len(validation_ids),
                "pct": _percent(len(values), len(validation_ids)),
            },
            "overall": summarize(values, "overall"),
            "by_glucose_zone": {
                key: summarize(group, f"zone:{key}") for key, group in by_zone.items()
            },
            "by_rate_of_change": {
                key: summarize(group, f"speed:{key}") for key, group in by_speed.items()
            },
            "by_source": {
                key: summarize(group, f"source:{key}") for key, group in by_source.items()
            },
            "by_local_time_block": {
                key: summarize(group, f"time:{key}") for key, group in by_time.items()
            },
            "by_fold": fold_rows,
        }
    return report


def _fold_stability(baseline_report: Mapping) -> dict:
    improvements = [
        item["paired_relative_improvement_pct"]
        for item in baseline_report["by_fold"]
        if item["paired_relative_improvement_pct"] is not None
    ]
    return {
        "folds_with_metric": len(improvements),
        "folds_better_than_persistence": sum(item > 0 for item in improvements),
        "fold_improvements_pct": improvements,
    }


def decide_m1(metrics: Mapping[str, Mapping]) -> dict:
    """Apply the predeclared M1 development-only stop/go rule."""

    comparable = []
    for name in ("linear_trend", "ridge_ar", "kalman"):
        report = metrics[name]
        if report["coverage"]["pct"] < MIN_COMPARABLE_COVERAGE_PCT:
            continue
        overall = report["overall"]
        ci = overall["bootstrap"]["paired_relative_improvement_95_ci_pct"]
        if overall["mae_mmol"] is None or ci is None:
            continue
        comparable.append((overall["mae_mmol"], name, report, ci))
    if not comparable:
        return {
            "verdict": "STOP_AFTER_M1",
            "reason": "No non-persistence baseline reached frozen comparable coverage.",
            "best_comparable_baseline": None,
            "stable_improvement_over_persistence": False,
        }
    _, best_name, best, ci = min(comparable)
    stability = _fold_stability(best)
    stable = ci[0] > 0 and stability["folds_better_than_persistence"] >= max(
        2, math.ceil(0.75 * stability["folds_with_metric"])
    )
    return {
        "verdict": "GO_TO_M2_DEVELOPMENT" if stable else "STOP_AFTER_M1",
        "reason": (
            "Stable development-fold benefit over persistence; the sealed holdout remains unopened."
            if stable
            else "No stable paired improvement over persistence on development folds."
        ),
        "best_comparable_baseline": best_name,
        "best_overall_mae_mmol": best["overall"]["mae_mmol"],
        "best_coverage_pct": best["coverage"]["pct"],
        "paired_improvement_95_ci_pct": ci,
        "fold_stability": stability,
        "stable_improvement_over_persistence": stable,
        "practical_ceiling": {
            "status": "NOT_CLAIMED",
            "reason": (
                "This single-person observational dataset has no independent reference "
                "method or clinically approved error floor."
            ),
        },
    }


def freeze_m2_gates(metrics: Mapping[str, Mapping], decision: Mapping) -> dict:
    """Freeze rapid-change delta and low-glucose non-inferiority before M2."""

    best_name = decision.get("best_comparable_baseline") or "persistence"
    low = metrics[best_name]["by_glucose_zone"]["low_lt_3_9"]
    ci = low["bootstrap"]["mae_95_ci"]
    blocks = low["bootstrap"]["block_count"]
    if ci is not None and blocks >= 20:
        half_width = (ci[1] - ci[0]) / 2.0
        margin = round(max(0.30, min(0.60, half_width)), 2)
        status = "FROZEN"
        reason = (
            "max(0.30, min(0.60, low-zone bootstrap MAE CI half-width)); "
            "at least 20 independent session-day low blocks"
        )
    elif ci is not None and blocks >= 10:
        margin = 0.60
        status = "FROZEN_CONSERVATIVE_LOW_SUPPORT"
        reason = (
            "Conservative predeclared upper cap because only 10-19 independent "
            "session-day low blocks are available."
        )
    else:
        margin = None
        status = "M2_BLOCKED_FOR_LOW_GATE"
        reason = "Fewer than 20 independent low-glucose session-day blocks or no CI."
    return {
        "rapid_change_definition": {
            "absolute_slope_at_least_mmol_per_min": RAPID_RATE_MMOL_PER_MIN,
            "slope_method": "causal same-session OLS over the prior 30 minutes",
        },
        "m2_primary_delta": {
            "metric": "paired relative MAE improvement in rapid-change segments",
            "required_lower_95_ci_pct": M2_RAPID_CHANGE_DELTA_PCT,
        },
        "low_glucose_noninferiority": {
            "status": status,
            "reference_baseline": best_name,
            "independent_low_blocks": blocks,
            "reference_low_mae_mmol": low["mae_mmol"],
            "reference_low_mae_95_ci": ci,
            "margin_mmol": margin,
            "frozen_rule": reason,
            "clinical_review_required_before_user_visibility": True,
        },
    }


def assess_m2_readiness(
    all_samples: Sequence[CgmSample],
    validation_samples: Sequence[CgmSample],
    *,
    timezone_name: str,
    baseline_decision: Mapping,
    frozen_gates: Mapping,
) -> dict:
    """Check whether M2's already-frozen gates are measurable without holdout."""

    timezone_info = ZoneInfo(timezone_name)
    all_sources = Counter(item.source_family for item in all_samples)
    validation_sources = Counter(item.source_family for item in validation_samples)
    required_sources = sorted(
        source
        for source, count in all_sources.items()
        if count >= MIN_M2_VALIDATION_SAMPLES_PER_OBSERVED_SOURCE
    )
    rapid = [
        item
        for item in validation_samples
        if item.slope_mmol_per_min is not None
        and abs(item.slope_mmol_per_min) >= RAPID_RATE_MMOL_PER_MIN
    ]
    rapid_blocks = {
        _block_key(item, timezone_info)
        for item in rapid
    }
    source_check = all(
        validation_sources[source]
        >= MIN_M2_VALIDATION_SAMPLES_PER_OBSERVED_SOURCE
        for source in required_sources
    )
    checks = {
        "stable_baseline_benefit_over_persistence": bool(
            baseline_decision.get("stable_improvement_over_persistence")
        ),
        "at_least_20_rapid_change_session_day_blocks": (
            len(rapid_blocks) >= MIN_M2_RAPID_SESSION_DAY_BLOCKS
        ),
        "each_observed_source_has_at_least_30_validation_samples": source_check,
        "low_glucose_noninferiority_is_frozen": (
            frozen_gates["low_glucose_noninferiority"]["status"]
            != "M2_BLOCKED_FOR_LOW_GATE"
        ),
    }
    failed = [name for name, passed in checks.items() if not passed]
    reasons = {
        "at_least_20_rapid_change_session_day_blocks": (
            f"Only {len(rapid_blocks)} independent rapid-change session-day blocks "
            f"({len(rapid)} samples) are available; the frozen paired-CI gate is underpowered."
        ),
        "each_observed_source_has_at_least_30_validation_samples": (
            "Development validation does not represent every observed CGM source; "
            "do not open the sealed holdout to repair this."
        ),
        "stable_baseline_benefit_over_persistence": (
            "No stable development-fold benefit over persistence."
        ),
        "low_glucose_noninferiority_is_frozen": (
            "The low-glucose non-inferiority margin could not be frozen."
        ),
    }
    return {
        "verdict": "GO_TO_M2_DEVELOPMENT" if not failed else "NO_GO_M2_CURRENT_DATA",
        "m1_harness_status": "PASS",
        "reason": (
            "All development-only M2 measurability checks passed."
            if not failed
            else " ".join(reasons[item] for item in failed)
        ),
        "checks": checks,
        "failed_checks": failed,
        "rapid_change": {
            "samples": len(rapid),
            "session_day_blocks": len(rapid_blocks),
            "minimum_session_day_blocks": MIN_M2_RAPID_SESSION_DAY_BLOCKS,
        },
        "source_representation": {
            "all_valid_samples": dict(sorted(all_sources.items())),
            "rolling_validation_samples": dict(sorted(validation_sources.items())),
            "required_sources": required_sources,
            "minimum_validation_samples_per_source": (
                MIN_M2_VALIDATION_SAMPLES_PER_OBSERVED_SOURCE
            ),
        },
        "holdout_remains_sealed": True,
    }

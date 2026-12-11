"""Shared causal CGM feature construction for Model A training and serving.

The feature vector is intentionally defined in one place.  Offline backtests
and the future shadow-serving skeleton both call this module, which prevents a
silent train/serve skew while keeping the frozen ``cgm-contract-v2`` source
selection and abstention semantics.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Sequence

import numpy as np

from services.cgm_backtest import (
    LAG_MINUTES,
    LAG_TOLERANCE,
    LOOKBACK,
    CgmSample,
    linear_slope,
)
from services.cgm_data_contract import (
    CgmDataContract,
    ContractReading,
    SourceDecision,
)


# Preserve the already published M2 feature identity: this refactor changes
# ownership of the implementation, not a single numeric feature definition.
FEATURE_VERSION = "public-cgm-features-v1"
FEATURE_NAMES = (
    "cgm_lag_0m",
    "cgm_lag_5m",
    "cgm_lag_10m",
    "cgm_lag_15m",
    "cgm_lag_20m",
    "cgm_lag_25m",
    "cgm_lag_30m",
    "ols_slope_30m",
    "history_mean_30m",
    "history_std_30m",
    "history_min_30m",
    "history_max_30m",
    "history_range_30m",
    "delta_5m",
    "delta_15m",
    "acceleration_proxy_5m",
    "history_point_count",
    "history_max_gap_minutes",
)


@dataclass(frozen=True)
class FeatureResult:
    at: datetime
    decision: SourceDecision
    values: tuple[float, ...] | None
    reason: str

    @property
    def available(self) -> bool:
        return self.values is not None


def _lag_vector(
    *,
    decision_at: datetime,
    anchor: ContractReading,
    history: Sequence[ContractReading],
) -> tuple[float, ...] | None:
    values: list[float] = []
    for lag in LAG_MINUTES:
        if lag == 0:
            values.append(anchor.value)
            continue
        wanted = decision_at - timedelta(minutes=lag)
        candidates = [
            item
            for item in history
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


def feature_vector_from_history(
    *,
    decision_at: datetime,
    anchor: ContractReading,
    history: Sequence[ContractReading],
) -> tuple[float, ...] | None:
    """Build the frozen 18-value vector from causal same-session history."""

    ordered = tuple(
        sorted(history, key=lambda item: (item.timestamp, str(item.reading_id)))
    )
    lags = _lag_vector(
        decision_at=decision_at,
        anchor=anchor,
        history=ordered,
    )
    slope = linear_slope(ordered)
    if lags is None or slope is None:
        return None
    history_values = np.asarray([item.value for item in ordered], dtype=float)
    gaps = [
        (right.timestamp - left.timestamp).total_seconds() / 60.0
        for left, right in zip(ordered, ordered[1:])
    ]
    delta_5 = lags[0] - lags[1]
    prior_delta_5 = lags[1] - lags[2]
    return (
        *lags,
        slope,
        float(history_values.mean()),
        float(history_values.std()),
        float(history_values.min()),
        float(history_values.max()),
        float(history_values.max() - history_values.min()),
        delta_5,
        lags[0] - lags[3],
        delta_5 - prior_delta_5,
        float(len(history_values)),
        max(gaps, default=0.0),
    )


def cgm_feature_vector(sample: CgmSample) -> tuple[float, ...] | None:
    """Training/backtest entry point using the shared implementation."""

    return feature_vector_from_history(
        decision_at=sample.decision_at,
        anchor=sample.anchor,
        history=sample.history,
    )


def features_at(
    contract: CgmDataContract,
    at: datetime,
    *,
    lookback: timedelta = LOOKBACK,
) -> FeatureResult:
    """Serving entry point; never substitutes a number after contract abstain."""

    decision = contract.select_source(at)
    if decision.selected is None:
        return FeatureResult(at, decision, None, decision.reason)
    anchor = decision.selected
    history = tuple(
        item
        for item in contract.readings
        if item.session_id == anchor.session_id
        and at - lookback <= item.timestamp <= anchor.timestamp
        and item.timestamp <= at
        and item.available_at <= at
    )
    if not history or anchor not in history:
        return FeatureResult(at, decision, None, "causal_history_unavailable")
    values = feature_vector_from_history(
        decision_at=at,
        anchor=anchor,
        history=history,
    )
    if values is None:
        return FeatureResult(at, decision, None, "required_cgm_lags_unavailable")
    return FeatureResult(at, decision, values, "available")

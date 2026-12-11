"""Pure helpers for the development-only Model B L2 safety audit.

This module does not alter the frozen meal outcome or construct a dose
recommendation.  It detects observed CGM episodes and associates them with
historical boluses for an offline safety-support audit only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from typing import Sequence

import numpy as np

# ⭐ B7 (2. 10. 2026): GLOBÁLNÍ VERZE parametrů IOB (= hodnoty před B7, `iob_service.INSULIN_SUBTYPE_PARAMS`) — vědomě, výzkumný model / featury natrénovaného bundlu; ⛔ ne per-uživatelské `user_iob_settings` (runbook B7.5).
from services.iob_service import _get_iob_params_for_subtype, _iob_fraction_biexp


SAFETY_AUDIT_VERSION = "model-b-l2-safety-audit-v1"
L2_THRESHOLD_MMOL = 3.0
MINIMUM_L2_DURATION = timedelta(minutes=15)
DEFAULT_MAXIMUM_GAP = timedelta(minutes=10)
DOSE_SAFETY_HORIZON = timedelta(minutes=240)
IOB_LOOKBACK = timedelta(minutes=300)
ACTIVE_IOB_PRIMARY_UNITS = 0.1
ACTIVE_IOB_SENSITIVITY_UNITS = 0.5

UTC = timezone.utc


@dataclass(frozen=True)
class LowRun:
    """One contiguous below-threshold CGM run."""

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


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("CGM timestamp must be timezone-aware")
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
    """Detect gap-aware continuous low runs without interpolation.

    A confirmed episode follows the frozen definition: every observed point in
    the run is below the threshold, adjacent points do not cross
    ``maximum_gap``, and last timestamp minus first timestamp is at least the
    minimum duration.  Short low fragments adjacent to a gap or data boundary
    are returned separately as ambiguous rather than promoted to episodes.
    """

    if len(timestamps) != len(values_mmol):
        raise ValueError("timestamps and values must have equal length")
    if len(timestamps) == 0:
        return LowRunAudit((), (), ())

    if isinstance(timestamps, np.ndarray) and np.issubdtype(
        timestamps.dtype, np.datetime64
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
    short_fragments: list[LowRun] = []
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
        left_truncated = pre_gap is None or pre_gap > maximum_gap.total_seconds() / 60
        right_truncated = (
            post_gap is None or post_gap > maximum_gap.total_seconds() / 60
        )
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
            left_boundary_truncated=left_truncated,
            right_boundary_truncated=right_truncated,
        )
        if duration_ns >= minimum_ns:
            confirmed.append(run)
        else:
            short_fragments.append(run)
            if run.boundary_truncated:
                ambiguous.append(run)
    return LowRunAudit(
        tuple(confirmed),
        tuple(short_fragments),
        tuple(ambiguous),
    )


def causal_iob_from_boluses(
    bolus_timestamps: Sequence[datetime],
    bolus_amounts: Sequence[float],
    at: datetime,
    *,
    insulin_subtype: str = "novorapid",
    lookback: timedelta = IOB_LOOKBACK,
) -> float:
    """Reconstruct physical bolus IOB using only boluses strictly before ``at``."""

    if len(bolus_timestamps) != len(bolus_amounts):
        raise ValueError("bolus timestamps and amounts must have equal length")
    decision_at = _aware_utc(at)
    params = _get_iob_params_for_subtype(insulin_subtype)
    total = 0.0
    for timestamp, amount in zip(bolus_timestamps, bolus_amounts):
        delivered_at = _aware_utc(timestamp)
        numeric_amount = float(amount)
        if (
            not math.isfinite(numeric_amount)
            or numeric_amount <= 0
            or not decision_at - lookback < delivered_at < decision_at
        ):
            continue
        age_minutes = (decision_at - delivered_at).total_seconds() / 60.0
        if not 0 <= age_minutes < params["dia"]:
            continue
        total += numeric_amount * _iob_fraction_biexp(
            age_minutes,
            params["dia"],
            params["peak"],
        )
    return round(total, 6)


def has_prior_bolus(
    bolus_timestamps: Sequence[datetime],
    at: datetime,
    *,
    horizon: timedelta = DOSE_SAFETY_HORIZON,
) -> bool:
    """Return whether a physical bolus exists in the causal lookback window."""

    anchor = _aware_utc(at)
    return any(
        anchor - horizon <= _aware_utc(timestamp) < anchor
        for timestamp in bolus_timestamps
    )

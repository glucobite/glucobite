"""Deterministic, read-only evaluation of Model A prospective shadow rows.

The module has no database dependency and never trains or serves a model.  It
accepts an exported copy of ``model_a_shadow_predictions`` and computes only
progress/evaluation statistics.  A frozen M4 verdict is deliberately outside
this module.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import math
from pathlib import Path
import random
import re
from typing import Iterable, Mapping, Sequence

from services.model_shadow import (
    CONTRACT_ABSTAIN_REASONS,
    is_eligible_shadow_attempt,
)


M4_EVALUATION_VERSION = "model-a-m4-progress-v2"
UTC = timezone.utc
RAPID_SLOPE_THRESHOLD = 0.10
HYPO_THRESHOLD_MMOL = 3.9
RAW_WINDOW_MINUTES = 60
MIN_INDEPENDENT_WINDOWS = 500
MIN_RAPID_BLOCKS = 20
# The brief says 15--20.  The upper end is frozen here to prevent an early gate.
MIN_HYPO_EPISODES = 20
AVAILABLE_STATUSES = frozenset({"available", "ok"})

REQUIRED_COLUMNS = frozenset(
    {
        "user_id",
        "decision_at",
        "target_at",
        "predicted_value",
        "interval_low",
        "interval_high",
        "status",
        "reason",
        "latency_ms",
        "actual_cgm",
    }
)


@dataclass(frozen=True)
class ShadowEvaluationRow:
    user_id: str
    model_id: str
    contract_version: str
    sensor_source: str
    decision_at: datetime
    target_at: datetime
    decision_cgm: float | None
    predicted_value: float | None
    interval_low: float | None
    interval_high: float | None
    interval_90_low: float | None
    interval_90_high: float | None
    status: str
    reason: str
    latency_ms: float | None
    actual_cgm: float | None
    actual_filled_at: datetime | None

    @property
    def available(self) -> bool:
        return self.status.strip().lower() in AVAILABLE_STATUSES


@dataclass(frozen=True)
class EvaluatedPair:
    row: ShadowEvaluationRow
    persistence_value: float
    decision_slope: float | None

    @property
    def rapid(self) -> bool:
        return (
            self.decision_slope is not None
            and abs(self.decision_slope) >= RAPID_SLOPE_THRESHOLD
        )

    @property
    def hypo_observed(self) -> bool:
        return (
            self.row.actual_cgm is not None
            and self.row.actual_cgm < HYPO_THRESHOLD_MMOL
        )


def parse_datetime(value: str | None) -> datetime:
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
    return parse_datetime(value) if (value or "").strip() else None


def _optional_float(value: str | None) -> float | None:
    raw = (value or "").strip().replace(",", ".")
    if not raw:
        return None
    parsed = float(raw)
    return parsed if math.isfinite(parsed) else None


def load_shadow_csv(path: Path) -> tuple[tuple[ShadowEvaluationRow, ...], str, dict]:
    payload = path.read_bytes()
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = frozenset(reader.fieldnames or ())
        missing = sorted(REQUIRED_COLUMNS - columns)
        if missing:
            raise ValueError(
                "shadow export is missing required columns: " + ", ".join(missing)
            )
        rows = [
            ShadowEvaluationRow(
                user_id=(row.get("user_id") or "").strip(),
                model_id=(row.get("model_id") or "").strip(),
                contract_version=(row.get("contract_version") or "").strip(),
                sensor_source=(row.get("sensor_source") or "").strip(),
                decision_at=parse_datetime(row.get("decision_at")),
                target_at=parse_datetime(row.get("target_at")),
                decision_cgm=_optional_float(row.get("decision_cgm")),
                predicted_value=_optional_float(row.get("predicted_value")),
                interval_low=_optional_float(row.get("interval_low")),
                interval_high=_optional_float(row.get("interval_high")),
                interval_90_low=_optional_float(row.get("interval_90_low")),
                interval_90_high=_optional_float(row.get("interval_90_high")),
                status=(row.get("status") or "").strip(),
                reason=(row.get("reason") or "").strip(),
                latency_ms=_optional_float(row.get("latency_ms")),
                actual_cgm=_optional_float(row.get("actual_cgm")),
                actual_filled_at=_optional_datetime(row.get("actual_filled_at")),
            )
            for row in reader
        ]
    ordered = sorted(
        rows,
        key=lambda item: (
            item.user_id,
            item.decision_at,
            item.sensor_source,
            item.model_id,
        ),
    )
    seen: dict[tuple[str, datetime], ShadowEvaluationRow] = {}
    for row in ordered:
        key = (row.user_id, row.decision_at)
        previous = seen.get(key)
        if previous is not None and previous != row:
            raise ValueError(f"conflicting duplicate shadow row: {key!r}")
        seen[key] = row
    deduplicated = tuple(seen[key] for key in sorted(seen))
    return (
        deduplicated,
        f"sha256:{sha256(payload).hexdigest()}",
        {
            "columns": sorted(columns),
            "has_90pct_interval_columns": {
                "interval_90_low",
                "interval_90_high",
            }
            <= columns,
            "has_decision_cgm_column": "decision_cgm" in columns,
            "input_row_count": len(rows),
            "deduplicated_row_count": len(deduplicated),
        },
    )


def _series_by_scope(
    rows: Sequence[ShadowEvaluationRow],
) -> dict[tuple[str, str], tuple[tuple[datetime, float], ...]]:
    values: dict[tuple[str, str], dict[datetime, list[float]]] = {}
    for row in rows:
        if row.decision_cgm is None:
            continue
        scope = (row.user_id, row.sensor_source)
        values.setdefault(scope, {}).setdefault(row.decision_at, []).append(
            row.decision_cgm
        )
    result = {}
    for scope, by_time in values.items():
        clean = []
        for timestamp, observed in by_time.items():
            if max(observed) - min(observed) <= 1e-9:
                clean.append((timestamp, observed[0]))
        result[scope] = tuple(sorted(clean))
    return result


def _ols_slope(
    series: Sequence[tuple[datetime, float]],
    at: datetime,
    *,
    lookback: timedelta = timedelta(minutes=30),
) -> float | None:
    points = [
        (timestamp, value)
        for timestamp, value in series
        if at - lookback <= timestamp <= at
    ]
    if len(points) < 3 or points[-1][0] - points[0][0] < timedelta(minutes=15):
        return None
    origin = points[0][0]
    x = [(timestamp - origin).total_seconds() / 60.0 for timestamp, _ in points]
    y = [value for _, value in points]
    x_mean = sum(x) / len(x)
    y_mean = sum(y) / len(y)
    denominator = sum((item - x_mean) ** 2 for item in x)
    if denominator <= 0:
        return None
    return sum(
        (x_item - x_mean) * (y_item - y_mean)
        for x_item, y_item in zip(x, y)
    ) / denominator


def build_evaluated_pairs(
    rows: Sequence[ShadowEvaluationRow],
) -> tuple[EvaluatedPair, ...]:
    """Build pairs from an explicitly exported causal decision-time CGM.

    The production table does not persist that value.  The read-only export
    runbook joins the exact CGM row that triggered ``decision_at`` and calls it
    ``decision_cgm``.  A future label is never reused as a comparator.
    """

    series_by_scope = _series_by_scope(rows)
    paired = []
    for row in rows:
        if not (
            row.available
            and row.predicted_value is not None
            and row.actual_cgm is not None
            and row.decision_cgm is not None
        ):
            continue
        series = series_by_scope.get((row.user_id, row.sensor_source), ())
        paired.append(
            EvaluatedPair(
                row=row,
                persistence_value=row.decision_cgm,
                decision_slope=_ols_slope(series, row.decision_at),
            )
        )
    return tuple(paired)


def _percentile(values: Sequence[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = fraction * (len(ordered) - 1)
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def _session_day_key(pair: EvaluatedPair) -> str:
    row = pair.row
    return (
        f"{row.user_id}|{row.sensor_source or '<unknown>'}|"
        f"{row.decision_at.date().isoformat()}"
    )


def _paired_metrics(
    pairs: Sequence[EvaluatedPair],
    *,
    bootstrap_replicates: int,
    seed_key: str,
) -> dict:
    if not pairs:
        return {
            "paired_count": 0,
            "block_count": 0,
            "model_mae_mmol": None,
            "persistence_mae_mmol": None,
            "relative_improvement_pct": None,
            "relative_improvement_95_ci_pct": [None, None],
        }
    model_errors = [
        abs(pair.row.predicted_value - pair.row.actual_cgm)  # type: ignore[operator]
        for pair in pairs
    ]
    persistence_errors = [
        abs(pair.persistence_value - pair.row.actual_cgm)  # type: ignore[operator]
        for pair in pairs
    ]
    model_mae = sum(model_errors) / len(model_errors)
    persistence_mae = sum(persistence_errors) / len(persistence_errors)
    improvement = (
        100.0 * (persistence_mae - model_mae) / persistence_mae
        if persistence_mae > 0
        else None
    )
    blocks: dict[str, list[EvaluatedPair]] = {}
    for pair in pairs:
        blocks.setdefault(_session_day_key(pair), []).append(pair)
    bootstrap = []
    block_names = sorted(blocks)
    if len(block_names) >= 2 and bootstrap_replicates > 0:
        seed = int.from_bytes(
            sha256(
                f"{M4_EVALUATION_VERSION}|{seed_key}".encode("utf-8")
            ).digest()[:8],
            "big",
        )
        rng = random.Random(seed)
        for _ in range(bootstrap_replicates):
            sampled = [rng.choice(block_names) for _ in block_names]
            sampled_pairs = [
                pair
                for name in sampled
                for pair in blocks[name]
            ]
            model_total = sum(
                abs(pair.row.predicted_value - pair.row.actual_cgm)  # type: ignore[operator]
                for pair in sampled_pairs
            )
            persistence_total = sum(
                abs(pair.persistence_value - pair.row.actual_cgm)  # type: ignore[operator]
                for pair in sampled_pairs
            )
            if persistence_total > 0:
                bootstrap.append(
                    100.0
                    * (persistence_total - model_total)
                    / persistence_total
                )
    return {
        "paired_count": len(pairs),
        "block_count": len(blocks),
        "model_mae_mmol": round(model_mae, 4),
        "persistence_mae_mmol": round(persistence_mae, 4),
        "relative_improvement_pct": (
            round(improvement, 4) if improvement is not None else None
        ),
        "relative_improvement_95_ci_pct": [
            (
                round(_percentile(bootstrap, 0.025), 4)
                if bootstrap
                else None
            ),
            (
                round(_percentile(bootstrap, 0.975), 4)
                if bootstrap
                else None
            ),
        ],
        "bootstrap_replicates_requested": bootstrap_replicates,
        "bootstrap_replicates_valid": len(bootstrap),
        "bootstrap_unit": "user_id + sensor_source + UTC decision date",
    }


def _coverage(
    pairs: Sequence[EvaluatedPair],
    *,
    nominal: int,
) -> dict:
    if nominal == 80:
        def get_interval(row: ShadowEvaluationRow):
            return row.interval_low, row.interval_high
    elif nominal == 90:
        def get_interval(row: ShadowEvaluationRow):
            return row.interval_90_low, row.interval_90_high
    else:
        raise ValueError("only 80 and 90 percent intervals are supported")
    valid = []
    crossing = 0
    for pair in pairs:
        low, high = get_interval(pair.row)
        if low is None or high is None or pair.row.actual_cgm is None:
            continue
        if low > high:
            crossing += 1
            continue
        valid.append(low <= pair.row.actual_cgm <= high)
    return {
        "nominal_pct": nominal,
        "eligible_count": len(valid),
        "empirical_coverage_pct": (
            round(100.0 * sum(valid) / len(valid), 4) if valid else None
        ),
        "empirical_miscoverage_pct": (
            round(100.0 * (len(valid) - sum(valid)) / len(valid), 4)
            if valid
            else None
        ),
        "accepted_band_pct": (
            [75.0, 85.0] if nominal == 80 else [85.0, 95.0]
        ),
        "inside_accepted_band": (
            (
                75.0 <= 100.0 * sum(valid) / len(valid) <= 85.0
                if nominal == 80
                else 85.0 <= 100.0 * sum(valid) / len(valid) <= 95.0
            )
            if valid
            else None
        ),
        "crossing_interval_count": crossing,
    }


def _interval_consistency(pairs: Sequence[EvaluatedPair]) -> dict:
    eligible = [
        pair
        for pair in pairs
        if pair.row.interval_low is not None
        and pair.row.interval_high is not None
        and pair.row.predicted_value is not None
    ]
    ordered = [
        pair
        for pair in eligible
        if pair.row.interval_low <= pair.row.interval_high
    ]
    contains_point = [
        pair
        for pair in ordered
        if pair.row.interval_low
        <= pair.row.predicted_value
        <= pair.row.interval_high
    ]
    widths = [
        pair.row.interval_high - pair.row.interval_low
        for pair in ordered
    ]
    lower_offsets = [
        pair.row.predicted_value - pair.row.interval_low
        for pair in ordered
    ]
    upper_offsets = [
        pair.row.interval_high - pair.row.predicted_value
        for pair in ordered
    ]
    centers = [
        pair.row.predicted_value
        - (pair.row.interval_low + pair.row.interval_high) / 2.0
        for pair in ordered
    ]

    def average(values: Sequence[float]) -> float | None:
        return round(sum(values) / len(values), 4) if values else None

    return {
        "eligible_count": len(eligible),
        "ordered_interval_count": len(ordered),
        "crossing_interval_count": len(eligible) - len(ordered),
        "point_inside_interval_count": len(contains_point),
        "point_outside_interval_count": len(ordered) - len(contains_point),
        "point_inside_interval_pct": (
            round(100.0 * len(contains_point) / len(ordered), 4)
            if ordered
            else None
        ),
        "average_width_mmol": average(widths),
        "minimum_width_mmol": round(min(widths), 4) if widths else None,
        "maximum_width_mmol": round(max(widths), 4) if widths else None,
        "average_lower_offset_from_point_mmol": average(lower_offsets),
        "average_upper_offset_from_point_mmol": average(upper_offsets),
        "average_signed_point_minus_interval_center_mmol": average(centers),
        "persisted_row_invariant_pass": (
            bool(eligible)
            and len(eligible) == len(ordered) == len(contains_point)
        ),
    }


def _calibration(pairs: Sequence[EvaluatedPair]) -> dict:
    zones = {
        "overall": list(pairs),
        "rapid_change": [pair for pair in pairs if pair.rapid],
        "hypo_observed": [pair for pair in pairs if pair.hypo_observed],
    }
    return {
        zone: {
            "80pct": _coverage(values, nominal=80),
            "90pct": _coverage(values, nominal=90),
        }
        for zone, values in zones.items()
    }


def _independent_window_count(pairs: Sequence[EvaluatedPair]) -> int:
    by_scope: dict[tuple[str, str], list[datetime]] = {}
    for pair in pairs:
        by_scope.setdefault(
            (pair.row.user_id, pair.row.sensor_source), []
        ).append(pair.row.decision_at)
    count = 0
    spacing = timedelta(minutes=RAW_WINDOW_MINUTES)
    for timestamps in by_scope.values():
        last_selected = None
        for timestamp in sorted(set(timestamps)):
            if last_selected is None or timestamp - last_selected >= spacing:
                count += 1
                last_selected = timestamp
    return count


def _hypo_episode_count(pairs: Sequence[EvaluatedPair]) -> int:
    by_scope: dict[tuple[str, str], list[datetime]] = {}
    for pair in pairs:
        if pair.hypo_observed:
            by_scope.setdefault(
                (pair.row.user_id, pair.row.sensor_source), []
            ).append(pair.row.target_at)
    count = 0
    independence = timedelta(minutes=60)
    for timestamps in by_scope.values():
        previous = None
        for timestamp in sorted(set(timestamps)):
            if previous is None or timestamp - previous >= independence:
                count += 1
            previous = timestamp
    return count


def _p95(values: Iterable[float]) -> float | None:
    valid = sorted(value for value in values if math.isfinite(value))
    if not valid:
        return None
    index = max(0, math.ceil(0.95 * len(valid)) - 1)
    return valid[index]


def empty_m4_report(*, input_status: str, reason: str) -> dict:
    return evaluate_shadow_rows(
        (),
        input_status=input_status,
        input_reason=reason,
        input_sha256=None,
        input_schema={
            "columns": [],
            "has_90pct_interval_columns": False,
            "has_decision_cgm_column": False,
            "input_row_count": 0,
            "deduplicated_row_count": 0,
        },
        bootstrap_replicates=0,
    )


def evaluate_shadow_rows(
    rows: Sequence[ShadowEvaluationRow],
    *,
    input_status: str,
    input_reason: str,
    input_sha256: str | None,
    input_schema: Mapping[str, object],
    bootstrap_replicates: int,
) -> dict:
    ordered = tuple(
        sorted(
            rows,
            key=lambda item: (
                item.user_id,
                item.decision_at,
                item.sensor_source,
            ),
        )
    )
    pairs = build_evaluated_pairs(ordered)
    rapid = tuple(pair for pair in pairs if pair.rapid)
    independent_windows = _independent_window_count(pairs)
    rapid_blocks = len({_session_day_key(pair) for pair in rapid})
    hypo_episodes = _hypo_episode_count(pairs)
    interval_consistency = _interval_consistency(pairs)
    has_90 = bool(input_schema.get("has_90pct_interval_columns"))
    has_decision_cgm = bool(input_schema.get("has_decision_cgm_column"))
    sample_checks = {
        f"independent_60min_windows_at_least_{MIN_INDEPENDENT_WINDOWS}": (
            independent_windows >= MIN_INDEPENDENT_WINDOWS
        ),
        f"rapid_change_blocks_at_least_{MIN_RAPID_BLOCKS}": (
            rapid_blocks >= MIN_RAPID_BLOCKS
        ),
        f"independent_hypo_episodes_at_least_{MIN_HYPO_EPISODES}": (
            hypo_episodes >= MIN_HYPO_EPISODES
        ),
    }
    schema_checks = {
        "causal_decision_cgm_exported": (
            has_decision_cgm
            and any(row.decision_cgm is not None for row in ordered)
        ),
        "paired_persistence_reconstructable": bool(pairs),
        "80pct_interval_logged": any(
            row.interval_low is not None and row.interval_high is not None
            for row in ordered
        ),
        "90pct_interval_logged": (
            has_90
            and any(
                row.interval_90_low is not None
                and row.interval_90_high is not None
                for row in ordered
            )
        ),
        "persisted_interval_tuple_coherent": interval_consistency[
            "persisted_row_invariant_pass"
        ],
    }
    attempted = len(ordered)
    available = sum(row.available for row in ordered)
    eligible_rows = [
        row
        for row in ordered
        if is_eligible_shadow_attempt(status=row.status, reason=row.reason)
    ]
    eligible_available = sum(row.available for row in eligible_rows)
    contract_abstains = sum(
        row.reason in CONTRACT_ABSTAIN_REASONS for row in ordered
    )
    rolled_back = sum(row.reason == "shadow_rolled_back" for row in ordered)
    latency_p95 = _p95(
        row.latency_ms
        for row in eligible_rows
        if row.latency_ms is not None
    )
    output_availability = (
        100.0 * available / attempted if attempted else None
    )
    eligible_availability = (
        100.0 * eligible_available / len(eligible_rows)
        if eligible_rows
        else None
    )
    overall_point = _paired_metrics(
        pairs,
        bootstrap_replicates=bootstrap_replicates,
        seed_key=f"{input_sha256}|overall",
    )
    rapid_point = _paired_metrics(
        rapid,
        bootstrap_replicates=bootstrap_replicates,
        seed_key=f"{input_sha256}|rapid",
    )
    calibration = _calibration(pairs)
    sample_ready = all(sample_checks.values())
    schema_ready = all(schema_checks.values())
    state = (
        "READY_FOR_FROZEN_M4_EVALUATION"
        if sample_ready and schema_ready
        else "COLLECTING"
    )
    return {
        "report_version": M4_EVALUATION_VERSION,
        "scope": (
            "read-only prospective shadow progress; no training, serving "
            "change, holdout access or user-visible output"
        ),
        "input": {
            "status": input_status,
            "reason": input_reason,
            "sha256": input_sha256,
            **dict(input_schema),
        },
        "support": {
            "attempted_shadow_rows": attempted,
            "available_prediction_rows": available,
            "paired_point_rows": len(pairs),
            "independent_60min_windows": independent_windows,
            "rapid_change_rows": len(rapid),
            "independent_rapid_change_session_day_blocks": rapid_blocks,
            "independent_hypo_episodes": hypo_episodes,
            "minimums": {
                "independent_60min_windows": MIN_INDEPENDENT_WINDOWS,
                "rapid_change_blocks": MIN_RAPID_BLOCKS,
                "independent_hypo_episodes": MIN_HYPO_EPISODES,
            },
            "sample_checks": sample_checks,
            "sample_support_ready": sample_ready,
        },
        "point_model_vs_persistence": {
            "overall": overall_point,
            "rapid_change": rapid_point,
            "frozen_rapid_gate": (
                "lower paired 95% session-day block-bootstrap CI of "
                "relative MAE improvement >=10%"
            ),
        },
        "calibration": calibration,
        "interval_consistency": interval_consistency,
        "operations": {
            "availability_pct": (
                round(eligible_availability, 4)
                if eligible_availability is not None
                else None
            ),
            "eligible_availability_pct": (
                round(eligible_availability, 4)
                if eligible_availability is not None
                else None
            ),
            "attempt_output_availability_pct": (
                round(output_availability, 4)
                if output_availability is not None
                else None
            ),
            "abstain_rate_pct": (
                round(100.0 - output_availability, 4)
                if output_availability is not None
                else None
            ),
            "eligible_attempt_count": len(eligible_rows),
            "eligible_available_count": eligible_available,
            "contract_abstain_count": contract_abstains,
            "shadow_rolled_back_count": rolled_back,
            "p95_latency_ms": (
                round(latency_p95, 4) if latency_p95 is not None else None
            ),
            "rollback_thresholds": {
                "minimum_availability_pct": 95.0,
                "maximum_p95_latency_ms": 250.0,
            },
            "threshold_state": (
                "NOT_EVALUATED_NO_ROWS"
                if not ordered
                else {
                    "availability_below_floor": (
                        eligible_availability is not None
                        and eligible_availability < 95.0
                    ),
                    "p95_latency_above_limit": (
                        latency_p95 is not None and latency_p95 > 250.0
                    ),
                }
            ),
        },
        "drift_skew_reference": {
            "role": "signal only; personal prospective data are not the DCLP3 cohort",
            "m3_dclp3_rapid_improvement_pct": 19.31,
            "m3_dclp3_rapid_lower_95_ci_pct": 18.14,
            "m3_dclp3_80pct_coverage": {
                "overall": 75.85,
                "rapid_change": 75.20,
                "hypo_observed": 76.92,
            },
            "prospective_rapid_improvement_delta_pp": (
                round(
                    rapid_point["relative_improvement_pct"] - 19.31,
                    4,
                )
                if rapid_point["relative_improvement_pct"] is not None
                else None
            ),
        },
        "schema_checks": schema_checks,
        "schema_ready": schema_ready,
        "progress_state": state,
        "m4_verdict": "NOT_EVALUATED",
        "serving_approved": False,
        "guardrails": {
            "current_row_target_used_as_feature_or_persistence": False,
            "persistence_source": (
                "decision_cgm from the exact glucose_readings row that "
                "triggered decision_at, exported by a read-only join"
            ),
            "slope_uses_only_observation_timestamps_at_or_before_decision": True,
            "holdouts_opened": False,
            "model_trained": False,
            "serving_changed": False,
            "early_m4_verdict_allowed": False,
        },
    }

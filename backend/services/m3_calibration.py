"""M3 quantile and leakage-safe conformal calibration primitives.

All calibration scores come from subjects excluded from the corresponding
model fit.  Adaptive updates become visible only after their +30 minute target
time, preserving the same point-in-time boundary as ``cgm-contract-v2``.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import math
from typing import Mapping, Sequence

import numpy as np

from services.cgm_backtest import RAPID_RATE_MMOL_PER_MIN, CgmSample
from services.model_a_features import cgm_feature_vector


CALIBRATION_VERSION = "m3-calibration-v1"
HYPO_RECALIBRATION_VERSION = "m3-hypo-recalibration-v1"
HYPO_GENERALIZATION_VERSION = "m3-hypo-generalization-v1"
QUANTILES = (0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95)
NOMINAL_COVERAGES = (0.50, 0.80, 0.90)
ADAPTIVE_WINDOW = 500
ADAPTIVE_MIN_SCORES = 100

QUANTILE_LIGHTGBM_PARAMS = {
    "n_estimators": 240,
    "learning_rate": 0.03,
    "num_leaves": 15,
    "max_depth": 5,
    "min_child_samples": 50,
    "subsample": 1.0,
    "colsample_bytree": 0.85,
    "reg_lambda": 1.0,
    "random_state": 20260717,
    "n_jobs": 1,
    "deterministic": True,
    "force_col_wise": True,
    "verbosity": -1,
}


@dataclass(frozen=True)
class QuantilePrediction:
    sample: CgmSample
    values: Mapping[float, float]


@dataclass(frozen=True)
class CalibratedPrediction:
    sample: CgmSample
    raw_bounds: Mapping[float, tuple[float, float]]
    fixed_bounds: Mapping[float, tuple[float, float]]
    adaptive_bounds: Mapping[float, tuple[float, float]]


def _matrix(samples: Sequence[CgmSample]) -> tuple[np.ndarray, np.ndarray, list[CgmSample]]:
    rows: list[tuple[float, ...]] = []
    targets: list[float] = []
    selected: list[CgmSample] = []
    for sample in samples:
        features = cgm_feature_vector(sample)
        if features is None:
            continue
        rows.append(features)
        targets.append(sample.observed)
        selected.append(sample)
    width = len(rows[0]) if rows else 0
    return (
        np.asarray(rows, dtype=float).reshape((-1, width)),
        np.asarray(targets, dtype=float),
        selected,
    )


def select_calibration_subjects(
    train_subject_ids: Sequence[str],
    *,
    fold_id: str,
    fraction: float = 0.20,
) -> tuple[str, ...]:
    """Freeze a deterministic subject-disjoint inner calibration split."""

    ordered = sorted(
        set(train_subject_ids),
        key=lambda subject_id: sha256(
            f"{CALIBRATION_VERSION}|{fold_id}|{subject_id}".encode("utf-8")
        ).hexdigest(),
    )
    if len(ordered) < 3:
        raise ValueError("at least three training subjects are required")
    count = max(1, min(len(ordered) - 2, round(len(ordered) * fraction)))
    return tuple(sorted(ordered[:count]))


def fit_quantile_models(
    samples: Sequence[CgmSample],
    *,
    quantiles: Sequence[float] = QUANTILES,
) -> tuple[dict[float, object], int]:
    from lightgbm import LGBMRegressor

    matrix, targets, selected = _matrix(samples)
    if len(selected) < 100:
        raise ValueError("fewer than 100 strict feature rows for quantile fit")
    models: dict[float, object] = {}
    for quantile in quantiles:
        model = LGBMRegressor(
            objective="quantile",
            alpha=float(quantile),
            **QUANTILE_LIGHTGBM_PARAMS,
        )
        model.fit(matrix, targets)
        models[float(quantile)] = model
    return models, len(selected)


def predict_quantiles(
    models: Mapping[float, object],
    samples: Sequence[CgmSample],
) -> tuple[QuantilePrediction, ...]:
    matrix, _, selected = _matrix(samples)
    if not selected:
        return ()
    quantiles = sorted(models)
    columns = [np.asarray(models[q].predict(matrix), dtype=float) for q in quantiles]
    raw = np.column_stack(columns)
    # Rearrangement is a deterministic non-crossing constraint at prediction time.
    ordered = np.sort(raw, axis=1)
    return tuple(
        QuantilePrediction(
            sample=sample,
            values={q: float(value) for q, value in zip(quantiles, row)},
        )
        for sample, row in zip(selected, ordered)
        if all(math.isfinite(float(value)) for value in row)
    )


def interval_quantiles(nominal_coverage: float) -> tuple[float, float]:
    alpha = 1.0 - nominal_coverage
    return round(alpha / 2.0, 10), round(1.0 - alpha / 2.0, 10)


def conformity_score(
    prediction: QuantilePrediction,
    nominal_coverage: float,
) -> float:
    low_q, high_q = interval_quantiles(nominal_coverage)
    low = prediction.values[low_q]
    high = prediction.values[high_q]
    observed = prediction.sample.observed
    return max(low - observed, observed - high, 0.0)


def conformal_quantile(scores: Sequence[float], nominal_coverage: float) -> float:
    """Finite-sample split-conformal quantile using the conservative order stat."""

    if not scores:
        raise ValueError("conformal calibration requires at least one score")
    alpha = 1.0 - nominal_coverage
    probability = min(1.0, math.ceil((len(scores) + 1) * (1.0 - alpha)) / len(scores))
    return float(np.quantile(np.asarray(scores, dtype=float), probability, method="higher"))


def base_conformal_offsets(
    calibration: Sequence[QuantilePrediction],
) -> dict[float, float]:
    return {
        nominal: conformal_quantile(
            [conformity_score(item, nominal) for item in calibration],
            nominal,
        )
        for nominal in NOMINAL_COVERAGES
    }


def calibrate_predictions(
    predictions: Sequence[QuantilePrediction],
    *,
    base_offsets: Mapping[float, float],
    adaptive: bool,
    group_by_sample: Mapping[str, str] | None = None,
) -> tuple[CalibratedPrediction, ...]:
    """Apply fixed CQR and optional causal rolling per-subject adaptation."""

    grouped: dict[str, list[QuantilePrediction]] = defaultdict(list)
    for item in predictions:
        group = (
            group_by_sample[item.sample.sample_id]
            if group_by_sample is not None
            else item.sample.session_id
        )
        grouped[group].append(item)

    result: list[CalibratedPrediction] = []
    for group in sorted(grouped):
        ordered = sorted(
            grouped[group],
            key=lambda item: (item.sample.decision_at, item.sample.sample_id),
        )
        histories: dict[float, list[float]] = {
            nominal: [] for nominal in NOMINAL_COVERAGES
        }
        pending: list[QuantilePrediction] = []
        for item in ordered:
            newly_known = [
                prior for prior in pending if prior.sample.target_at <= item.sample.decision_at
            ]
            pending = [
                prior for prior in pending if prior.sample.target_at > item.sample.decision_at
            ]
            for prior in newly_known:
                for nominal in NOMINAL_COVERAGES:
                    histories[nominal].append(conformity_score(prior, nominal))

            raw_bounds: dict[float, tuple[float, float]] = {}
            fixed_bounds: dict[float, tuple[float, float]] = {}
            adaptive_bounds: dict[float, tuple[float, float]] = {}
            for nominal in NOMINAL_COVERAGES:
                low_q, high_q = interval_quantiles(nominal)
                low, high = item.values[low_q], item.values[high_q]
                raw_bounds[nominal] = (low, high)
                fixed_qhat = float(base_offsets[nominal])
                fixed_bounds[nominal] = (low - fixed_qhat, high + fixed_qhat)
                history = histories[nominal][-ADAPTIVE_WINDOW:]
                qhat = fixed_qhat
                if adaptive and len(history) >= ADAPTIVE_MIN_SCORES:
                    qhat = conformal_quantile(history, nominal)
                adaptive_bounds[nominal] = (low - qhat, high + qhat)
            result.append(
                CalibratedPrediction(
                    sample=item.sample,
                    raw_bounds=raw_bounds,
                    fixed_bounds=fixed_bounds,
                    adaptive_bounds=adaptive_bounds,
                )
            )
            pending.append(item)
    return tuple(sorted(result, key=lambda item: item.sample.sample_id))


def summarize_coverage(
    predictions: Sequence[CalibratedPrediction],
    *,
    bounds_kind: str,
) -> dict:
    if bounds_kind not in {"raw", "fixed", "adaptive"}:
        raise ValueError(f"unsupported bounds kind: {bounds_kind}")
    output: dict[str, dict[str, dict]] = {}
    zones = {
        "overall": lambda item: True,
        "rapid_change": lambda item: (
            item.sample.slope_mmol_per_min is not None
            and abs(item.sample.slope_mmol_per_min) >= RAPID_RATE_MMOL_PER_MIN
        ),
        "hypo_observed": lambda item: item.sample.observed < 3.9,
    }
    for zone, predicate in zones.items():
        selected = [item for item in predictions if predicate(item)]
        zone_result: dict[str, dict] = {}
        for nominal in NOMINAL_COVERAGES:
            covered = 0
            widths: list[float] = []
            for item in selected:
                if bounds_kind == "raw":
                    low, high = item.raw_bounds[nominal]
                elif bounds_kind == "fixed":
                    low, high = item.fixed_bounds[nominal]
                else:
                    low, high = item.adaptive_bounds[nominal]
                covered += int(low <= item.sample.observed <= high)
                widths.append(high - low)
            zone_result[f"{int(nominal * 100)}pct"] = {
                "nominal_coverage_pct": round(nominal * 100.0, 1),
                "sample_count": len(selected),
                "empirical_coverage_pct": (
                    round(100.0 * covered / len(selected), 3) if selected else None
                ),
                "mean_width_mmol": (
                    round(float(np.mean(widths)), 4) if widths else None
                ),
            }
        output[zone] = zone_result
    return output


def non_crossing_violations(predictions: Sequence[QuantilePrediction]) -> int:
    violations = 0
    for item in predictions:
        values = [item.values[q] for q in sorted(item.values)]
        violations += int(any(left > right for left, right in zip(values, values[1:])))
    return violations


def _causal_band(prediction: QuantilePrediction, method: str) -> str:
    return causal_recalibration_band(
        anchor_value=prediction.sample.anchor.value,
        slope_mmol_per_min=prediction.sample.slope_mmol_per_min or 0.0,
        method=method,
    )


def causal_recalibration_band(
    *,
    anchor_value: float,
    slope_mmol_per_min: float,
    method: str,
) -> str:
    """Return the frozen serving-safe band using information available at t."""

    anchor = anchor_value
    slope = slope_mmol_per_min
    if method == "mondrian_current_zone":
        if anchor < 3.9:
            return "hypo_now"
        if anchor > 10.0:
            return "hyper_now"
        return "normo_now"
    if method.startswith("asymmetric_falling_low"):
        return "falling_low" if anchor < 5.5 or slope < -0.05 else "other"
    return "global"


def _difficulty_scale(
    prediction: QuantilePrediction,
    nominal_coverage: float,
    *,
    method: str,
) -> float:
    low_q, high_q = interval_quantiles(nominal_coverage)
    raw_width = max(0.1, prediction.values[high_q] - prediction.values[low_q])
    if method != "normalized_local_difficulty":
        return 1.0
    anchor = prediction.sample.anchor.value
    slope = prediction.sample.slope_mmol_per_min or 0.0
    # Fully causal, frozen difficulty proxy.  It combines model-reported spread
    # with extra scale near the low boundary and during a downward trajectory.
    low_proximity = max(0.0, 5.5 - anchor)
    downward_rate = max(0.0, -slope)
    return max(0.25, raw_width + 0.75 * low_proximity + 5.0 * downward_rate)


def _signed_conformal_quantile(
    scores: Sequence[float],
    *,
    miscoverage: float,
) -> float:
    if not 0.0 < miscoverage < 1.0:
        raise ValueError("miscoverage must be strictly between zero and one")
    return conformal_quantile(scores, 1.0 - miscoverage)


def _tail_allocation(
    method: str,
    band: str,
    nominal_coverage: float,
) -> tuple[float, float]:
    alpha = 1.0 - nominal_coverage
    if method == "asymmetric_falling_low_moderate" and band == "falling_low":
        return alpha * 0.25, alpha * 0.75
    if method == "asymmetric_falling_low_hybrid" and band == "falling_low":
        lower_share = 0.25 if nominal_coverage == 0.50 else 0.10
        return alpha * lower_share, alpha * (1.0 - lower_share)
    generalization_lower_shares = {
        "asymmetric_falling_low_tail075": 0.075,
        "asymmetric_falling_low_tail050": 0.050,
        "asymmetric_falling_low_tail025": 0.025,
        "asymmetric_falling_low_tail010": 0.010,
    }
    if method in generalization_lower_shares and band == "falling_low":
        # Keep the already-passing 50% and 80% intervals identical to v11.
        # Only the sparse 90% lower tail becomes progressively conservative.
        lower_share = (
            generalization_lower_shares[method]
            if nominal_coverage == 0.90
            else (0.25 if nominal_coverage == 0.50 else 0.10)
        )
        return alpha * lower_share, alpha * (1.0 - lower_share)
    if method == "asymmetric_falling_low_strong" and band == "falling_low":
        return alpha * 0.10, alpha * 0.90
    return alpha / 2.0, alpha / 2.0


def fit_recalibration_profile(
    calibration: Sequence[QuantilePrediction],
    *,
    method: str,
    minimum_band_scores: int = 100,
) -> dict:
    """Fit a serialisable causal recalibration profile on calibration subjects."""

    supported = {
        "global_symmetric",
        "mondrian_current_zone",
        "normalized_local_difficulty",
        "asymmetric_falling_low_moderate",
        "asymmetric_falling_low_hybrid",
        "asymmetric_falling_low_strong",
        "asymmetric_falling_low_tail075",
        "asymmetric_falling_low_tail050",
        "asymmetric_falling_low_tail025",
        "asymmetric_falling_low_tail010",
    }
    if method not in supported:
        raise ValueError(f"unsupported recalibration method: {method}")
    if not calibration:
        raise ValueError("empty recalibration sample")

    profile: dict = {
        "version": (
            HYPO_GENERALIZATION_VERSION
            if method.startswith("asymmetric_falling_low_tail")
            else HYPO_RECALIBRATION_VERSION
        ),
        "method": method,
        "minimum_band_scores": minimum_band_scores,
        "causal_inputs": [
            "anchor.value",
            "slope_mmol_per_min",
            "raw_quantile_width",
        ],
        "bands": {},
        "fallback": {},
    }
    for nominal in NOMINAL_COVERAGES:
        nominal_key = f"{int(nominal * 100)}pct"
        global_scores = [conformity_score(item, nominal) for item in calibration]
        if method == "normalized_local_difficulty":
            global_scores = [
                conformity_score(item, nominal)
                / _difficulty_scale(item, nominal, method=method)
                for item in calibration
            ]
        profile["fallback"][nominal_key] = {
            "symmetric_qhat": conformal_quantile(global_scores, nominal),
            "sample_count": len(global_scores),
        }

    bands = sorted({_causal_band(item, method) for item in calibration})
    for band in bands:
        selected = [item for item in calibration if _causal_band(item, method) == band]
        band_profile: dict = {"sample_count": len(selected), "nominal": {}}
        for nominal in NOMINAL_COVERAGES:
            nominal_key = f"{int(nominal * 100)}pct"
            if method.startswith("asymmetric_falling_low"):
                low_q, high_q = interval_quantiles(nominal)
                lower_scores = [
                    item.values[low_q] - item.sample.observed for item in selected
                ]
                upper_scores = [
                    item.sample.observed - item.values[high_q] for item in selected
                ]
                lower_alpha, upper_alpha = _tail_allocation(method, band, nominal)
                if len(selected) >= minimum_band_scores:
                    band_profile["nominal"][nominal_key] = {
                        "lower_qhat": _signed_conformal_quantile(
                            lower_scores, miscoverage=lower_alpha
                        ),
                        "upper_qhat": _signed_conformal_quantile(
                            upper_scores, miscoverage=upper_alpha
                        ),
                        "lower_miscoverage": lower_alpha,
                        "upper_miscoverage": upper_alpha,
                    }
            else:
                scores = [conformity_score(item, nominal) for item in selected]
                if method == "normalized_local_difficulty":
                    scores = [
                        conformity_score(item, nominal)
                        / _difficulty_scale(item, nominal, method=method)
                        for item in selected
                    ]
                if len(scores) >= minimum_band_scores:
                    band_profile["nominal"][nominal_key] = {
                        "symmetric_qhat": conformal_quantile(scores, nominal)
                    }
        profile["bands"][band] = band_profile
    return profile


def _nested_bounds(
    values: Mapping[float, tuple[float, float]],
) -> dict[float, tuple[float, float]]:
    """Deterministically enforce non-empty nested 50/80/90 intervals."""

    cleaned = {}
    for nominal, (low, high) in values.items():
        if low > high:
            midpoint = (low + high) / 2.0
            low = high = midpoint
        cleaned[nominal] = (float(low), float(high))
    low50, high50 = cleaned[0.50]
    low80, high80 = cleaned[0.80]
    low90, high90 = cleaned[0.90]
    nested80 = (min(low80, low50), max(high80, high50))
    nested90 = (min(low90, nested80[0]), max(high90, nested80[1]))
    return {
        0.50: (low50, high50),
        0.80: nested80,
        0.90: nested90,
    }


def fixed_bounds_from_recalibration_profile(
    *,
    quantile_values: Mapping[float, float],
    anchor_value: float,
    slope_mmol_per_min: float,
    profile: Mapping,
) -> dict[float, tuple[float, float]]:
    """Apply the exact frozen fixed profile used by lightweight serving."""

    method = str(profile["method"])
    band = causal_recalibration_band(
        anchor_value=anchor_value,
        slope_mmol_per_min=slope_mmol_per_min,
        method=method,
    )
    bounds = {}
    for nominal in NOMINAL_COVERAGES:
        nominal_key = f"{int(nominal * 100)}pct"
        low_q, high_q = interval_quantiles(nominal)
        low, high = quantile_values[low_q], quantile_values[high_q]
        band_values = (
            profile["bands"].get(band, {}).get("nominal", {}).get(nominal_key)
        )
        fallback = profile["fallback"][nominal_key]
        if method.startswith("asymmetric_falling_low") and band_values:
            bounds[nominal] = (
                low - float(band_values["lower_qhat"]),
                high + float(band_values["upper_qhat"]),
            )
            continue
        qhat = float((band_values or fallback)["symmetric_qhat"])
        if method == "normalized_local_difficulty":
            raw_width = max(0.1, high - low)
            scale = max(
                0.25,
                raw_width
                + 0.75 * max(0.0, 5.5 - anchor_value)
                + 5.0 * max(0.0, -slope_mmol_per_min),
            )
        else:
            scale = 1.0
        bounds[nominal] = (low - qhat * scale, high + qhat * scale)
    return _nested_bounds(bounds)


def calibrate_with_profile(
    predictions: Sequence[QuantilePrediction],
    *,
    profile: Mapping,
    group_by_sample: Mapping[str, str],
    adaptive: bool,
) -> tuple[CalibratedPrediction, ...]:
    """Apply a frozen profile with causal per-subject rolling updates."""

    method = str(profile["method"])
    minimum_scores = int(profile["minimum_band_scores"])
    grouped: dict[str, list[QuantilePrediction]] = defaultdict(list)
    for item in predictions:
        grouped[group_by_sample[item.sample.sample_id]].append(item)

    output: list[CalibratedPrediction] = []
    for group in sorted(grouped):
        ordered = sorted(
            grouped[group],
            key=lambda item: (item.sample.decision_at, item.sample.sample_id),
        )
        histories: dict[tuple[str, float, str], list[float]] = defaultdict(list)
        pending: list[QuantilePrediction] = []
        for item in ordered:
            newly_known = [
                prior
                for prior in pending
                if prior.sample.target_at <= item.sample.decision_at
            ]
            pending = [
                prior
                for prior in pending
                if prior.sample.target_at > item.sample.decision_at
            ]
            for prior in newly_known:
                prior_band = _causal_band(prior, method)
                for nominal in NOMINAL_COVERAGES:
                    low_q, high_q = interval_quantiles(nominal)
                    if method.startswith("asymmetric_falling_low"):
                        histories[(prior_band, nominal, "lower")].append(
                            prior.values[low_q] - prior.sample.observed
                        )
                        histories[(prior_band, nominal, "upper")].append(
                            prior.sample.observed - prior.values[high_q]
                        )
                    else:
                        score = conformity_score(prior, nominal)
                        score /= _difficulty_scale(prior, nominal, method=method)
                        histories[(prior_band, nominal, "symmetric")].append(score)

            band = _causal_band(item, method)
            raw_bounds: dict[float, tuple[float, float]] = {}
            fixed_bounds: dict[float, tuple[float, float]] = {}
            adaptive_bounds: dict[float, tuple[float, float]] = {}
            for nominal in NOMINAL_COVERAGES:
                nominal_key = f"{int(nominal * 100)}pct"
                low_q, high_q = interval_quantiles(nominal)
                low, high = item.values[low_q], item.values[high_q]
                raw_bounds[nominal] = (low, high)
                band_values = (
                    profile["bands"].get(band, {}).get("nominal", {}).get(nominal_key)
                )
                fallback = profile["fallback"][nominal_key]
                if method.startswith("asymmetric_falling_low") and band_values:
                    fixed_lower = float(band_values["lower_qhat"])
                    fixed_upper = float(band_values["upper_qhat"])
                    lower_alpha, upper_alpha = _tail_allocation(method, band, nominal)
                    lower_history = histories[(band, nominal, "lower")][-ADAPTIVE_WINDOW:]
                    upper_history = histories[(band, nominal, "upper")][-ADAPTIVE_WINDOW:]
                    adaptive_lower, adaptive_upper = fixed_lower, fixed_upper
                    if adaptive and len(lower_history) >= minimum_scores:
                        adaptive_lower = _signed_conformal_quantile(
                            lower_history, miscoverage=lower_alpha
                        )
                    if adaptive and len(upper_history) >= minimum_scores:
                        adaptive_upper = _signed_conformal_quantile(
                            upper_history, miscoverage=upper_alpha
                        )
                    fixed_bounds[nominal] = (
                        low - fixed_lower,
                        high + fixed_upper,
                    )
                    adaptive_bounds[nominal] = (
                        low - adaptive_lower,
                        high + adaptive_upper,
                    )
                else:
                    fixed_qhat = float(
                        (band_values or fallback)["symmetric_qhat"]
                    )
                    history = histories[(band, nominal, "symmetric")][
                        -ADAPTIVE_WINDOW:
                    ]
                    adaptive_qhat = fixed_qhat
                    if adaptive and len(history) >= minimum_scores:
                        adaptive_qhat = conformal_quantile(history, nominal)
                    scale = _difficulty_scale(item, nominal, method=method)
                    fixed_bounds[nominal] = (
                        low - fixed_qhat * scale,
                        high + fixed_qhat * scale,
                    )
                    adaptive_bounds[nominal] = (
                        low - adaptive_qhat * scale,
                        high + adaptive_qhat * scale,
                    )
            output.append(
                CalibratedPrediction(
                    sample=item.sample,
                    raw_bounds=_nested_bounds(raw_bounds),
                    fixed_bounds=_nested_bounds(fixed_bounds),
                    adaptive_bounds=_nested_bounds(adaptive_bounds),
                )
            )
            pending.append(item)
    return tuple(sorted(output, key=lambda item: item.sample.sample_id))


def interval_nesting_violations(
    predictions: Sequence[CalibratedPrediction],
    *,
    bounds_kind: str = "adaptive",
) -> int:
    violations = 0
    for item in predictions:
        bounds = (
            item.adaptive_bounds
            if bounds_kind == "adaptive"
            else item.fixed_bounds
        )
        low50, high50 = bounds[0.50]
        low80, high80 = bounds[0.80]
        low90, high90 = bounds[0.90]
        violations += int(
            not (low90 <= low80 <= low50 <= high50 <= high80 <= high90)
        )
    return violations

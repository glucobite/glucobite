"""Deterministic observational baselines for Model B M1.

These helpers predict either the historically delivered action or its observed
post-meal outcome.  They never claim that an unadministered dose would have
produced a better outcome.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import math
from typing import Mapping, Sequence

import numpy as np


MODEL_B_M1_VERSION = "model-b-m1-observational-baselines-v1"
RIDGE_L2 = 10.0
BOOTSTRAP_SEED = 20260720
BOOTSTRAP_REPLICATES = 4000
TARGET_CGM_MMOL = 6.1


@dataclass(frozen=True)
class RidgeState:
    medians: tuple[float, ...]
    means: tuple[float, ...]
    scales: tuple[float, ...]
    coefficients: tuple[float, ...]
    intercept: float


def calculator_like_dose(
    *,
    carbs_g: float,
    cgm_mmol: float,
    slope_mmol_per_min: float,
    causal_iob_units: float,
    icr_g_per_unit: float,
    isf_mmol_per_unit: float,
    target_mmol: float = TARGET_CGM_MMOL,
) -> float:
    """Production-formula comparator without DB/profile access."""

    values = (
        carbs_g,
        cgm_mmol,
        slope_mmol_per_min,
        causal_iob_units,
        icr_g_per_unit,
        isf_mmol_per_unit,
    )
    if not all(math.isfinite(float(value)) for value in values):
        raise ValueError("calculator inputs must be finite")
    if carbs_g <= 0 or icr_g_per_unit <= 0 or isf_mmol_per_unit <= 0:
        raise ValueError("carbs, ICR and ISF must be positive")
    if cgm_mmol < 3.9:
        return 0.0
    meal = carbs_g / icr_g_per_unit
    correction = (cgm_mmol - target_mmol) / isf_mmol_per_unit
    if slope_mmol_per_min < 0 and correction > 0:
        predicted = cgm_mmol + slope_mmol_per_min * 30.0
        correction = min(
            correction,
            max(0.0, (predicted - target_mmol) / isf_mmol_per_unit),
        )
    trend = -0.5 if slope_mmol_per_min < -0.05 else 0.0
    if slope_mmol_per_min > 0.05:
        trend = 0.5
    raw = meal + correction - causal_iob_units + trend
    if raw <= 0:
        return 0.0
    return round(max(0.5, min(raw, meal * 2.0, 25.0)), 1)


def fit_calculator_parameters(
    rows: Sequence[Mapping[str, float]],
) -> dict[str, float]:
    """Fit only rule parameters on the training partition.

    The production profile snapshot is absent from the research export.  A
    deterministic train-only grid therefore gives the existing ICR/ISF formula
    its strongest leakage-safe parameters without pretending exact UI parity.
    """

    if not rows:
        raise ValueError("calculator parameter fit requires rows")
    best: tuple[float, float, float] | None = None
    for icr in np.arange(4.0, 30.0001, 1.0):
        for isf in np.arange(0.5, 6.0001, 0.25):
            errors = []
            for row in rows:
                predicted = calculator_like_dose(
                    carbs_g=float(row["carbs_g"]),
                    cgm_mmol=float(row["cgm_mmol"]),
                    slope_mmol_per_min=float(row["slope_mmol_per_min"]),
                    causal_iob_units=float(row["causal_iob_units"]),
                    icr_g_per_unit=float(icr),
                    isf_mmol_per_unit=float(isf),
                )
                errors.append(abs(predicted - float(row["dose_units"])))
            score = float(np.mean(errors))
            candidate = (score, float(icr), float(isf))
            if best is None or candidate < best:
                best = candidate
    assert best is not None
    return {
        "icr_g_per_unit": best[1],
        "isf_mmol_per_unit": best[2],
        "train_dose_mae_units": round(best[0], 6),
    }


def _prepare_matrix(
    values: np.ndarray,
    *,
    medians: np.ndarray | None = None,
    means: np.ndarray | None = None,
    scales: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    matrix = np.asarray(values, dtype=float)
    if matrix.ndim != 2:
        raise ValueError("ridge values must be a 2D matrix")
    if medians is None:
        medians = np.asarray(
            [
                float(np.median(column[np.isfinite(column)]))
                if np.any(np.isfinite(column))
                else 0.0
                for column in matrix.T
            ],
            dtype=float,
        )
    filled = np.where(np.isfinite(matrix), matrix, medians)
    if means is None:
        means = filled.mean(axis=0)
    if scales is None:
        scales = filled.std(axis=0)
        scales = np.where(scales > 1e-9, scales, 1.0)
    return (filled - means) / scales, medians, means, scales


def fit_ridge(
    values: np.ndarray,
    target: np.ndarray,
    *,
    l2: float = RIDGE_L2,
) -> RidgeState:
    matrix, medians, means, scales = _prepare_matrix(values)
    y = np.asarray(target, dtype=float)
    if len(matrix) != len(y) or len(y) == 0:
        raise ValueError("ridge values and target must align and be non-empty")
    design = np.column_stack((np.ones(len(matrix)), matrix))
    penalty = np.eye(design.shape[1]) * float(l2)
    penalty[0, 0] = 0.0
    coefficients = np.linalg.solve(
        design.T @ design + penalty,
        design.T @ y,
    )
    return RidgeState(
        medians=tuple(float(value) for value in medians),
        means=tuple(float(value) for value in means),
        scales=tuple(float(value) for value in scales),
        coefficients=tuple(float(value) for value in coefficients[1:]),
        intercept=float(coefficients[0]),
    )


def predict_ridge(state: RidgeState, values: np.ndarray) -> np.ndarray:
    matrix, _, _, _ = _prepare_matrix(
        values,
        medians=np.asarray(state.medians),
        means=np.asarray(state.means),
        scales=np.asarray(state.scales),
    )
    return state.intercept + matrix @ np.asarray(state.coefficients)


def paired_block_bootstrap_improvement(
    *,
    observed: Sequence[float],
    baseline: Sequence[float],
    candidate: Sequence[float],
    block_ids: Sequence[str],
    replicates: int = BOOTSTRAP_REPLICATES,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, float | int | None]:
    """Paired percent MAE improvement with deterministic block bootstrap."""

    y = np.asarray(observed, dtype=float)
    left = np.asarray(baseline, dtype=float)
    right = np.asarray(candidate, dtype=float)
    blocks = np.asarray(block_ids, dtype=object)
    if not (len(y) == len(left) == len(right) == len(blocks)):
        raise ValueError("paired arrays must align")
    if len(y) == 0:
        return {
            "sample_count": 0,
            "block_count": 0,
            "baseline_mae": None,
            "candidate_mae": None,
            "improvement_pct": None,
            "ci95_low_pct": None,
            "ci95_high_pct": None,
        }
    baseline_error = np.abs(left - y)
    candidate_error = np.abs(right - y)
    unique = np.asarray(sorted(set(str(value) for value in blocks)), dtype=object)
    by_block = {
        value: np.flatnonzero(blocks.astype(str) == value) for value in unique
    }

    def improvement(indices: np.ndarray) -> float:
        baseline_mae = float(np.mean(baseline_error[indices]))
        candidate_mae = float(np.mean(candidate_error[indices]))
        if baseline_mae <= 0:
            return 0.0
        return 100.0 * (baseline_mae - candidate_mae) / baseline_mae

    point_indices = np.arange(len(y), dtype=np.int64)
    point = improvement(point_indices)
    rng = np.random.default_rng(seed)
    boot = np.empty(replicates, dtype=float)
    for index in range(replicates):
        selected = rng.choice(unique, size=len(unique), replace=True)
        indices = np.concatenate([by_block[str(value)] for value in selected])
        boot[index] = improvement(indices)
    return {
        "sample_count": len(y),
        "block_count": len(unique),
        "baseline_mae": round(float(np.mean(baseline_error)), 6),
        "candidate_mae": round(float(np.mean(candidate_error)), 6),
        "improvement_pct": round(point, 6),
        "ci95_low_pct": round(float(np.quantile(boot, 0.025)), 6),
        "ci95_high_pct": round(float(np.quantile(boot, 0.975)), 6),
    }


def deterministic_fold(subject_key: str, *, fold_count: int = 5) -> int:
    digest = sha256(
        f"{MODEL_B_M1_VERSION}|{subject_key}".encode("utf-8")
    ).digest()
    return int.from_bytes(digest[:8], "big") % fold_count

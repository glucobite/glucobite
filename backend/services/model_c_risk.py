"""Model C M1 risk-dataset, baseline, metric, and calibration primitives.

The public-data path deliberately selects non-overlapping 240-minute action
windows before labels are inspected.  The returned features are causal at the
dose timestamp; later insulin is retained only as an evaluation stratum.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import math
from typing import Mapping, Sequence

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    roc_auc_score,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

# ⭐ B7 (2. 10. 2026): GLOBÁLNÍ VERZE parametrů IOB (= hodnoty před B7, `iob_service.INSULIN_SUBTYPE_PARAMS`) — vědomě, výzkumný model / featury natrénovaného bundlu; ⛔ ne per-uživatelské `user_iob_settings` (runbook B7.5).
from services.iob_service import _get_iob_params_for_subtype
from services.model_a_features import FEATURE_NAMES as MODEL_A_FEATURE_NAMES
from services.model_c_data_contract import (
    DEFAULT_EDGE_TOLERANCE,
    DEFAULT_MAXIMUM_GAP,
    IOB_LOOKBACK,
    OUTCOME_HORIZON,
    detect_low_runs,
)


# V6-A / INT07: v2 = hustý builder používá tutéž definici labelu jako
# evaluate_dose_action (celých 15 min uvnitř okna 240 min).
MODEL_C_M1_VERSION = "model-c-m1-risk-v2-complete-window-label"
# V6-A / RS03: shodné pravděpodobnosti se nikdy nedělí mezi biny.
CALIBRATION_METRIC_VERSION = "equal-frequency-tie-preserving-v2"
MODEL_C_M1_SPLIT_VERSION = "model-c-m1-subject-cv-v1"
MODEL_C_M1_FEATURE_VERSION = "model-c-m1-core-model-a-v1"
OUTER_FOLDS = 5
CALIBRATION_FRACTION = 0.20
LARGE_SUBSEQUENT_INSULIN_UNITS = 2.0
BOOTSTRAP_REPLICATES = 4_000
BOOTSTRAP_SEED = 20260720

RISK_FEATURE_NAMES = (
    "dose_units",
    "causal_iob_units",
    *MODEL_A_FEATURE_NAMES,
    "time_of_day_sin",
    "time_of_day_cos",
)
CORE_LOGISTIC_FEATURE_NAMES = (
    "dose_units",
    "causal_iob_units",
    "cgm_lag_0m",
    "ols_slope_30m",
    "time_of_day_sin",
    "time_of_day_cos",
)

LIGHTGBM_PARAMS = {
    "objective": "binary",
    "n_estimators": 180,
    "learning_rate": 0.035,
    "num_leaves": 15,
    "max_depth": 5,
    "min_child_samples": 80,
    "subsample": 1.0,
    "colsample_bytree": 0.90,
    "reg_lambda": 1.0,
    "class_weight": "balanced",
    "random_state": 20260720,
    "n_jobs": 1,
    "deterministic": True,
    "force_col_wise": True,
    "verbosity": -1,
}


@dataclass(frozen=True)
class SubjectRiskDataset:
    subject_id: str
    features: np.ndarray
    labels: np.ndarray
    decision_times_ns: np.ndarray
    subsequent_insulin_units: np.ndarray
    later_dose: np.ndarray
    candidate_dose_count: int
    clean_dose_count: int
    independent_example_count: int
    dropped_after_independent_selection_count: int


def _deduplicate_cgm(
    times_ns: np.ndarray,
    values_mgdl: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    times = np.asarray(times_ns, dtype=np.int64)
    values = np.asarray(values_mgdl, dtype=float)
    valid = (
        (times != np.iinfo(np.int64).min)
        & np.isfinite(values)
        & (values >= 9.0)
        & (values <= 720.0)
    )
    times = times[valid]
    values = values[valid]
    if not len(times):
        return times, values
    order = np.argsort(times, kind="stable")
    times = times[order]
    values = values[order]
    unique, starts = np.unique(times, return_index=True)
    return unique, np.minimum.reduceat(values, starts)


def _deduplicate_doses(
    times_ns: np.ndarray,
    amounts: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    times = np.asarray(times_ns, dtype=np.int64)
    values = np.asarray(amounts, dtype=float)
    valid = (
        (times != np.iinfo(np.int64).min)
        & np.isfinite(values)
        & (values > 0)
    )
    times = times[valid]
    values = values[valid]
    if not len(times):
        return times, values
    order = np.argsort(times, kind="stable")
    times = times[order]
    values = values[order]
    unique, starts = np.unique(times, return_index=True)
    return unique, np.add.reduceat(values, starts)


def _causal_nearest_indices(
    cgm_times: np.ndarray,
    targets: np.ndarray,
    latest_allowed: np.ndarray,
    tolerance_ns: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Nearest point to each target, while never crossing ``latest_allowed``."""

    right = np.searchsorted(cgm_times, targets, side="left")
    left = right - 1
    right_clipped = np.clip(right, 0, len(cgm_times) - 1)
    left_clipped = np.clip(left, 0, len(cgm_times) - 1)
    right_distance = np.abs(cgm_times[right_clipped] - targets)
    left_distance = np.abs(cgm_times[left_clipped] - targets)
    right_valid = (
        (right < len(cgm_times))
        & (cgm_times[right_clipped] <= latest_allowed)
        & (right_distance <= tolerance_ns)
    )
    left_valid = (
        (left >= 0)
        & (cgm_times[left_clipped] <= latest_allowed)
        & (left_distance <= tolerance_ns)
    )
    choose_right = right_valid & (~left_valid | (right_distance <= left_distance))
    indices = np.where(choose_right, right_clipped, left_clipped)
    available = right_valid | left_valid
    return indices.astype(np.int64), available


def _iob_fraction_array(
    age_minutes: np.ndarray,
    *,
    dia: float,
    peak: float,
) -> np.ndarray:
    ages = np.asarray(age_minutes, dtype=float)
    result = np.zeros_like(ages)
    active = (ages > 0) & (ages < dia)
    if not np.any(active):
        return result
    tau = peak * (1 - peak / dia) / (1 - 2 * peak / dia)
    a = 2 * tau / dia
    scale = 1.0 / (1 - a + (1 + a) * math.exp(-dia / tau))
    t = ages[active]
    fraction = 1 - scale * (1 - a) * (
        (
            t * t / (tau * dia * (1 - a))
            - t / tau
            - 1
        )
        * np.exp(-t / tau)
        + 1
    )
    result[active] = np.clip(fraction, 0.0, 1.0)
    result[ages <= 0] = 1.0
    return result


def _causal_iob_values(
    selected_times: np.ndarray,
    dose_times: np.ndarray,
    dose_amounts: np.ndarray,
) -> np.ndarray:
    params = _get_iob_params_for_subtype("novorapid")
    lookback_ns = int(IOB_LOOKBACK.total_seconds() * 1_000_000_000)
    result = np.zeros(len(selected_times), dtype=np.float32)
    for output_index, at_ns in enumerate(selected_times):
        left = int(
            np.searchsorted(
                dose_times,
                int(at_ns) - lookback_ns,
                side="right",
            )
        )
        right = int(np.searchsorted(dose_times, int(at_ns), side="left"))
        if left >= right:
            continue
        ages = (int(at_ns) - dose_times[left:right]) / 60_000_000_000
        fractions = _iob_fraction_array(
            ages,
            dia=float(params["dia"]),
            peak=float(params["peak"]),
        )
        result[output_index] = float(
            np.sum(dose_amounts[left:right] * fractions)
        )
    return result


def _independent_indices(
    candidate_indices: np.ndarray,
    dose_times: np.ndarray,
) -> np.ndarray:
    horizon_ns = int(OUTCOME_HORIZON.total_seconds() * 1_000_000_000)
    selected: list[int] = []
    next_allowed = np.iinfo(np.int64).min
    for raw_index in candidate_indices:
        index = int(raw_index)
        at_ns = int(dose_times[index])
        if at_ns < next_allowed:
            continue
        selected.append(index)
        next_allowed = at_ns + horizon_ns
    return np.asarray(selected, dtype=np.int64)


def _model_a_feature_row(
    *,
    at_ns: int,
    anchor_index: int,
    lag_indices: np.ndarray,
    cgm_times: np.ndarray,
    cgm_mmol: np.ndarray,
) -> tuple[float, ...] | None:
    history_start = int(
        at_ns - 30 * 60 * 1_000_000_000
    )
    left = int(np.searchsorted(cgm_times, history_start, side="left"))
    right = int(anchor_index) + 1
    if right - left < 3:
        return None
    history_times = cgm_times[left:right]
    history_values = cgm_mmol[left:right]
    gaps_minutes = np.diff(history_times) / 60_000_000_000
    maximum_gap = float(np.max(gaps_minutes)) if len(gaps_minutes) else 0.0
    if maximum_gap > DEFAULT_MAXIMUM_GAP.total_seconds() / 60.0:
        return None
    span_minutes = (int(history_times[-1]) - int(history_times[0])) / 60_000_000_000
    if span_minutes < 10.0:
        return None
    xs = (history_times - history_times[-1]) / 60_000_000_000
    centered = xs - xs.mean()
    denominator = float(centered @ centered)
    if denominator <= 0:
        return None
    slope = float(centered @ (history_values - history_values.mean()) / denominator)
    lags = cgm_mmol[lag_indices]
    delta_5 = float(lags[0] - lags[1])
    prior_delta_5 = float(lags[1] - lags[2])
    return (
        *[float(value) for value in lags],
        slope,
        float(history_values.mean()),
        float(history_values.std()),
        float(history_values.min()),
        float(history_values.max()),
        float(history_values.max() - history_values.min()),
        delta_5,
        float(lags[0] - lags[3]),
        delta_5 - prior_delta_5,
        float(len(history_values)),
        maximum_gap,
    )


def build_subject_risk_dataset(
    *,
    subject_id: str,
    times_ns: np.ndarray,
    cgm_values_mgdl: np.ndarray,
    dose_amounts: np.ndarray,
) -> SubjectRiskDataset:
    """Build independent, strict M1 examples for one public subject."""

    cgm_times, cgm_mgdl = _deduplicate_cgm(times_ns, cgm_values_mgdl)
    dose_times, amounts = _deduplicate_doses(times_ns, dose_amounts)
    empty = SubjectRiskDataset(
        subject_id=subject_id,
        features=np.empty((0, len(RISK_FEATURE_NAMES)), dtype=np.float32),
        labels=np.empty(0, dtype=np.uint8),
        decision_times_ns=np.empty(0, dtype=np.int64),
        subsequent_insulin_units=np.empty(0, dtype=np.float32),
        later_dose=np.empty(0, dtype=np.uint8),
        candidate_dose_count=int(len(dose_times)),
        clean_dose_count=0,
        independent_example_count=0,
        dropped_after_independent_selection_count=0,
    )
    if not len(cgm_times) or not len(dose_times):
        return empty

    cgm_mmol = cgm_mgdl / 18.0
    tolerance_ns = int(2.5 * 60 * 1_000_000_000)
    anchor_indices = np.searchsorted(cgm_times, dose_times, side="right") - 1
    valid_anchor = anchor_indices >= 0
    anchor_clipped = np.clip(anchor_indices, 0, len(cgm_times) - 1)
    valid_anchor &= dose_times - cgm_times[anchor_clipped] <= tolerance_ns
    lag_index_rows: list[np.ndarray] = []
    feature_ok = valid_anchor.copy()
    latest_allowed = cgm_times[anchor_clipped]
    for lag_minutes in (0, 5, 10, 15, 20, 25, 30):
        target = dose_times - lag_minutes * 60 * 1_000_000_000
        indices, available = _causal_nearest_indices(
            cgm_times,
            target,
            latest_allowed,
            tolerance_ns,
        )
        lag_index_rows.append(indices)
        feature_ok &= available

    lookback_ns = int(IOB_LOOKBACK.total_seconds() * 1_000_000_000)
    iob_ok = dose_times - lookback_ns >= int(cgm_times[0])
    horizon_ns = int(OUTCOME_HORIZON.total_seconds() * 1_000_000_000)
    edge_ns = int(DEFAULT_EDGE_TOLERANCE.total_seconds() * 1_000_000_000)
    start_indices = np.searchsorted(cgm_times, dose_times, side="left")
    end_indices = (
        np.searchsorted(cgm_times, dose_times + horizon_ns, side="right") - 1
    )
    valid_edges = (start_indices < len(cgm_times)) & (
        end_indices >= start_indices
    )
    start_clipped = np.clip(start_indices, 0, len(cgm_times) - 1)
    end_clipped = np.clip(end_indices, 0, len(cgm_times) - 1)
    valid_edges &= cgm_times[start_clipped] - dose_times <= edge_ns
    valid_edges &= (
        dose_times + horizon_ns - cgm_times[end_clipped] <= edge_ns
    )
    maximum_gap_ns = int(
        DEFAULT_MAXIMUM_GAP.total_seconds() * 1_000_000_000
    )
    bad_gap = np.diff(cgm_times) > maximum_gap_ns
    bad_gap_prefix = np.concatenate(
        (np.asarray([0], dtype=np.int64), np.cumsum(bad_gap, dtype=np.int64))
    )
    outcome_ok = valid_edges.copy()
    valid_positions = np.flatnonzero(valid_edges)
    if len(valid_positions):
        outcome_ok[valid_positions] &= (
            bad_gap_prefix[end_clipped[valid_positions]]
            - bad_gap_prefix[start_clipped[valid_positions]]
            == 0
        )
    clean = feature_ok & iob_ok & outcome_ok
    clean_indices = np.flatnonzero(clean)
    selected = _independent_indices(clean_indices, dose_times)
    if not len(selected):
        return empty

    # V6-A / INT07: stejná definice jako evaluate_dose_action — běh pod 3,0
    # se hledá jen v bodech okna [dávka, dávka + 240 min] a musí v něm mít
    # celých >= 15 min. ⛔ Nikdy si nepůjčovat potvrzení z doby za hranicí
    # (dřív: detekce nad celou řadou + „začátek <= dávka + 240“).
    labels = np.zeros(len(selected), dtype=bool)
    for position, dose_index in enumerate(selected):
        left = int(start_indices[dose_index])
        right = int(end_indices[dose_index]) + 1
        window_audit = detect_low_runs(
            cgm_times[left:right].astype("datetime64[ns]"),
            cgm_mmol[left:right],
            maximum_gap=DEFAULT_MAXIMUM_GAP,
        )
        # Stejný převod ns → datetime jako uvnitř detect_low_runs ⇒ bod přesně
        # v čase dávky se porovná jako rovný (evaluate_dose_action: start > dávka).
        dose_at = datetime.fromtimestamp(
            int(dose_times[dose_index]) / 1_000_000_000,
            tz=timezone.utc,
        )
        labels[position] = any(
            item.start > dose_at for item in window_audit.confirmed
        )

    iob = _causal_iob_values(
        dose_times[selected],
        dose_times,
        amounts,
    )
    prefix = np.concatenate(
        (np.asarray([0.0]), np.cumsum(amounts, dtype=float))
    )
    future_left = np.searchsorted(
        dose_times,
        dose_times[selected],
        side="right",
    )
    future_right = np.searchsorted(
        dose_times,
        dose_times[selected] + horizon_ns,
        side="right",
    )
    future_insulin = prefix[future_right] - prefix[future_left]
    later_dose = future_right > future_left

    lag_matrix = np.stack(lag_index_rows, axis=1)
    feature_rows: list[tuple[float, ...]] = []
    kept_positions: list[int] = []
    for position, dose_index in enumerate(selected):
        model_a = _model_a_feature_row(
            at_ns=int(dose_times[dose_index]),
            anchor_index=int(anchor_clipped[dose_index]),
            lag_indices=lag_matrix[dose_index],
            cgm_times=cgm_times,
            cgm_mmol=cgm_mmol,
        )
        if model_a is None:
            continue
        seconds = (int(dose_times[dose_index]) // 1_000_000_000) % 86_400
        angle = 2.0 * math.pi * seconds / 86_400.0
        feature_rows.append(
            (
                float(amounts[dose_index]),
                float(iob[position]),
                *model_a,
                math.sin(angle),
                math.cos(angle),
            )
        )
        kept_positions.append(position)
    kept = np.asarray(kept_positions, dtype=np.int64)
    return SubjectRiskDataset(
        subject_id=subject_id,
        features=np.asarray(feature_rows, dtype=np.float32),
        labels=labels[kept].astype(np.uint8),
        decision_times_ns=dose_times[selected][kept].astype(np.int64),
        subsequent_insulin_units=future_insulin[kept].astype(np.float32),
        later_dose=later_dose[kept].astype(np.uint8),
        candidate_dose_count=int(len(dose_times)),
        clean_dose_count=int(np.sum(clean)),
        independent_example_count=int(len(kept)),
        dropped_after_independent_selection_count=int(len(selected) - len(kept)),
    )


def deterministic_subject_fold(
    study: str,
    subject_id: str,
    *,
    fold_count: int = OUTER_FOLDS,
) -> int:
    digest = sha256(
        (
            f"{MODEL_C_M1_SPLIT_VERSION}|outer|{study}|{subject_id}"
        ).encode("utf-8")
    ).digest()
    return int.from_bytes(digest[:8], "big") % fold_count


def calibration_subjects(
    study: str,
    outer_fold: int,
    training_subjects: Sequence[str],
) -> tuple[str, ...]:
    ranked = sorted(
        training_subjects,
        key=lambda subject_id: sha256(
            (
                f"{MODEL_C_M1_SPLIT_VERSION}|calibration|{study}|"
                f"{outer_fold}|{subject_id}"
            ).encode("utf-8")
        ).digest(),
    )
    count = max(2, int(math.ceil(len(ranked) * CALIBRATION_FRACTION)))
    count = min(count, max(1, len(ranked) - 2))
    return tuple(ranked[:count])


def clinical_rule_score(features: np.ndarray) -> np.ndarray:
    indices = {name: index for index, name in enumerate(RISK_FEATURE_NAMES)}
    matrix = np.asarray(features, dtype=float)
    return (
        (matrix[:, indices["cgm_lag_0m"]] < 5.5).astype(float)
        + (matrix[:, indices["causal_iob_units"]] >= 0.5).astype(float)
        + (matrix[:, indices["ols_slope_30m"]] < -0.05).astype(float)
        + (matrix[:, indices["dose_units"]] >= 2.0).astype(float)
    )


def fit_clinical_rule_risks(
    scores: np.ndarray,
    labels: np.ndarray,
) -> np.ndarray:
    result = np.zeros(5, dtype=float)
    for score in range(5):
        selected = np.asarray(scores == score)
        positives = int(np.sum(labels[selected]))
        count = int(np.sum(selected))
        result[score] = (positives + 1.0) / (count + 2.0)
    return np.maximum.accumulate(result)


def _fit_platt(raw_probabilities: np.ndarray, labels: np.ndarray):
    clipped = np.clip(raw_probabilities, 1e-6, 1 - 1e-6)
    logits = np.log(clipped / (1 - clipped)).reshape(-1, 1)
    calibrator = LogisticRegression(
        C=1_000_000.0,
        solver="lbfgs",
        max_iter=1_000,
        random_state=BOOTSTRAP_SEED,
    )
    calibrator.fit(logits, labels)
    return calibrator


def apply_platt(calibrator, raw_probabilities: np.ndarray) -> np.ndarray:
    clipped = np.clip(raw_probabilities, 1e-6, 1 - 1e-6)
    logits = np.log(clipped / (1 - clipped)).reshape(-1, 1)
    return calibrator.predict_proba(logits)[:, 1]


def fit_fold_models(
    fit_features: np.ndarray,
    fit_labels: np.ndarray,
    calibration_features: np.ndarray,
    calibration_labels: np.ndarray,
) -> dict[str, object]:
    from lightgbm import LGBMClassifier

    feature_indices = {name: index for index, name in enumerate(RISK_FEATURE_NAMES)}
    core_indices = np.asarray(
        [feature_indices[name] for name in CORE_LOGISTIC_FEATURE_NAMES],
        dtype=np.int64,
    )
    logistic = make_pipeline(
        StandardScaler(),
        LogisticRegression(
            class_weight="balanced",
            C=1.0,
            solver="lbfgs",
            max_iter=1_000,
            random_state=BOOTSTRAP_SEED,
        ),
    )
    logistic.fit(fit_features[:, core_indices], fit_labels)
    logistic_calibration_raw = logistic.predict_proba(
        calibration_features[:, core_indices]
    )[:, 1]
    logistic_platt = _fit_platt(logistic_calibration_raw, calibration_labels)

    lightgbm = LGBMClassifier(**LIGHTGBM_PARAMS)
    lightgbm.fit(fit_features, fit_labels)
    lightgbm_calibration_raw = lightgbm.predict_proba(calibration_features)[:, 1]
    lightgbm_platt = _fit_platt(lightgbm_calibration_raw, calibration_labels)

    rule_risks = fit_clinical_rule_risks(
        clinical_rule_score(fit_features),
        fit_labels,
    )
    return {
        "core_indices": core_indices,
        "logistic": logistic,
        "logistic_platt": logistic_platt,
        "lightgbm": lightgbm,
        "lightgbm_platt": lightgbm_platt,
        "clinical_rule_risks": rule_risks,
        "base_rate": float(np.mean(fit_labels)),
    }


def predict_fold_models(
    models: Mapping[str, object],
    features: np.ndarray,
) -> dict[str, np.ndarray]:
    core_indices = np.asarray(models["core_indices"], dtype=np.int64)
    logistic_raw = models["logistic"].predict_proba(
        features[:, core_indices]
    )[:, 1]
    lightgbm_raw = models["lightgbm"].predict_proba(features)[:, 1]
    clinical_scores = clinical_rule_score(features).astype(np.int64)
    return {
        "base_rate": np.full(
            len(features),
            float(models["base_rate"]),
            dtype=float,
        ),
        "clinical_rule": np.asarray(
            models["clinical_rule_risks"],
            dtype=float,
        )[clinical_scores],
        "logistic_core": apply_platt(models["logistic_platt"], logistic_raw),
        "lightgbm": apply_platt(models["lightgbm_platt"], lightgbm_raw),
    }


def calibration_summary(
    labels: np.ndarray,
    probabilities: np.ndarray,
    *,
    bins: int = 10,
) -> dict[str, object]:
    # V6-A / RS03: validace vstupu — dřív NaN/label 2 prošly potichu
    # (uint8 cast, clip) a daly nesmyslné ECE.
    y = np.asarray(labels)
    p = np.asarray(probabilities, dtype=float)
    if (
        y.ndim != 1
        or p.ndim != 1
        or len(y) != len(p)
        or not len(y)
        or bins < 1
    ):
        raise ValueError(
            "Calibration requires equally sized nonempty 1-D arrays and positive bins"
        )
    if not np.all(np.isfinite(p)) or not np.all(np.isin(y, (0, 1))):
        raise ValueError("Calibration requires finite probabilities and binary labels")
    y = y.astype(np.uint8)
    p = np.clip(p, 0.0, 1.0)
    order = np.argsort(p, kind="stable")
    # V6-A / RS03: přibližně stejně velké biny, ale shodná pravděpodobnost je
    # nedělitelná — řez se posune na konec shody. Dřív array_split dělil shody
    # podle pořadí řádků ⇒ stejná data v jiném pořadí dala ECE 0 vs 18 p. b.
    _, tie_counts = np.unique(p, return_counts=True)
    tie_ends = np.cumsum(tie_counts)
    count = min(bins, len(order))
    targets = (np.arange(1, count) * len(order) + count - 1) // count
    cuts = sorted(
        {int(tie_ends[np.searchsorted(tie_ends, target)]) for target in targets}
        - {len(order)}
    )
    groups = np.split(order, cuts)
    rows = []
    weighted_error = 0.0
    maximum_error = 0.0
    for index, group in enumerate(groups):
        if not len(group):
            continue
        predicted = float(np.mean(p[group]))
        observed = float(np.mean(y[group]))
        error = abs(predicted - observed)
        weighted_error += len(group) * error
        maximum_error = max(maximum_error, error)
        rows.append(
            {
                "bin": index,
                "count": int(len(group)),
                "mean_predicted_risk_pct": round(100.0 * predicted, 6),
                "observed_rate_pct": round(100.0 * observed, 6),
            }
        )
    return {
        "mean_predicted_risk_pct": round(100.0 * float(np.mean(p)), 6),
        "observed_rate_pct": round(100.0 * float(np.mean(y)), 6),
        "mean_risk_bias_pp": round(
            100.0 * float(np.mean(p) - np.mean(y)),
            6,
        ),
        "expected_calibration_error_pp": round(
            100.0 * weighted_error / len(y),
            6,
        ),
        "maximum_bin_error_pp": round(100.0 * maximum_error, 6),
        "brier_score": round(float(brier_score_loss(y, p)), 8),
        "reliability_bins": rows,
        "calibration_metric_version": CALIBRATION_METRIC_VERSION,
    }


def metric_summary(
    labels: np.ndarray,
    probabilities: np.ndarray,
    subjects: np.ndarray,
) -> dict[str, object]:
    y = np.asarray(labels, dtype=np.uint8)
    p = np.asarray(probabilities, dtype=float)
    subject_values = np.asarray(subjects).astype("U")
    order = np.argsort(subject_values, kind="stable")
    ordered_subjects = subject_values[order]
    ordered_y = y[order]
    ordered_p = p[order]
    boundaries = np.flatnonzero(
        ordered_subjects[1:] != ordered_subjects[:-1]
    ) + 1
    starts = np.concatenate((np.asarray([0]), boundaries))
    ends = np.concatenate((boundaries, np.asarray([len(order)])))
    positive_subjects = []
    subject_auprc = []
    for start, end in zip(starts, ends):
        subject_y = ordered_y[start:end]
        if not np.any(subject_y) or np.all(subject_y):
            continue
        positive_subjects.append(str(ordered_subjects[start]))
        subject_auprc.append(
            float(average_precision_score(subject_y, ordered_p[start:end]))
        )
    return {
        "sample_count": int(len(y)),
        "positive_count": int(np.sum(y)),
        "prevalence_pct": round(100.0 * float(np.mean(y)), 6),
        "auprc": round(float(average_precision_score(y, p)), 8),
        "auroc": round(float(roc_auc_score(y, p)), 8),
        "positive_subject_count": len(positive_subjects),
        "macro_positive_subject_auprc": round(
            float(np.mean(subject_auprc)),
            8,
        ),
        "calibration": calibration_summary(y, p),
    }


def paired_subject_bootstrap_auprc(
    *,
    labels: np.ndarray,
    candidate: np.ndarray,
    baselines: Mapping[str, np.ndarray],
    subjects: np.ndarray,
    replicates: int = BOOTSTRAP_REPLICATES,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, dict[str, float | int]]:
    y = np.asarray(labels, dtype=np.uint8)
    subject_values = np.asarray(subjects).astype("U")
    order = np.argsort(subject_values, kind="stable")
    ordered_subjects = subject_values[order]
    ordered_y = y[order]
    ordered_candidate = np.asarray(candidate, dtype=float)[order]
    ordered_baselines = {
        name: np.asarray(values, dtype=float)[order]
        for name, values in baselines.items()
    }
    boundaries = np.flatnonzero(
        ordered_subjects[1:] != ordered_subjects[:-1]
    ) + 1
    starts = np.concatenate((np.asarray([0]), boundaries))
    ends = np.concatenate((boundaries, np.asarray([len(order)])))
    candidate_ap = []
    baseline_ap: dict[str, list[float]] = {
        name: [] for name in baselines
    }
    eligible_subjects = []
    for start, end in zip(starts, ends):
        subject_y = ordered_y[start:end]
        if not np.any(subject_y) or np.all(subject_y):
            continue
        eligible_subjects.append(str(ordered_subjects[start]))
        candidate_ap.append(
            float(
                average_precision_score(
                    subject_y,
                    ordered_candidate[start:end],
                )
            )
        )
        for name, probabilities in ordered_baselines.items():
            baseline_ap[name].append(
                float(average_precision_score(subject_y, probabilities[start:end]))
            )
    if len(eligible_subjects) < 2:
        return {}
    candidate_array = np.asarray(candidate_ap)
    rng = np.random.default_rng(seed)
    sampled = rng.integers(
        0,
        len(eligible_subjects),
        size=(replicates, len(eligible_subjects)),
    )
    result = {}
    for name, values in baseline_ap.items():
        differences = candidate_array - np.asarray(values)
        bootstrap = differences[sampled].mean(axis=1)
        result[name] = {
            "subject_block_count": len(eligible_subjects),
            "macro_auprc_difference": round(float(differences.mean()), 8),
            "ci95_low": round(float(np.quantile(bootstrap, 0.025)), 8),
            "ci95_high": round(float(np.quantile(bootstrap, 0.975)), 8),
        }
    return result

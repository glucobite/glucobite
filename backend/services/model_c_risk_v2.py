"""Frozen Model C M1-v2 features and risk models.

The primary model is an interpretable L2 logistic regression.  Every enhanced
feature is constructed from CGM and physical insulin events available at or
before the action time.  LightGBM uses the identical matrix as a secondary,
non-gating comparison.
"""

from __future__ import annotations

import math
from typing import Mapping

import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

# ⭐ B7 (2. 10. 2026): GLOBÁLNÍ VERZE parametrů IOB (= hodnoty před B7, `iob_service.INSULIN_SUBTYPE_PARAMS`) — vědomě, výzkumný model / featury natrénovaného bundlu; ⛔ ne per-uživatelské `user_iob_settings` (runbook B7.5).
from services.iob_service import _get_iob_params_for_subtype
from services.model_c_data_contract import (
    DEFAULT_MAXIMUM_GAP,
    IOB_LOOKBACK,
)
from services.model_c_risk import (
    BOOTSTRAP_SEED,
    LIGHTGBM_PARAMS,
    RISK_FEATURE_NAMES,
    SubjectRiskDataset,
    _deduplicate_cgm,
    _deduplicate_doses,
    _fit_platt,
    _iob_fraction_array,
    apply_platt,
    build_subject_risk_dataset,
    clinical_rule_score,
    fit_clinical_rule_risks,
)


MODEL_C_M1_V2_VERSION = "model-c-m1-v2-risk-v1"
MODEL_C_M1_V2_FEATURE_VERSION = "model-c-m1-v2-physiology-logistic-v1"
FROZEN_SPEC_SHA256 = (
    "sha256:4f2e32d466cbc1a37daf8d442789ae00a5ba6875b53e0cb8d538f23515408777"
)
PRIMARY_LOGISTIC_C = 1.0

ENHANCED_FEATURE_NAMES = (
    "ols_slope_60m",
    "history_mean_60m",
    "history_std_60m",
    "history_range_60m",
    "delta_60m",
    "history_point_count_60m",
    "history_max_gap_60m",
    "history_60m_available",
    "ols_slope_120m",
    "history_mean_120m",
    "history_std_120m",
    "history_range_120m",
    "delta_120m",
    "history_point_count_120m",
    "history_max_gap_120m",
    "history_120m_available",
    "fall_rate_30m",
    "projected_cgm_30m",
    "projected_cgm_60m_from_60m_slope",
    "distance_above_l2",
    "distance_above_l1",
    "active_insulin_total_units",
    "active_insulin_per_cgm",
    "active_insulin_x_fall_rate",
    "recent_insulin_30m_units",
    "recent_insulin_60m_units",
    "recent_insulin_120m_units",
    "projected_iob_30m_no_future_units",
    "projected_iob_drop_30m_units",
)
RISK_FEATURE_NAMES_V2 = (*RISK_FEATURE_NAMES, *ENHANCED_FEATURE_NAMES)


def _long_history_features(
    *,
    decision_at_ns: int,
    cgm_times_ns: np.ndarray,
    cgm_values_mmol: np.ndarray,
    window_minutes: int,
) -> tuple[float, ...]:
    start_ns = decision_at_ns - window_minutes * 60 * 1_000_000_000
    left = int(np.searchsorted(cgm_times_ns, start_ns, side="left"))
    right = int(np.searchsorted(cgm_times_ns, decision_at_ns, side="right"))
    times = cgm_times_ns[left:right]
    values = cgm_values_mmol[left:right]
    unavailable = (math.nan,) * 7 + (0.0,)
    if len(times) < 3:
        return unavailable
    span_minutes = (int(times[-1]) - int(times[0])) / 60_000_000_000
    minimum_span = 0.75 * window_minutes
    gaps = np.diff(times) / 60_000_000_000
    maximum_gap = float(np.max(gaps)) if len(gaps) else 0.0
    if (
        span_minutes < minimum_span
        or maximum_gap > DEFAULT_MAXIMUM_GAP.total_seconds() / 60.0
    ):
        return unavailable
    xs = (times - times[-1]) / 60_000_000_000
    centered = xs - xs.mean()
    denominator = float(centered @ centered)
    if denominator <= 0:
        return unavailable
    slope = float(centered @ (values - values.mean()) / denominator)
    return (
        slope,
        float(values.mean()),
        float(values.std()),
        float(values.max() - values.min()),
        float(values[-1] - values[0]),
        float(len(values)),
        maximum_gap,
        1.0,
    )


def _recent_insulin_units(
    *,
    decision_at_ns: int,
    dose_times_ns: np.ndarray,
    dose_amounts: np.ndarray,
    window_minutes: int,
) -> float:
    left = int(
        np.searchsorted(
            dose_times_ns,
            decision_at_ns - window_minutes * 60 * 1_000_000_000,
            side="right",
        )
    )
    right = int(np.searchsorted(dose_times_ns, decision_at_ns, side="left"))
    return float(np.sum(dose_amounts[left:right]))


def _projected_iob_30m_no_future(
    *,
    decision_at_ns: int,
    dose_times_ns: np.ndarray,
    dose_amounts: np.ndarray,
) -> float:
    projected_at_ns = decision_at_ns + 30 * 60 * 1_000_000_000
    lookback_ns = int(IOB_LOOKBACK.total_seconds() * 1_000_000_000)
    left = int(
        np.searchsorted(
            dose_times_ns,
            projected_at_ns - lookback_ns,
            side="right",
        )
    )
    # The physical action at t is known and included; no event after t enters.
    right = int(np.searchsorted(dose_times_ns, decision_at_ns, side="right"))
    if left >= right:
        return 0.0
    ages = (projected_at_ns - dose_times_ns[left:right]) / 60_000_000_000
    params = _get_iob_params_for_subtype("novorapid")
    fractions = _iob_fraction_array(
        ages,
        dia=float(params["dia"]),
        peak=float(params["peak"]),
    )
    return float(np.sum(dose_amounts[left:right] * fractions))


def build_subject_risk_dataset_v2(
    *,
    subject_id: str,
    times_ns: np.ndarray,
    cgm_values_mgdl: np.ndarray,
    dose_amounts: np.ndarray,
) -> SubjectRiskDataset:
    """Build the frozen M1-v2 matrix on the exact M1 action examples."""

    base = build_subject_risk_dataset(
        subject_id=subject_id,
        times_ns=times_ns,
        cgm_values_mgdl=cgm_values_mgdl,
        dose_amounts=dose_amounts,
    )
    if not len(base.labels):
        return SubjectRiskDataset(
            subject_id=base.subject_id,
            features=np.empty(
                (0, len(RISK_FEATURE_NAMES_V2)),
                dtype=np.float32,
            ),
            labels=base.labels,
            decision_times_ns=base.decision_times_ns,
            subsequent_insulin_units=base.subsequent_insulin_units,
            later_dose=base.later_dose,
            candidate_dose_count=base.candidate_dose_count,
            clean_dose_count=base.clean_dose_count,
            independent_example_count=base.independent_example_count,
            dropped_after_independent_selection_count=(
                base.dropped_after_independent_selection_count
            ),
        )

    cgm_times, cgm_mgdl = _deduplicate_cgm(times_ns, cgm_values_mgdl)
    dose_times, doses = _deduplicate_doses(times_ns, dose_amounts)
    cgm_mmol = cgm_mgdl / 18.0
    base_index = {
        name: index for index, name in enumerate(RISK_FEATURE_NAMES)
    }
    enhanced_rows = []
    for position, decision_at_ns in enumerate(base.decision_times_ns):
        current_cgm = float(
            base.features[position, base_index["cgm_lag_0m"]]
        )
        slope_30m = float(
            base.features[position, base_index["ols_slope_30m"]]
        )
        dose_units = float(base.features[position, base_index["dose_units"]])
        causal_iob = float(
            base.features[position, base_index["causal_iob_units"]]
        )
        history_60m = _long_history_features(
            decision_at_ns=int(decision_at_ns),
            cgm_times_ns=cgm_times,
            cgm_values_mmol=cgm_mmol,
            window_minutes=60,
        )
        history_120m = _long_history_features(
            decision_at_ns=int(decision_at_ns),
            cgm_times_ns=cgm_times,
            cgm_values_mmol=cgm_mmol,
            window_minutes=120,
        )
        slope_60m = history_60m[0]
        fall_rate = max(-slope_30m, 0.0)
        active_insulin = dose_units + causal_iob
        projected_iob = _projected_iob_30m_no_future(
            decision_at_ns=int(decision_at_ns),
            dose_times_ns=dose_times,
            dose_amounts=doses,
        )
        enhanced_rows.append(
            (
                *history_60m,
                *history_120m,
                fall_rate,
                current_cgm + 30.0 * slope_30m,
                (
                    current_cgm + 60.0 * slope_60m
                    if math.isfinite(slope_60m)
                    else math.nan
                ),
                current_cgm - 3.0,
                current_cgm - 3.9,
                active_insulin,
                active_insulin / max(current_cgm, 1.0),
                active_insulin * fall_rate,
                _recent_insulin_units(
                    decision_at_ns=int(decision_at_ns),
                    dose_times_ns=dose_times,
                    dose_amounts=doses,
                    window_minutes=30,
                ),
                _recent_insulin_units(
                    decision_at_ns=int(decision_at_ns),
                    dose_times_ns=dose_times,
                    dose_amounts=doses,
                    window_minutes=60,
                ),
                _recent_insulin_units(
                    decision_at_ns=int(decision_at_ns),
                    dose_times_ns=dose_times,
                    dose_amounts=doses,
                    window_minutes=120,
                ),
                projected_iob,
                active_insulin - projected_iob,
            )
        )
    features = np.concatenate(
        (
            base.features,
            np.asarray(enhanced_rows, dtype=np.float32),
        ),
        axis=1,
    )
    if features.shape[1] != len(RISK_FEATURE_NAMES_V2):
        raise RuntimeError("frozen M1-v2 feature width mismatch")
    return SubjectRiskDataset(
        subject_id=base.subject_id,
        features=features,
        labels=base.labels,
        decision_times_ns=base.decision_times_ns,
        subsequent_insulin_units=base.subsequent_insulin_units,
        later_dose=base.later_dose,
        candidate_dose_count=base.candidate_dose_count,
        clean_dose_count=base.clean_dose_count,
        independent_example_count=base.independent_example_count,
        dropped_after_independent_selection_count=(
            base.dropped_after_independent_selection_count
        ),
    )


def fit_fold_models_v2(
    fit_features: np.ndarray,
    fit_labels: np.ndarray,
    calibration_features: np.ndarray,
    calibration_labels: np.ndarray,
) -> dict[str, object]:
    from lightgbm import LGBMClassifier

    primary = make_pipeline(
        SimpleImputer(
            strategy="median",
            keep_empty_features=True,
        ),
        StandardScaler(),
        LogisticRegression(
            class_weight="balanced",
            C=PRIMARY_LOGISTIC_C,
            solver="lbfgs",
            max_iter=1_000,
            random_state=BOOTSTRAP_SEED,
        ),
    )
    primary.fit(fit_features, fit_labels)
    primary_calibration_raw = primary.predict_proba(calibration_features)[:, 1]
    primary_platt = _fit_platt(primary_calibration_raw, calibration_labels)

    secondary = LGBMClassifier(**LIGHTGBM_PARAMS)
    secondary.fit(fit_features, fit_labels)
    secondary_calibration_raw = secondary.predict_proba(
        calibration_features
    )[:, 1]
    secondary_platt = _fit_platt(secondary_calibration_raw, calibration_labels)

    rule_risks = fit_clinical_rule_risks(
        clinical_rule_score(fit_features),
        fit_labels,
    )
    coefficients = primary.named_steps["logisticregression"].coef_[0]
    return {
        "primary_logistic": primary,
        "primary_platt": primary_platt,
        "secondary_lightgbm": secondary,
        "secondary_platt": secondary_platt,
        "clinical_rule_risks": rule_risks,
        "base_rate": float(np.mean(fit_labels)),
        "standardized_logistic_coefficients": coefficients.astype(float),
    }


def predict_fold_models_v2(
    models: Mapping[str, object],
    features: np.ndarray,
) -> dict[str, np.ndarray]:
    primary_raw = models["primary_logistic"].predict_proba(features)[:, 1]
    secondary_raw = models["secondary_lightgbm"].predict_proba(features)[:, 1]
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
        "primary_logistic": apply_platt(models["primary_platt"], primary_raw),
        "secondary_lightgbm": apply_platt(
            models["secondary_platt"],
            secondary_raw,
        ),
    }

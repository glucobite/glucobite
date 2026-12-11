"""Pure governance and evaluation helpers for the Model B simulator track.

The simulator is the only component in this track that can observe outcomes
under actions that were not taken in the original branch.  The helpers here
keep that counterfactual experiment explicitly preclinical: no registry,
serving, API, user recommendation, or clinical claim is produced.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from typing import Mapping, Sequence

import numpy as np

from services.model_a_features import FEATURE_NAMES as CGM_FEATURE_NAMES


MODEL_B_SIMULATOR_VERSION = "model-b-simulator-v2"
POLICY_FACTORS = (0.5, 0.75, 0.9, 1.0, 1.15, 1.3, 1.5)
STRESS_FACTOR = 4.0
ALL_FACTORS = (*POLICY_FACTORS, STRESS_FACTOR)
FEATURE_NAMES = (
    "carbs_g",
    "causal_iob_units",
    *CGM_FEATURE_NAMES,
    "local_time_sin",
    "local_time_cos",
)
BOOTSTRAP_REPLICATES = 5000
BOOTSTRAP_SEED = 20260718
TIR_IMPROVEMENT_GATE_PP = 2.0
L1_NONINFERIORITY_MARGIN_PP = 1.0
L2_NONINFERIORITY_MARGIN_PP = 0.5
MINIMUM_CONFIRM_SUBJECTS = 6
MINIMUM_CONFIRM_EPISODES = 20
MINIMUM_STRESS_L2_EPISODES = 10
UTC = timezone.utc


@dataclass(frozen=True)
class ScenarioSpec:
    scenario_id: str
    target_at: datetime
    target_carbs_g: float
    prior_minutes: int | None
    prior_carbs_g: float
    prior_rule_factor: float

    @property
    def start_at(self) -> datetime:
        return self.target_at - timedelta(minutes=480)

    @property
    def prior_at(self) -> datetime | None:
        if self.prior_minutes is None:
            return None
        return self.target_at - timedelta(minutes=self.prior_minutes)


def patient_names() -> tuple[str, ...]:
    return tuple(
        f"{age_group}#{index:03d}"
        for age_group in ("adolescent", "adult", "child")
        for index in range(1, 11)
    )


def subject_role(patient_name: str) -> str:
    """Outcome-independent, age-balanced split frozen before simulation."""

    suffix = int(patient_name.rsplit("#", 1)[1])
    if suffix <= 6:
        return "train"
    if suffix <= 8:
        return "tune"
    return "confirm"


def scenario_specs() -> tuple[ScenarioSpec, ...]:
    """Four frozen meal/IOB states per virtual patient.

    The target meal is always followed by four hours without a second meal or
    correction, so the frozen Model B outcome is not confounded.  Clock times
    vary to exercise the already-approved time-of-day feature.
    """

    return (
        ScenarioSpec(
            "breakfast_no_iob",
            datetime(2026, 1, 5, 8, 0, tzinfo=UTC),
            55.0,
            None,
            0.0,
            1.0,
        ),
        ScenarioSpec(
            "midday_prior_3h",
            datetime(2026, 1, 6, 12, 0, tzinfo=UTC),
            70.0,
            180,
            30.0,
            0.3,
        ),
        ScenarioSpec(
            "evening_prior_2h",
            datetime(2026, 1, 7, 18, 0, tzinfo=UTC),
            45.0,
            120,
            35.0,
            0.3,
        ),
        ScenarioSpec(
            "night_prior_4h",
            datetime(2026, 1, 8, 23, 0, tzinfo=UTC),
            90.0,
            240,
            70.0,
            0.4,
        ),
    )


def deterministic_seed(patient_name: str, scenario_id: str) -> int:
    from hashlib import sha256

    payload = (
        f"{MODEL_B_SIMULATOR_VERSION}|{patient_name}|{scenario_id}"
    ).encode("utf-8")
    return int(sha256(payload).hexdigest()[:8], 16)


def calculator_like_rule_dose(
    *,
    carbs_g: float,
    cgm_mgdl: float,
    slope_mmol_per_min: float,
    causal_iob_units: float,
    icr_g_per_unit: float,
    isf_mgdl_per_unit: float,
    target_mgdl: float = 110.0,
) -> float:
    """Deterministic ICR/ISF comparator aligned with GlucoBite guardrails.

    This is intentionally described as calculator-*like*: it reuses the
    current production formula components (ICR meal dose, ISF correction,
    full causal IOB subtraction, and conservative trend adjustment) without
    importing the API/DB service or claiming exact UI parity.
    """

    values = (
        carbs_g,
        cgm_mgdl,
        slope_mmol_per_min,
        causal_iob_units,
        icr_g_per_unit,
        isf_mgdl_per_unit,
    )
    if not all(math.isfinite(value) for value in values):
        raise ValueError("rule-dose inputs must be finite")
    if carbs_g <= 0 or icr_g_per_unit <= 0 or isf_mgdl_per_unit <= 0:
        raise ValueError("carbs, ICR and ISF must be positive")
    if cgm_mgdl < 70.0:
        return 0.0

    meal_dose = carbs_g / icr_g_per_unit
    correction = (cgm_mgdl - target_mgdl) / isf_mgdl_per_unit
    if slope_mmol_per_min < 0 and correction > 0:
        predicted_mgdl = (cgm_mgdl / 18.0 + slope_mmol_per_min * 30.0) * 18.0
        correction = min(
            correction,
            max(0.0, (predicted_mgdl - target_mgdl) / isf_mgdl_per_unit),
        )
    trend_adjustment = 0.0
    if slope_mmol_per_min < -0.05:
        trend_adjustment = -0.5
    elif slope_mmol_per_min > 0.05:
        trend_adjustment = 0.5

    raw = meal_dose + correction - causal_iob_units + trend_adjustment
    if raw <= 0:
        return 0.0
    # Match the app's positive floor, meal-relative cap, and one-decimal pen
    # granularity.  The simulator pump can deliver the resulting total dose.
    return round(max(0.5, min(raw, meal_dose * 2.0, 25.0)), 1)


def model_feature_vector(
    *,
    carbs_g: float,
    causal_iob_units: float,
    cgm_values: Sequence[float],
    at: datetime,
) -> tuple[float, ...]:
    if len(cgm_values) != len(CGM_FEATURE_NAMES):
        raise ValueError("unexpected causal CGM feature width")
    local_minutes = at.hour * 60 + at.minute
    angle = 2.0 * math.pi * local_minutes / 1440.0
    result = (
        float(carbs_g),
        float(causal_iob_units),
        *(float(value) for value in cgm_values),
        math.sin(angle),
        math.cos(angle),
    )
    if not all(math.isfinite(value) for value in result):
        raise ValueError("model feature vector contains a non-finite value")
    return result


def nearest_policy_factor(value: float) -> float:
    return min(POLICY_FACTORS, key=lambda factor: (abs(factor - value), factor))


def choose_safe_oracle_factor(
    candidates: Mapping[float, Mapping[str, object]],
) -> float:
    """Choose a simulator-only training label with an explicit safety lexicon."""

    available = [
        (factor, candidates[factor])
        for factor in POLICY_FACTORS
        if factor in candidates
    ]
    if len(available) != len(POLICY_FACTORS):
        raise ValueError("oracle surface is missing a frozen policy factor")
    safe = [
        (factor, outcome)
        for factor, outcome in available
        if not bool(outcome["hypo_l1"]) and not bool(outcome["hypo_l2"])
    ]
    pool = safe or available
    factor, _ = max(
        pool,
        key=lambda item: (
            not bool(item[1]["hypo_l2"]),
            not bool(item[1]["hypo_l1"]),
            float(item[1]["tir_pct"]),
            float(item[1]["minimum_cgm_mmol"]),
            -abs(item[0] - 1.0),
            -item[0],
        ),
    )
    return factor


def policy_outcome(
    episode: Mapping[str, object],
    factor: float,
) -> Mapping[str, object]:
    key = f"{factor:.2f}"
    outcomes = episode["counterfactuals"]
    if not isinstance(outcomes, Mapping) or key not in outcomes:
        raise KeyError(f"counterfactual factor unavailable: {key}")
    value = outcomes[key]
    if not isinstance(value, Mapping):
        raise TypeError("invalid counterfactual outcome")
    return value


def patient_block_bootstrap(
    paired_rows: Sequence[Mapping[str, object]],
    *,
    value_key: str,
    seed: int = BOOTSTRAP_SEED,
    replicates: int = BOOTSTRAP_REPLICATES,
) -> dict[str, float]:
    """Paired percentile CI resampled by virtual patient, not meal row."""

    by_subject: dict[str, list[float]] = {}
    for row in paired_rows:
        by_subject.setdefault(str(row["patient_name"]), []).append(
            float(row[value_key])
        )
    if len(by_subject) < 2:
        raise ValueError("at least two subject blocks are required")
    subject_means = np.asarray(
        [
            float(np.mean(by_subject[subject]))
            for subject in sorted(by_subject)
        ],
        dtype=float,
    )
    rng = np.random.default_rng(seed)
    indices = rng.integers(
        0,
        len(subject_means),
        size=(replicates, len(subject_means)),
    )
    draws = subject_means[indices].mean(axis=1)
    return {
        "estimate": round(float(subject_means.mean()), 6),
        "lower_95": round(float(np.quantile(draws, 0.025)), 6),
        "upper_95": round(float(np.quantile(draws, 0.975)), 6),
        "subject_block_count": int(len(subject_means)),
        "replicates": int(replicates),
        "seed": int(seed),
    }


def paired_policy_rows(
    episodes: Sequence[Mapping[str, object]],
    chosen_factors: Mapping[str, float],
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for episode in episodes:
        episode_id = str(episode["episode_id"])
        selected = policy_outcome(episode, chosen_factors[episode_id])
        rule = policy_outcome(episode, 1.0)
        rows.append(
            {
                "episode_id": episode_id,
                "patient_name": str(episode["patient_name"]),
                "tir_difference_pp": (
                    float(selected["tir_pct"]) - float(rule["tir_pct"])
                ),
                "l1_risk_difference_pp": 100.0
                * (int(bool(selected["hypo_l1"])) - int(bool(rule["hypo_l1"]))),
                "l2_risk_difference_pp": 100.0
                * (int(bool(selected["hypo_l2"])) - int(bool(rule["hypo_l2"]))),
            }
        )
    return rows


def evaluate_preclinical_gate(
    *,
    tir_ci: Mapping[str, float],
    l1_ci: Mapping[str, float],
    l2_ci: Mapping[str, float],
    confirm_subject_count: int,
    confirm_episode_count: int,
    stress_l2_episode_count: int,
) -> dict[str, object]:
    checks = {
        "confirm_subjects_at_least_6": (
            confirm_subject_count >= MINIMUM_CONFIRM_SUBJECTS
        ),
        "confirm_episodes_at_least_20": (
            confirm_episode_count >= MINIMUM_CONFIRM_EPISODES
        ),
        "tir_improvement_lower_95_at_least_2pp": (
            float(tir_ci["lower_95"]) >= TIR_IMPROVEMENT_GATE_PP
        ),
        "l1_risk_upper_95_no_more_than_plus_1pp": (
            float(l1_ci["upper_95"]) <= L1_NONINFERIORITY_MARGIN_PP
        ),
        "l2_risk_upper_95_no_more_than_plus_0_5pp": (
            float(l2_ci["upper_95"]) <= L2_NONINFERIORITY_MARGIN_PP
        ),
        "stress_l2_episodes_at_least_10": (
            stress_l2_episode_count >= MINIMUM_STRESS_L2_EPISODES
        ),
    }
    return {
        "checks": checks,
        "passed": all(checks.values()),
        "verdict": (
            "PROMISING_PRECLINICAL_APPROACH"
            if all(checks.values())
            else "NOT_PROMISING_OR_INCONCLUSIVE_PRECLINICAL"
        ),
        "clinical_evidence": False,
        "serving_approved": False,
    }

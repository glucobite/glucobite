"""Frozen helpers for the Model B public/simulator timing track.

Public timing results are observational associations.  Simulator timing
results are paired counterfactuals only inside the virtual physiology.  This
module deliberately contains no serving or recommendation path.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Mapping, Sequence

import numpy as np


MODEL_B_TIMING_VERSION = "model-b-timing-public-simulator-v1"
FROZEN_SPEC_SHA256 = (
    "sha256:cd22e28cd5a30bc365b4cbaf7a6a0e3cf7a0a80f57683f8414bfb4b168c60c65"
)
BOOTSTRAP_SEED = 20260720
BOOTSTRAP_REPLICATES = 5_000
MEAL_CLUSTER_GAP_MINUTES = 30
MINIMUM_MEAL_CARBS_G = 10.0
PAIR_WINDOW_START_MINUTES = -45
PAIR_WINDOW_END_MINUTES = 60
MINIMUM_BOLUS_UNITS = 0.5
OUTCOME_START_MINUTES = 60
OUTCOME_END_MINUTES = 240
MINIMUM_OUTCOME_POINTS = 29
MAXIMUM_CGM_GAP_MINUTES = 10
REFERENCE_TIMING_BAND = "at_or_post_0_to_15m"
TIMING_BANDS = (
    "pre_more_than_15m",
    "pre_0_to_15m",
    REFERENCE_TIMING_BAND,
    "post_more_than_15m",
)
SIMULATOR_TIMINGS_MINUTES = (-30, -15, 0)

MINUTE_NS = 60 * 1_000_000_000


@dataclass(frozen=True)
class TimingEpisode:
    subject_id: str
    meal_at_ns: int
    dose_at_ns: int
    timing_minutes: float
    timing_band: str
    carbs_g: float
    carbs_stratum: str
    dose_units: float
    premeal_cgm_mmol: float
    postmeal_tir_pct: float
    postmeal_time_above_10_pct: float
    postmeal_hypo_l1: bool
    postmeal_hypo_l2: bool
    outcome_point_count: int
    later_bolus_units: float


@dataclass(frozen=True)
class TimingSubjectResult:
    subject_id: str
    episodes: tuple[TimingEpisode, ...]
    positive_carb_row_count: int
    meal_cluster_count: int
    meal_cluster_at_least_10g_count: int
    no_candidate_bolus_count: int
    next_meal_confounder_count: int
    outcome_unavailable_count: int


def timing_band(timing_minutes: float) -> str:
    """Map dose-minus-meal minutes to the frozen signed timing bands."""

    if not math.isfinite(timing_minutes):
        raise ValueError("timing must be finite")
    if timing_minutes < -15.0:
        return "pre_more_than_15m"
    if timing_minutes < 0.0:
        return "pre_0_to_15m"
    if timing_minutes <= 15.0:
        return REFERENCE_TIMING_BAND
    return "post_more_than_15m"


def carbs_stratum(carbs_g: float) -> str:
    if not math.isfinite(carbs_g) or carbs_g < MINIMUM_MEAL_CARBS_G:
        raise ValueError("carbs outside frozen meal eligibility")
    if carbs_g < 30.0:
        return "10_to_less_than_30"
    if carbs_g <= 60.0:
        return "30_to_60"
    return "greater_than_60"


def _deduplicate_grid(
    *,
    times_ns: np.ndarray,
    cgm_values_mgdl: np.ndarray,
    carbs_g: np.ndarray,
    bolus_units: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    lengths = {
        len(times_ns),
        len(cgm_values_mgdl),
        len(carbs_g),
        len(bolus_units),
    }
    if len(lengths) != 1:
        raise ValueError("timing source arrays must have equal length")
    if not len(times_ns):
        empty = np.empty(0, dtype=float)
        return np.empty(0, dtype=np.int64), empty, empty, empty

    order = np.argsort(times_ns, kind="stable")
    times = np.asarray(times_ns, dtype=np.int64)[order]
    cgm = np.asarray(cgm_values_mgdl, dtype=float)[order]
    carbs = np.asarray(carbs_g, dtype=float)[order]
    bolus = np.asarray(bolus_units, dtype=float)[order]
    unique_times, starts = np.unique(times, return_index=True)
    out_cgm = np.full(len(unique_times), np.nan, dtype=float)
    out_carbs = np.zeros(len(unique_times), dtype=float)
    out_bolus = np.zeros(len(unique_times), dtype=float)
    ends = np.r_[starts[1:], len(times)]
    for index, (start, end) in enumerate(zip(starts, ends)):
        cgm_values = cgm[start:end]
        finite_cgm = cgm_values[np.isfinite(cgm_values)]
        if len(finite_cgm):
            out_cgm[index] = float(finite_cgm[-1])
        carb_values = carbs[start:end]
        out_carbs[index] = float(
            np.sum(carb_values[np.isfinite(carb_values) & (carb_values > 0)])
        )
        bolus_values = bolus[start:end]
        out_bolus[index] = float(
            np.sum(bolus_values[np.isfinite(bolus_values) & (bolus_values > 0)])
        )
    return unique_times.astype(np.int64), out_cgm, out_carbs, out_bolus


def _carb_clusters(
    times_ns: np.ndarray,
    carbs_g: np.ndarray,
) -> list[tuple[int, int, float]]:
    positions = np.flatnonzero(carbs_g > 0)
    if not len(positions):
        return []
    clusters: list[list[int]] = [[int(positions[0])]]
    maximum_gap_ns = MEAL_CLUSTER_GAP_MINUTES * MINUTE_NS
    for position in positions[1:]:
        position = int(position)
        if (
            int(times_ns[position])
            - int(times_ns[clusters[-1][-1]])
            <= maximum_gap_ns
        ):
            clusters[-1].append(position)
        else:
            clusters.append([position])
    return [
        (
            int(times_ns[cluster[0]]),
            int(times_ns[cluster[-1]]),
            float(np.sum(carbs_g[cluster])),
        )
        for cluster in clusters
    ]


def _has_sustained_low(
    *,
    times_ns: np.ndarray,
    values_mmol: np.ndarray,
    threshold: float,
) -> bool:
    run_start: int | None = None
    previous: int | None = None
    maximum_gap_ns = MAXIMUM_CGM_GAP_MINUTES * MINUTE_NS
    for time_ns, value in zip(times_ns, values_mmol):
        time_ns = int(time_ns)
        if (
            math.isfinite(float(value))
            and float(value) < threshold
            and (
                previous is None
                or time_ns - previous <= maximum_gap_ns
            )
        ):
            if run_start is None:
                run_start = time_ns
            previous = time_ns
            if time_ns - run_start >= 15 * MINUTE_NS:
                return True
        elif math.isfinite(float(value)) and float(value) < threshold:
            run_start = time_ns
            previous = time_ns
        else:
            run_start = None
            previous = None
    return False


def _outcome(
    *,
    times_ns: np.ndarray,
    cgm_values_mgdl: np.ndarray,
    meal_at_ns: int,
) -> tuple[float, float, bool, bool, int] | None:
    outcome_start = meal_at_ns + OUTCOME_START_MINUTES * MINUTE_NS
    outcome_end = meal_at_ns + OUTCOME_END_MINUTES * MINUTE_NS
    left = int(np.searchsorted(times_ns, outcome_start, side="left"))
    right = int(np.searchsorted(times_ns, outcome_end, side="right"))
    outcome_times = times_ns[left:right]
    outcome_mmol = cgm_values_mgdl[left:right] / 18.0
    finite = np.isfinite(outcome_mmol)
    outcome_times = outcome_times[finite]
    outcome_mmol = outcome_mmol[finite]
    if len(outcome_times) < MINIMUM_OUTCOME_POINTS:
        return None
    boundary_and_internal_gaps = np.diff(
        np.r_[outcome_start, outcome_times, outcome_end]
    )
    if (
        len(boundary_and_internal_gaps)
        and int(np.max(boundary_and_internal_gaps))
        > MAXIMUM_CGM_GAP_MINUTES * MINUTE_NS
    ):
        return None

    safety_start = meal_at_ns
    safety_left = int(np.searchsorted(times_ns, safety_start, side="left"))
    safety_right = int(np.searchsorted(times_ns, outcome_end, side="right"))
    safety_times = times_ns[safety_left:safety_right]
    safety_mmol = cgm_values_mgdl[safety_left:safety_right] / 18.0
    safety_finite = np.isfinite(safety_mmol)
    safety_times = safety_times[safety_finite]
    safety_mmol = safety_mmol[safety_finite]
    safety_gaps = np.diff(np.r_[safety_start, safety_times, outcome_end])
    if (
        not len(safety_times)
        or (
            len(safety_gaps)
            and int(np.max(safety_gaps))
            > MAXIMUM_CGM_GAP_MINUTES * MINUTE_NS
        )
    ):
        return None
    return (
        100.0 * float(np.mean((outcome_mmol >= 3.9) & (outcome_mmol <= 10.0))),
        100.0 * float(np.mean(outcome_mmol > 10.0)),
        _has_sustained_low(
            times_ns=safety_times,
            values_mmol=safety_mmol,
            threshold=3.9,
        ),
        _has_sustained_low(
            times_ns=safety_times,
            values_mmol=safety_mmol,
            threshold=3.0,
        ),
        int(len(outcome_times)),
    )


def build_subject_timing_episodes(
    *,
    subject_id: str,
    times_ns: np.ndarray,
    cgm_values_mgdl: np.ndarray,
    carbs_g: np.ndarray,
    bolus_units: np.ndarray,
) -> TimingSubjectResult:
    """Build leakage-safe labels and observational action timing pairs."""

    times, cgm, carbs, bolus = _deduplicate_grid(
        times_ns=times_ns,
        cgm_values_mgdl=cgm_values_mgdl,
        carbs_g=carbs_g,
        bolus_units=bolus_units,
    )
    clusters = _carb_clusters(times, carbs)
    eligible_clusters = [
        (index, cluster)
        for index, cluster in enumerate(clusters)
        if cluster[2] >= MINIMUM_MEAL_CARBS_G
    ]
    episodes: list[TimingEpisode] = []
    no_bolus = 0
    next_meal = 0
    outcome_unavailable = 0
    for source_cluster_index, (
        meal_at,
        _,
        total_carbs,
    ) in eligible_clusters:
        if (
            source_cluster_index + 1 < len(clusters)
            and clusters[source_cluster_index + 1][0]
            <= meal_at + OUTCOME_END_MINUTES * MINUTE_NS
        ):
            next_meal += 1
            continue
        pair_start = meal_at + PAIR_WINDOW_START_MINUTES * MINUTE_NS
        pair_end = meal_at + PAIR_WINDOW_END_MINUTES * MINUTE_NS
        left = int(np.searchsorted(times, pair_start, side="left"))
        right = int(np.searchsorted(times, pair_end, side="right"))
        candidate_positions = [
            position
            for position in range(left, right)
            if bolus[position] >= MINIMUM_BOLUS_UNITS
        ]
        if not candidate_positions:
            no_bolus += 1
            continue
        selected_position = min(
            candidate_positions,
            key=lambda position: (
                -float(bolus[position]),
                abs(int(times[position]) - meal_at),
                int(times[position]),
            ),
        )
        measured = _outcome(
            times_ns=times,
            cgm_values_mgdl=cgm,
            meal_at_ns=meal_at,
        )
        if measured is None:
            outcome_unavailable += 1
            continue
        timing_minutes = (
            int(times[selected_position]) - meal_at
        ) / MINUTE_NS
        premeal_right = int(np.searchsorted(times, meal_at, side="right"))
        premeal_values = cgm[:premeal_right]
        finite_positions = np.flatnonzero(np.isfinite(premeal_values))
        premeal_cgm = (
            float(premeal_values[finite_positions[-1]] / 18.0)
            if len(finite_positions)
            else math.nan
        )
        later_left = int(
            np.searchsorted(
                times,
                int(times[selected_position]),
                side="right",
            )
        )
        later_right = int(
            np.searchsorted(
                times,
                meal_at + OUTCOME_END_MINUTES * MINUTE_NS,
                side="right",
            )
        )
        tir, tar, l1, l2, point_count = measured
        episodes.append(
            TimingEpisode(
                subject_id=subject_id,
                meal_at_ns=meal_at,
                dose_at_ns=int(times[selected_position]),
                timing_minutes=float(timing_minutes),
                timing_band=timing_band(float(timing_minutes)),
                carbs_g=float(total_carbs),
                carbs_stratum=carbs_stratum(float(total_carbs)),
                dose_units=float(bolus[selected_position]),
                premeal_cgm_mmol=premeal_cgm,
                postmeal_tir_pct=float(tir),
                postmeal_time_above_10_pct=float(tar),
                postmeal_hypo_l1=bool(l1),
                postmeal_hypo_l2=bool(l2),
                outcome_point_count=point_count,
                later_bolus_units=float(
                    np.sum(bolus[later_left:later_right])
                ),
            )
        )
    return TimingSubjectResult(
        subject_id=subject_id,
        episodes=tuple(episodes),
        positive_carb_row_count=int(np.sum(carbs > 0)),
        meal_cluster_count=len(clusters),
        meal_cluster_at_least_10g_count=len(eligible_clusters),
        no_candidate_bolus_count=no_bolus,
        next_meal_confounder_count=next_meal,
        outcome_unavailable_count=outcome_unavailable,
    )


def episode_dict(episode: TimingEpisode) -> dict[str, object]:
    return {
        key: value.item() if isinstance(value, np.generic) else value
        for key, value in episode.__dict__.items()
    }


def summarize_timing_bands(
    episodes: Sequence[Mapping[str, object]],
) -> dict[str, dict[str, object]]:
    output: dict[str, dict[str, object]] = {}
    for band in TIMING_BANDS:
        rows = [row for row in episodes if row["timing_band"] == band]
        subjects = sorted({str(row["subject_id"]) for row in rows})
        output[band] = {
            "episode_count": len(rows),
            "subject_count": len(subjects),
            "mean_timing_minutes": (
                round(float(np.mean([row["timing_minutes"] for row in rows])), 6)
                if rows
                else None
            ),
            "mean_tir_pct": (
                round(float(np.mean([row["postmeal_tir_pct"] for row in rows])), 6)
                if rows
                else None
            ),
            "mean_time_above_10_pct": (
                round(
                    float(
                        np.mean(
                            [
                                row["postmeal_time_above_10_pct"]
                                for row in rows
                            ]
                        )
                    ),
                    6,
                )
                if rows
                else None
            ),
            "l1_episode_rate_pct": (
                round(
                    100.0
                    * float(
                        np.mean([bool(row["postmeal_hypo_l1"]) for row in rows])
                    ),
                    6,
                )
                if rows
                else None
            ),
            "l2_episode_rate_pct": (
                round(
                    100.0
                    * float(
                        np.mean([bool(row["postmeal_hypo_l2"]) for row in rows])
                    ),
                    6,
                )
                if rows
                else None
            ),
        }
    return output


def within_subject_band_difference(
    episodes: Sequence[Mapping[str, object]],
    *,
    band: str,
    outcome_key: str,
    seed: int = BOOTSTRAP_SEED,
    replicates: int = BOOTSTRAP_REPLICATES,
) -> dict[str, object]:
    by_subject: dict[str, dict[str, list[float]]] = {}
    for row in episodes:
        row_band = str(row["timing_band"])
        if row_band not in {band, REFERENCE_TIMING_BAND}:
            continue
        by_subject.setdefault(str(row["subject_id"]), {}).setdefault(
            row_band,
            [],
        ).append(float(row[outcome_key]))
    differences = np.asarray(
        [
            np.mean(values[band]) - np.mean(values[REFERENCE_TIMING_BAND])
            for values in by_subject.values()
            if band in values and REFERENCE_TIMING_BAND in values
        ],
        dtype=float,
    )
    if not len(differences):
        return {
            "estimate": None,
            "lower_95": None,
            "upper_95": None,
            "paired_subject_count": 0,
            "replicates": replicates,
            "seed": seed,
        }
    rng = np.random.default_rng(seed)
    indices = rng.integers(
        0,
        len(differences),
        size=(replicates, len(differences)),
    )
    draws = differences[indices].mean(axis=1)
    return {
        "estimate": round(float(np.mean(differences)), 6),
        "lower_95": round(float(np.quantile(draws, 0.025)), 6),
        "upper_95": round(float(np.quantile(draws, 0.975)), 6),
        "paired_subject_count": int(len(differences)),
        "replicates": int(replicates),
        "seed": int(seed),
    }


def patient_paired_timing_difference(
    rows: Sequence[Mapping[str, object]],
    *,
    timing_minutes: int,
    outcome_key: str,
    reference_minutes: int = 0,
    seed: int = BOOTSTRAP_SEED,
    replicates: int = BOOTSTRAP_REPLICATES,
) -> dict[str, object]:
    by_episode: dict[str, dict[int, Mapping[str, object]]] = {}
    for row in rows:
        by_episode.setdefault(str(row["episode_id"]), {})[
            int(row["timing_minutes"])
        ] = row
    by_patient: dict[str, list[float]] = {}
    for timings in by_episode.values():
        if timing_minutes not in timings or reference_minutes not in timings:
            continue
        candidate = timings[timing_minutes]
        reference = timings[reference_minutes]
        by_patient.setdefault(str(candidate["patient_name"]), []).append(
            float(candidate[outcome_key]) - float(reference[outcome_key])
        )
    patient_means = np.asarray(
        [
            float(np.mean(by_patient[patient]))
            for patient in sorted(by_patient)
        ],
        dtype=float,
    )
    if not len(patient_means):
        raise ValueError("no complete paired simulator timing outcomes")
    rng = np.random.default_rng(seed)
    indices = rng.integers(
        0,
        len(patient_means),
        size=(replicates, len(patient_means)),
    )
    draws = patient_means[indices].mean(axis=1)
    return {
        "estimate": round(float(patient_means.mean()), 6),
        "lower_95": round(float(np.quantile(draws, 0.025)), 6),
        "upper_95": round(float(np.quantile(draws, 0.975)), 6),
        "patient_block_count": int(len(patient_means)),
        "episode_count": int(len(by_episode)),
        "replicates": int(replicates),
        "seed": int(seed),
    }

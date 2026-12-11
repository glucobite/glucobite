"""Population M1/M2 primitives for public T1D datasets.

This module is additive to the personal M1 harness.  It reuses its causal
sample builder, baselines, metrics, and sealed-holdout discipline while adding
leave-subjects-out splits and a fixed deterministic LightGBM candidate.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import timezone
from hashlib import sha256
import json
import math
import random
from typing import Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo

import numpy as np

from services.cgm_backtest import (
    BACKTEST_VERSION,
    CONTRACT_VERSION,
    MIN_M2_RAPID_SESSION_DAY_BLOCKS,
    M2_RAPID_CHANGE_DELTA_PCT,
    RAPID_RATE_MMOL_PER_MIN,
    CgmSample,
    Prediction,
    build_samples,
    build_split_manifest,
    evaluate_folds,
    lag_vector,
    summarize_predictions,
)
from services.cgm_data_contract import ContractConfig
from services.model_a_features import (
    FEATURE_NAMES as CGM_FEATURE_NAMES,
    FEATURE_VERSION as PUBLIC_FEATURE_VERSION,
    cgm_feature_vector,
)
from services.public_data import PublicDataset, PublicSubject


PUBLIC_BACKTEST_VERSION = "public-m1m2-backtest-v1"
PUBLIC_SPLIT_VERSION = "public-loso-split-v1"
PUBLIC_MODEL_VERSION = "public-lightgbm-v1"
UTC = timezone.utc

POPULATION_HOLDOUT_FRACTION = 0.20
POPULATION_FOLDS = 5
LOW_GLUCOSE_NONINFERIORITY_MARGIN_MMOL = 0.60
BOOTSTRAP_SEED_VERSION = "public-block-bootstrap-v1"

LIGHTGBM_PARAMS = {
    "objective": "regression_l1",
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

# ⭐ B31.5: název featury nese historické „biexponential" — vzorec je exponenciála
# oref0; ⛔ NEPŘEJMENOVÁVAT (natrénovaný bundle Modelu A).
IOB_FEATURE_NAME = "causal_biexponential_iob_units"


@dataclass(frozen=True)
class PublicSampleSet:
    samples: tuple[CgmSample, ...]
    samples_by_subject: Mapping[str, tuple[CgmSample, ...]]
    subjects: Mapping[str, PublicSubject]
    context_by_sample: Mapping[str, tuple[str, str]]
    diagnostics: Mapping[str, object]


def _digest_lines(values: Iterable[str]) -> str:
    digest = sha256()
    for value in sorted(values):
        digest.update(value.encode("utf-8"))
        digest.update(b"\n")
    return f"sha256:{digest.hexdigest()}"


def _manifest_hash(manifest: Mapping) -> str:
    payload = json.dumps(
        manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return f"sha256:{sha256(payload).hexdigest()}"


def combined_dataset_fingerprint(datasets: Sequence[PublicDataset]) -> str:
    payload = {
        "adapter_datasets": [
            {
                "dataset_id": dataset.dataset_id,
                "fingerprint": dataset.fingerprint,
            }
            for dataset in sorted(datasets, key=lambda item: item.dataset_id)
        ],
        "contract_version": CONTRACT_VERSION,
        "backtest_version": PUBLIC_BACKTEST_VERSION,
    }
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return f"sha256:{sha256(encoded).hexdigest()}"


def build_public_samples(
    datasets: Sequence[PublicDataset],
    *,
    contract_config: ContractConfig | None = None,
) -> PublicSampleSet:
    config = contract_config or ContractConfig()
    samples: list[CgmSample] = []
    samples_by_subject: dict[str, tuple[CgmSample, ...]] = {}
    subjects: dict[str, PublicSubject] = {}
    context_by_sample: dict[str, tuple[str, str]] = {}
    rows = []

    for dataset in sorted(datasets, key=lambda item: item.dataset_id):
        for subject in sorted(dataset.subjects, key=lambda item: item.subject_key):
            if subject.subject_key in subjects:
                raise AssertionError(f"duplicate subject key: {subject.subject_key}")
            _, subject_samples, diagnostics = build_samples(
                subject.cgm,
                config=config,
            )
            subjects[subject.subject_key] = subject
            samples_by_subject[subject.subject_key] = subject_samples
            for sample in subject_samples:
                if sample.sample_id in context_by_sample:
                    raise AssertionError("sample ID collision between public subjects")
                context_by_sample[sample.sample_id] = (
                    dataset.dataset_id,
                    subject.subject_key,
                )
            samples.extend(subject_samples)
            rows.append(
                {
                    "dataset_id": dataset.dataset_id,
                    "subject_key": subject.subject_key,
                    "raw_cgm_count": len(subject.cgm),
                    "valid_sample_count": len(subject_samples),
                    "strict_feature_eligible_count": sum(
                        lag_vector(sample) is not None for sample in subject_samples
                    ),
                    "rapid_change_count": sum(
                        sample.slope_mmol_per_min is not None
                        and abs(sample.slope_mmol_per_min)
                        >= RAPID_RATE_MMOL_PER_MIN
                        for sample in subject_samples
                    ),
                    "label_reasons": diagnostics["label_reasons"],
                }
            )
    samples.sort(key=lambda item: (item.decision_at, item.sample_id))
    return PublicSampleSet(
        samples=tuple(samples),
        samples_by_subject=samples_by_subject,
        subjects=subjects,
        context_by_sample=context_by_sample,
        diagnostics={
            "subjects": rows,
            "subject_count": len(subjects),
            "valid_sample_count": len(samples),
            "strict_feature_eligible_count": sum(
                lag_vector(sample) is not None for sample in samples
            ),
            "rapid_change_count": sum(
                sample.slope_mmol_per_min is not None
                and abs(sample.slope_mmol_per_min) >= RAPID_RATE_MMOL_PER_MIN
                for sample in samples
            ),
        },
    )


def _subject_rank(subject_key: str, dataset_fingerprint: str) -> str:
    payload = (
        f"{PUBLIC_SPLIT_VERSION}|{dataset_fingerprint}|{subject_key}"
    ).encode("utf-8")
    return sha256(payload).hexdigest()


def build_population_split_manifest(
    sample_set: PublicSampleSet,
    *,
    dataset_fingerprint: str,
    requested_folds: int = POPULATION_FOLDS,
    holdout_fraction: float = POPULATION_HOLDOUT_FRACTION,
) -> dict:
    """Freeze a deterministic leave-subjects-out split with sealed subjects."""

    populated = sorted(
        (
            subject_key
            for subject_key, values in sample_set.samples_by_subject.items()
            if values
        ),
        key=lambda key: (_subject_rank(key, dataset_fingerprint), key),
    )
    if len(populated) < 6:
        raise ValueError("population split requires at least six non-empty subjects")
    holdout_count = max(1, math.ceil(len(populated) * holdout_fraction))
    if len(populated) - holdout_count < 4:
        raise ValueError("too few development subjects after sealing holdout")
    holdout_subjects = tuple(populated[-holdout_count:])
    development_subjects = tuple(populated[:-holdout_count])
    fold_count = min(requested_folds, len(development_subjects))
    validation_groups = [
        development_subjects[index::fold_count] for index in range(fold_count)
    ]
    all_by_id = {sample.sample_id: sample for sample in sample_set.samples}
    folds = []
    validation_ids_all: set[str] = set()
    for fold_index, validation_subjects in enumerate(validation_groups, start=1):
        train_subjects = tuple(
            item for item in development_subjects if item not in validation_subjects
        )
        train_ids = sorted(
            sample.sample_id
            for subject_key in train_subjects
            for sample in sample_set.samples_by_subject[subject_key]
        )
        validation_ids = sorted(
            sample.sample_id
            for subject_key in validation_subjects
            for sample in sample_set.samples_by_subject[subject_key]
        )
        train_sessions = {
            all_by_id[sample_id].session_id for sample_id in train_ids
        }
        validation_sessions = {
            all_by_id[sample_id].session_id for sample_id in validation_ids
        }
        train_raw = {
            raw_ref
            for sample_id in train_ids
            for raw_ref in all_by_id[sample_id].raw_refs
        }
        validation_raw = {
            raw_ref
            for sample_id in validation_ids
            for raw_ref in all_by_id[sample_id].raw_refs
        }
        subject_overlap = set(train_subjects) & set(validation_subjects)
        if subject_overlap or train_sessions & validation_sessions or train_raw & validation_raw:
            raise AssertionError("population split leakage invariant failed")
        validation_ids_all.update(validation_ids)
        folds.append(
            {
                "fold_id": f"population-fold-{fold_index}",
                "train_subject_ids": list(train_subjects),
                "validation_subject_ids": list(validation_subjects),
                "train_sample_ids": train_ids,
                "validation_sample_ids": validation_ids,
                "invariants": {
                    "subject_overlap_count": 0,
                    "session_overlap_count": 0,
                    "raw_cgm_ref_overlap_count": 0,
                },
            }
        )

    holdout_ids = sorted(
        sample.sample_id
        for subject_key in holdout_subjects
        for sample in sample_set.samples_by_subject[subject_key]
    )
    if validation_ids_all & set(holdout_ids):
        raise AssertionError("sealed subject holdout entered a development fold")
    manifest = {
        "metadata": {
            "split_version": PUBLIC_SPLIT_VERSION,
            "backtest_version": PUBLIC_BACKTEST_VERSION,
            "personal_backtest_version_reused": BACKTEST_VERSION,
            "contract_version": CONTRACT_VERSION,
            "dataset_fingerprint": dataset_fingerprint,
            "deterministic": True,
        },
        "protocol": {
            "kind": "population_leave_subjects_out",
            "subject_disjoint": True,
            "session_disjoint": True,
            "raw_cgm_reuse_across_train_validation": False,
            "requested_folds": requested_folds,
            "actual_folds": len(folds),
            "holdout_fraction_by_subject": holdout_fraction,
            "time_embargo": (
                "not applicable between different subjects; per-subject track "
                "retains the frozen 60-minute embargo"
            ),
        },
        "population": {
            "subject_count": len(populated),
            "development_subject_count": len(development_subjects),
            "all_valid_sample_count": len(sample_set.samples),
            "rolling_validation_unique_count": len(validation_ids_all),
            "rolling_validation_ids_sha256": _digest_lines(validation_ids_all),
        },
        "folds": folds,
        "holdout": {
            "status": "SEALED",
            "opened": False,
            "metrics_computed": False,
            "label_values_in_manifest": False,
            "subject_ids": list(holdout_subjects),
            "sample_count": len(holdout_ids),
            "sample_ids": holdout_ids,
            "sample_ids_sha256": _digest_lines(holdout_ids),
        },
        "invariants": {
            "all_folds_subject_disjoint": True,
            "all_folds_session_disjoint": True,
            "all_folds_raw_cgm_disjoint": True,
            "holdout_subjects_disjoint_from_development": True,
            "holdout_never_evaluated_by_this_harness": True,
        },
    }
    hash_payload = dict(manifest)
    manifest["metadata"]["manifest_content_sha256"] = _manifest_hash(hash_payload)
    return manifest


def build_per_subject_split_manifests(
    sample_set: PublicSampleSet,
    *,
    dataset_fingerprint: str,
) -> tuple[dict[str, dict], dict[str, str]]:
    """Apply the unchanged personal M1 rolling split to every public subject."""

    manifests: dict[str, dict] = {}
    failures: dict[str, str] = {}
    for subject_key, samples in sorted(sample_set.samples_by_subject.items()):
        if not samples:
            failures[subject_key] = "no valid cgm-contract-v2 samples"
            continue
        subject_fingerprint = _digest_lines(
            (
                dataset_fingerprint,
                subject_key,
                *(sample.sample_id for sample in samples),
            )
        )
        try:
            manifest = build_split_manifest(
                samples,
                dataset_fingerprint=subject_fingerprint,
            )
        except ValueError as exc:
            failures[subject_key] = str(exc)
            continue
        manifests[subject_key] = manifest
    return manifests, failures


def _fit_lightgbm(
    samples: Sequence[CgmSample],
    *,
    iob_by_sample: Mapping[str, float] | None = None,
    require_iob: bool = False,
):
    from lightgbm import LGBMRegressor

    rows = []
    targets = []
    for sample in samples:
        features = cgm_feature_vector(sample)
        if features is None:
            continue
        if require_iob and sample.sample_id not in (iob_by_sample or {}):
            continue
        row = list(features)
        if require_iob:
            row.append(float(iob_by_sample[sample.sample_id]))
        rows.append(row)
        targets.append(sample.observed)
    if len(rows) < 100:
        return None, len(rows)
    model = LGBMRegressor(**LIGHTGBM_PARAMS)
    model.fit(np.asarray(rows, dtype=float), np.asarray(targets, dtype=float))
    return model, len(rows)


def _predict_lightgbm(
    model,
    samples: Sequence[CgmSample],
    *,
    name: str,
    fold_id: str,
    iob_by_sample: Mapping[str, float] | None = None,
    require_iob: bool = False,
) -> list[Prediction]:
    selected: list[CgmSample] = []
    rows = []
    for sample in samples:
        features = cgm_feature_vector(sample)
        if features is None:
            continue
        if require_iob and sample.sample_id not in (iob_by_sample or {}):
            continue
        row = list(features)
        if require_iob:
            row.append(float(iob_by_sample[sample.sample_id]))
        selected.append(sample)
        rows.append(row)
    if not rows:
        return []
    values = model.predict(np.asarray(rows, dtype=float))
    return [
        Prediction(name, fold_id, sample, float(value))
        for sample, value in zip(selected, values)
        if math.isfinite(float(value))
    ]


def evaluate_population_models(
    sample_set: PublicSampleSet,
    manifest: Mapping,
    *,
    point_in_time_iob: Mapping[str, float],
) -> tuple[dict[str, tuple[Prediction, ...]], dict]:
    """Evaluate M1 baselines plus three fixed LightGBM variants on dev folds."""

    baseline_predictions, baseline_diagnostics = evaluate_folds(
        sample_set.samples,
        manifest,
        point_in_time_iob=point_in_time_iob,
    )
    predictions: dict[str, list[Prediction]] = {
        key: list(value) for key, value in baseline_predictions.items()
    }
    by_id = {sample.sample_id: sample for sample in sample_set.samples}
    holdout_ids = set(manifest["holdout"]["sample_ids"])
    fold_rows = []
    for fold in manifest["folds"]:
        fold_id = fold["fold_id"]
        if set(fold["train_sample_ids"]) & holdout_ids:
            raise AssertionError("sealed holdout entered LightGBM training")
        if set(fold["validation_sample_ids"]) & holdout_ids:
            raise AssertionError("sealed holdout entered LightGBM validation")
        train = [by_id[sample_id] for sample_id in fold["train_sample_ids"]]
        validation = [
            by_id[sample_id] for sample_id in fold["validation_sample_ids"]
        ]

        cgm_model, cgm_train_count = _fit_lightgbm(train)
        cgm_predictions = (
            _predict_lightgbm(
                cgm_model,
                validation,
                name="lightgbm_cgm",
                fold_id=fold_id,
            )
            if cgm_model is not None
            else []
        )
        predictions.setdefault("lightgbm_cgm", []).extend(cgm_predictions)

        ablation_train = [
            sample for sample in train if sample.sample_id in point_in_time_iob
        ]
        control_model, control_train_count = _fit_lightgbm(ablation_train)
        iob_model, iob_train_count = _fit_lightgbm(
            ablation_train,
            iob_by_sample=point_in_time_iob,
            require_iob=True,
        )
        ablation_validation = [
            sample
            for sample in validation
            if sample.sample_id in point_in_time_iob
        ]
        control_predictions = (
            _predict_lightgbm(
                control_model,
                ablation_validation,
                name="lightgbm_cgm_ablation_control",
                fold_id=fold_id,
            )
            if control_model is not None
            else []
        )
        iob_predictions = (
            _predict_lightgbm(
                iob_model,
                ablation_validation,
                name="lightgbm_cgm_iob",
                fold_id=fold_id,
                iob_by_sample=point_in_time_iob,
                require_iob=True,
            )
            if iob_model is not None
            else []
        )
        predictions.setdefault("lightgbm_cgm_ablation_control", []).extend(
            control_predictions
        )
        predictions.setdefault("lightgbm_cgm_iob", []).extend(iob_predictions)
        fold_rows.append(
            {
                "fold_id": fold_id,
                "train_count": len(train),
                "validation_count": len(validation),
                "lightgbm_cgm_train_eligible": cgm_train_count,
                "lightgbm_cgm_predictions": len(cgm_predictions),
                "iob_ablation_train_candidates": len(ablation_train),
                "iob_ablation_control_train_eligible": control_train_count,
                "iob_train_eligible": iob_train_count,
                "iob_validation_candidates": len(ablation_validation),
                "iob_control_predictions": len(control_predictions),
                "iob_predictions": len(iob_predictions),
            }
        )
    return (
        {
            key: tuple(value)
            for key, value in sorted(predictions.items())
        },
        {
            "baseline": baseline_diagnostics,
            "lightgbm_folds": fold_rows,
            "model_version": PUBLIC_MODEL_VERSION,
            "feature_version": PUBLIC_FEATURE_VERSION,
            "cgm_feature_names": list(CGM_FEATURE_NAMES),
            "iob_feature_name": IOB_FEATURE_NAME,
            "lightgbm_params": LIGHTGBM_PARAMS,
        },
    )


def _block_key(
    prediction: Prediction,
    subject_key: str,
    timezone_name: str,
) -> str:
    local_date = (
        prediction.sample.decision_at.astimezone(ZoneInfo(timezone_name))
        .date()
        .isoformat()
    )
    return f"{subject_key}|{prediction.sample.session_id}|{local_date}"


def paired_block_comparison(
    candidate: Sequence[Prediction],
    comparator: Sequence[Prediction],
    *,
    context_by_sample: Mapping[str, tuple[str, str]],
    timezone_by_subject: Mapping[str, str],
    bootstrap_replicates: int,
    seed_key: str,
    rapid_only: bool = False,
    low_only: bool = False,
) -> dict:
    comparator_by_id = {item.sample.sample_id: item for item in comparator}
    selected = []
    for item in candidate:
        other = comparator_by_id.get(item.sample.sample_id)
        if other is None:
            continue
        slope = item.sample.slope_mmol_per_min
        if rapid_only and (
            slope is None or abs(slope) < RAPID_RATE_MMOL_PER_MIN
        ):
            continue
        if low_only and item.sample.observed >= 3.9:
            continue
        selected.append((item, other))
    blocks: dict[str, list[tuple[Prediction, Prediction]]] = defaultdict(list)
    for item, other in selected:
        subject_key = context_by_sample[item.sample.sample_id][1]
        blocks[
            _block_key(
                item,
                subject_key,
                timezone_by_subject[subject_key],
            )
        ].append((item, other))
    summaries = []
    for _, values in sorted(blocks.items()):
        candidate_error = sum(
            abs(item.predicted - item.sample.observed) for item, _ in values
        )
        comparator_error = sum(
            abs(other.predicted - other.sample.observed) for _, other in values
        )
        summaries.append((len(values), candidate_error, comparator_error))
    total_count = sum(item[0] for item in summaries)
    candidate_total = sum(item[1] for item in summaries)
    comparator_total = sum(item[2] for item in summaries)
    candidate_mae = candidate_total / total_count if total_count else None
    comparator_mae = comparator_total / total_count if total_count else None

    seed_payload = (
        f"{BOOTSTRAP_SEED_VERSION}|{seed_key}|{bootstrap_replicates}"
    ).encode("utf-8")
    rng = random.Random(
        int.from_bytes(sha256(seed_payload).digest()[:8], "big")
    )
    improvements = []
    excess_errors = []
    for _ in range(bootstrap_replicates):
        count = candidate_error = comparator_error = 0.0
        for _ in summaries:
            block_count, block_candidate, block_comparator = summaries[
                rng.randrange(len(summaries))
            ]
            count += block_count
            candidate_error += block_candidate
            comparator_error += block_comparator
        if count <= 0:
            continue
        candidate_bootstrap_mae = candidate_error / count
        comparator_bootstrap_mae = comparator_error / count
        excess_errors.append(candidate_bootstrap_mae - comparator_bootstrap_mae)
        if comparator_error > 0:
            improvements.append(
                100.0 * (comparator_error - candidate_error) / comparator_error
            )

    def quantile(values: Sequence[float], probability: float) -> float | None:
        if not values:
            return None
        return float(np.quantile(np.asarray(values, dtype=float), probability))

    return {
        "sample_count": total_count,
        "block_count": len(summaries),
        "candidate_mae_mmol": round(candidate_mae, 4)
        if candidate_mae is not None
        else None,
        "comparator_mae_mmol": round(comparator_mae, 4)
        if comparator_mae is not None
        else None,
        "paired_relative_improvement_pct": round(
            100.0 * (comparator_mae - candidate_mae) / comparator_mae,
            3,
        )
        if comparator_mae
        else None,
        "paired_relative_improvement_95_ci_pct": [
            round(quantile(improvements, 0.025), 3),
            round(quantile(improvements, 0.975), 3),
        ]
        if improvements
        else None,
        "candidate_minus_comparator_mae_95_ci_mmol": [
            round(quantile(excess_errors, 0.025), 4),
            round(quantile(excess_errors, 0.975), 4),
        ]
        if excess_errors
        else None,
        "bootstrap_replicates": bootstrap_replicates,
        "rapid_only": rapid_only,
        "low_only": low_only,
    }


def _predictions_for_subject(
    predictions: Sequence[Prediction],
    context_by_sample: Mapping[str, tuple[str, str]],
    subject_key: str,
) -> tuple[Prediction, ...]:
    return tuple(
        item
        for item in predictions
        if context_by_sample[item.sample.sample_id][1] == subject_key
    )


def summarize_public_models(
    predictions: Mapping[str, Sequence[Prediction]],
    manifest: Mapping,
    sample_set: PublicSampleSet,
    *,
    bootstrap_replicates: int,
) -> dict:
    names = (
        "persistence",
        "linear_trend",
        "ridge_ar",
        "kalman",
        "server_m278",
        "mobile_m278",
        "lightgbm_cgm",
        "lightgbm_cgm_ablation_control",
        "lightgbm_cgm_iob",
    )
    pooled = summarize_predictions(
        predictions,
        manifest,
        timezone_name="UTC",
        bootstrap_replicates=bootstrap_replicates,
        baseline_names=names,
    )
    persistence = predictions.get("persistence", ())
    ridge = predictions.get("ridge_ar", ())
    lightgbm = predictions.get("lightgbm_cgm", ())
    control = predictions.get("lightgbm_cgm_ablation_control", ())
    iob = predictions.get("lightgbm_cgm_iob", ())
    timezone_by_subject = {
        key: subject.timezone_name
        for key, subject in sample_set.subjects.items()
    }

    rapid = paired_block_comparison(
        lightgbm,
        persistence,
        context_by_sample=sample_set.context_by_sample,
        timezone_by_subject=timezone_by_subject,
        bootstrap_replicates=bootstrap_replicates,
        seed_key=f"{manifest['metadata']['manifest_content_sha256']}|lgbm-vs-persistence|rapid",
        rapid_only=True,
    )
    low_vs_ridge = paired_block_comparison(
        lightgbm,
        ridge,
        context_by_sample=sample_set.context_by_sample,
        timezone_by_subject=timezone_by_subject,
        bootstrap_replicates=bootstrap_replicates,
        seed_key=f"{manifest['metadata']['manifest_content_sha256']}|lgbm-vs-ridge|low",
        low_only=True,
    )
    iob_overall = paired_block_comparison(
        iob,
        control,
        context_by_sample=sample_set.context_by_sample,
        timezone_by_subject=timezone_by_subject,
        bootstrap_replicates=bootstrap_replicates,
        seed_key=f"{manifest['metadata']['manifest_content_sha256']}|iob-vs-control|overall",
    )
    iob_rapid = paired_block_comparison(
        iob,
        control,
        context_by_sample=sample_set.context_by_sample,
        timezone_by_subject=timezone_by_subject,
        bootstrap_replicates=bootstrap_replicates,
        seed_key=f"{manifest['metadata']['manifest_content_sha256']}|iob-vs-control|rapid",
        rapid_only=True,
    )
    baseline_challenges = {}
    for baseline_name in (
        "linear_trend",
        "ridge_ar",
        "kalman",
        "server_m278",
        "mobile_m278",
    ):
        baseline_challenges[baseline_name] = paired_block_comparison(
            lightgbm,
            predictions.get(baseline_name, ()),
            context_by_sample=sample_set.context_by_sample,
            timezone_by_subject=timezone_by_subject,
            bootstrap_replicates=bootstrap_replicates,
            seed_key=(
                f"{manifest['metadata']['manifest_content_sha256']}|"
                f"lgbm-vs-{baseline_name}|rapid"
            ),
            rapid_only=True,
        )

    rapid_ci = rapid["paired_relative_improvement_95_ci_pct"]
    low_excess_ci = low_vs_ridge["candidate_minus_comparator_mae_95_ci_mmol"]
    all_baselines_beaten = all(
        comparison["block_count"] >= MIN_M2_RAPID_SESSION_DAY_BLOCKS
        and comparison["paired_relative_improvement_95_ci_pct"] is not None
        and comparison["paired_relative_improvement_95_ci_pct"][0] > 0
        for comparison in baseline_challenges.values()
    )
    method_gate = (
        rapid["block_count"] >= MIN_M2_RAPID_SESSION_DAY_BLOCKS
        and rapid_ci is not None
        and rapid_ci[0] >= M2_RAPID_CHANGE_DELTA_PCT
        and low_excess_ci is not None
        and low_excess_ci[1] <= LOW_GLUCOSE_NONINFERIORITY_MARGIN_MMOL
        and all_baselines_beaten
    )
    iob_ci = iob_rapid["paired_relative_improvement_95_ci_pct"]
    iob_gate = (
        iob_rapid["block_count"] >= MIN_M2_RAPID_SESSION_DAY_BLOCKS
        and iob_ci is not None
        and iob_ci[0] >= M2_RAPID_CHANGE_DELTA_PCT
    )

    per_subject = {}
    holdout_subjects = set(manifest["holdout"].get("subject_ids", ()))
    for subject_key in sorted(sample_set.subjects):
        subject_persistence = _predictions_for_subject(
            persistence, sample_set.context_by_sample, subject_key
        )
        subject_lightgbm = _predictions_for_subject(
            lightgbm, sample_set.context_by_sample, subject_key
        )
        per_subject[subject_key] = {
            "split_role": (
                "sealed_holdout"
                if subject_key in holdout_subjects
                else "development_validation"
            ),
            "validation_persistence_predictions": len(subject_persistence),
            "validation_lightgbm_predictions": len(subject_lightgbm),
            "overall": paired_block_comparison(
                subject_lightgbm,
                subject_persistence,
                context_by_sample=sample_set.context_by_sample,
                timezone_by_subject=timezone_by_subject,
                bootstrap_replicates=bootstrap_replicates,
                seed_key=(
                    f"{manifest['metadata']['manifest_content_sha256']}|"
                    f"subject:{subject_key}|overall"
                ),
            ),
            "rapid_change": paired_block_comparison(
                subject_lightgbm,
                subject_persistence,
                context_by_sample=sample_set.context_by_sample,
                timezone_by_subject=timezone_by_subject,
                bootstrap_replicates=bootstrap_replicates,
                seed_key=(
                    f"{manifest['metadata']['manifest_content_sha256']}|"
                    f"subject:{subject_key}|rapid"
                ),
                rapid_only=True,
            ),
        }

    return {
        "pooled_metrics": pooled,
        "primary_gate": {
            "verdict": "GO_PUBLIC_METHOD" if method_gate else "NO_GO_PUBLIC_METHOD",
            "candidate": "lightgbm_cgm",
            "comparator": "persistence",
            "rapid_change": rapid,
            "required_rapid_blocks": MIN_M2_RAPID_SESSION_DAY_BLOCKS,
            "required_lower_95_ci_improvement_pct": M2_RAPID_CHANGE_DELTA_PCT,
            "all_baseline_rapid_challenges": baseline_challenges,
            "all_baselines_stably_beaten": all_baselines_beaten,
            "all_baseline_rule": (
                "paired rapid-change lower 95% CI > 0 against every frozen "
                "baseline, each with at least the frozen minimum block count"
            ),
            "low_glucose_noninferiority_vs_ridge": low_vs_ridge,
            "low_glucose_margin_mmol": LOW_GLUCOSE_NONINFERIORITY_MARGIN_MMOL,
            "holdout_opened": False,
        },
        "iob_ablation": {
            "verdict": "APPROVE_IOB" if iob_gate else "DO_NOT_APPROVE_IOB",
            "paired_control": "same IOB-covered train/validation rows, CGM-only",
            "overall": iob_overall,
            "rapid_change": iob_rapid,
            "required_rapid_blocks": MIN_M2_RAPID_SESSION_DAY_BLOCKS,
            "required_lower_95_ci_improvement_pct": M2_RAPID_CHANGE_DELTA_PCT,
        },
        "per_subject_population_validation": per_subject,
    }


def train_development_prior(
    sample_set: PublicSampleSet,
    manifest: Mapping,
) -> tuple[bytes, dict] | None:
    """Fit an unscored population prior on development subjects only."""

    holdout_ids = set(manifest["holdout"]["sample_ids"])
    development_ids = {
        sample_id
        for fold in manifest["folds"]
        for sample_id in fold["train_sample_ids"]
    } | {
        sample_id
        for fold in manifest["folds"]
        for sample_id in fold["validation_sample_ids"]
    }
    if development_ids & holdout_ids:
        raise AssertionError("sealed holdout entered prior training set")
    by_id = {sample.sample_id: sample for sample in sample_set.samples}
    development = [by_id[sample_id] for sample_id in sorted(development_ids)]
    model, train_count = _fit_lightgbm(development)
    if model is None:
        return None
    payload = (
        model.booster_.model_to_string()
        .replace("\r\n", "\n")
        .encode("utf-8")
    )
    metadata = {
        "model_version": PUBLIC_MODEL_VERSION,
        "feature_version": PUBLIC_FEATURE_VERSION,
        "feature_names": list(CGM_FEATURE_NAMES),
        "lightgbm_params": LIGHTGBM_PARAMS,
        "split_manifest_content_sha256": manifest["metadata"][
            "manifest_content_sha256"
        ],
        "dataset_fingerprint": manifest["metadata"]["dataset_fingerprint"],
        "development_subject_ids": sorted(
            {
                subject_id
                for fold in manifest["folds"]
                for subject_id in (
                    fold.get("train_subject_ids", ())
                    + fold.get("validation_subject_ids", ())
                )
            }
        ),
        "holdout_subject_ids": manifest["holdout"].get("subject_ids", []),
        "holdout_opened": False,
        "train_eligible_sample_count": train_count,
        "model_sha256": f"sha256:{sha256(payload).hexdigest()}",
        "serving_approved": False,
        "clinical_evidence": False,
        "intended_use": "offline population prior for later personalisation research",
    }
    return payload, metadata

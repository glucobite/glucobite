"""Leakage-safe point-in-time IOB reconstruction for offline model features."""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from datetime import timedelta
from functools import lru_cache
from typing import Iterable, Sequence

from services.cgm_backtest import CgmSample
# ⭐ B7 (2. 10. 2026): GLOBÁLNÍ VERZE parametrů IOB (= hodnoty před B7, `iob_service.INSULIN_SUBTYPE_PARAMS`) — vědomě, výzkumný model / featury natrénovaného bundlu; ⛔ ne per-uživatelské `user_iob_settings` (runbook B7.5).
from services.iob_service import _get_iob_params_for_subtype, _iob_fraction_biexp
from services.public_data import InsulinEvent, PublicSubject


CAUSAL_IOB_VERSION = "causal-iob-v1"


@lru_cache(maxsize=4096)
def _fraction_for_age(insulin_subtype: str, age_seconds: int) -> float:
    params = _get_iob_params_for_subtype(insulin_subtype)
    age_minutes = age_seconds / 60.0
    if age_minutes < 0 or age_minutes >= params["dia"]:
        return 0.0
    return _iob_fraction_biexp(
        age_minutes,
        params["dia"],
        params["peak"],
    )


def _event_iob(event: InsulinEvent, sample: CgmSample) -> float:
    if event.timestamp > sample.decision_at or event.available_at > sample.decision_at:
        return 0.0
    age_seconds = round(
        (sample.decision_at - event.timestamp).total_seconds()
    )
    return event.amount_units * _fraction_for_age(
        event.insulin_subtype,
        age_seconds,
    )


def reconstruct_subject_iob(
    subject: PublicSubject,
    samples: Sequence[CgmSample],
) -> tuple[dict[str, float], dict]:
    """Return IOB only where the entire maximum-DIA event stream is covered.

    An absent event inside an approved coverage interval is a real zero.  An
    absent event outside coverage is missing data and the feature abstains.
    """

    events = sorted(
        subject.insulin,
        key=lambda item: (item.timestamp, item.available_at, item.event_id),
    )
    timestamps = [item.timestamp for item in events]
    coverage_intervals = sorted(
        subject.insulin_coverage,
        key=lambda interval: (interval.start, interval.end),
    )
    coverage_starts = [interval.start for interval in coverage_intervals]
    values: dict[str, float] = {}
    active_counts: Counter[int] = Counter()
    for sample in samples:
        # B7: 300 min = max DIA globální verze (viz import výš), ⛔ ne per uživatel.
        required_start = sample.decision_at - timedelta(minutes=300)
        coverage_index = bisect_right(coverage_starts, required_start) - 1
        if (
            coverage_index < 0
            or coverage_intervals[coverage_index].end < sample.decision_at
        ):
            continue
        right = bisect_right(timestamps, sample.decision_at)
        left = bisect_right(timestamps, required_start)
        eligible = [
            event
            for event in events[left:right]
            if event.timestamp <= sample.decision_at
            and event.available_at <= sample.decision_at
        ]
        contributions = [_event_iob(event, sample) for event in eligible]
        active = sum(value > 0 for value in contributions)
        active_counts[active] += 1
        values[sample.sample_id] = round(sum(contributions), 6)
    return values, {
        "version": CAUSAL_IOB_VERSION,
        "subject_key": subject.subject_key,
        "event_count": len(events),
        "coverage_interval_count": len(subject.insulin_coverage),
        "sample_count": len(samples),
        "covered_sample_count": len(values),
        "coverage_pct": round(100.0 * len(values) / len(samples), 4)
        if samples
        else 0.0,
        "active_event_count_distribution": {
            str(key): value for key, value in sorted(active_counts.items())
        },
        "causal_rule": (
            "dose.timestamp<=t and dose.available_at<=t; full prior 300-minute "
            "delivered-insulin stream must be covered; fixed subtype DIA/peak"
        ),
    }


def reconstruct_population_iob(
    subjects: Iterable[PublicSubject],
    samples_by_subject: dict[str, Sequence[CgmSample]],
) -> tuple[dict[str, float], dict]:
    values: dict[str, float] = {}
    rows = []
    for subject in sorted(subjects, key=lambda item: item.subject_key):
        subject_values, diagnostics = reconstruct_subject_iob(
            subject,
            samples_by_subject.get(subject.subject_key, ()),
        )
        if values.keys() & subject_values.keys():
            raise AssertionError("IOB sample IDs overlap between public subjects")
        values.update(subject_values)
        rows.append(diagnostics)
    sample_count = sum(row["sample_count"] for row in rows)
    return values, {
        "version": CAUSAL_IOB_VERSION,
        "subjects": rows,
        "sample_count": sample_count,
        "covered_sample_count": len(values),
        "coverage_pct": round(100.0 * len(values) / sample_count, 4)
        if sample_count
        else 0.0,
    }

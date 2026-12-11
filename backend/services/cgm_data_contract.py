"""Leakage-safe CGM data contract shared by future training and serving.

M0 scope only: filtering, deterministic sensor sessionization, causal source
selection and the direct ``CGM(t+30)`` label rule.  This module performs no DB
writes and contains no model or treatment logic.

The important time distinction is:

* ``timestamp``   -- when the sensor measured glucose;
* ``available_at`` -- when the reading was available to GlucoBite.

A feature selected at decision time ``t`` must satisfy both timestamps <= t.
Labels are observations after t and therefore intentionally do not use
``available_at`` as a feature eligibility condition.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import logging
import math
from typing import Callable, Iterable, Sequence


CONTRACT_VERSION = "cgm-contract-v2"  # v2: source-aware label path gap (Track B, 2026-07)
UTC = timezone.utc
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ContractConfig:
    """Frozen M0 defaults; changing one requires a contract version bump."""

    session_gap: timedelta = timedelta(minutes=30)
    freshness: timedelta = timedelta(minutes=10)
    concurrent_window: timedelta = timedelta(minutes=10)
    conflict_delta_mmol: float = 1.0
    label_horizon: timedelta = timedelta(minutes=30)
    label_tolerance: timedelta = timedelta(minutes=2, seconds=30)
    # Max observed interval on the anchor->+30 min label path.
    # v2 (Track B): SOURCE-AWARE. Dexcom is ~5 min native, so it keeps the strict
    # 10 min. Libre via LibreLinkUp graphData is ~15 min native -- a 10 min path
    # gap therefore rejects EVERY well-formed 15 min series ("label_path_crosses_gap"),
    # which is why ~98% of Libre readings produced no CGM(t+30) pair. Admitting the
    # native Libre cadence is NOT interpolation: the label is still a real future
    # observation within +/-2m30s; we only stop rejecting the legitimate 15 min step.
    # Real-data sensitivity froze 16 min: batch-spacing p99=15.13 min and 16 min
    # retains 99.73% of the labels available at 20 min, while rejecting ambiguous
    # 18-19 min outages. Kept strictly < session_gap (30 min).
    max_label_path_gap: timedelta = timedelta(minutes=10)
    max_label_path_gap_libre: timedelta = timedelta(minutes=16)

    def path_gap_for(self, source_family: str) -> timedelta:
        """Native-cadence-aware max label-path gap.

        Libre (~15 min graphData cadence) is allowed a wider step than the strict
        default so a well-formed 15 min series is not discarded. Every other
        family (Dexcom ~5 min, unknown/future sources) keeps the strict default.
        """

        if source_family == "libre":
            return self.max_label_path_gap_libre
        return self.max_label_path_gap


@dataclass(frozen=True)
class RawCgmReading:
    """Minimal DB-independent reading accepted by the contract."""

    reading_id: int | str
    value: float
    timestamp: datetime
    source: str
    sensor_serial: str | None = None
    is_calibration: bool = False
    is_deleted: bool = False
    available_at: datetime | None = None


@dataclass(frozen=True)
class ContractReading:
    reading_id: int | str
    value: float
    timestamp: datetime
    available_at: datetime
    source: str
    source_family: str
    sensor_key: str
    session_id: str = ""

    def safe_ref(self) -> dict:
        """Decision-log representation without a raw sensor serial."""

        return {
            "reading_id": str(self.reading_id),
            "timestamp": _iso(self.timestamp),
            "available_at": _iso(self.available_at),
            "source": self.source,
            "session_id": self.session_id,
            "value_mmol": self.value,
        }


@dataclass(frozen=True)
class ExcludedReading:
    reading_id: int | str
    reason: str


@dataclass(frozen=True)
class DuplicateGroup:
    source: str
    sensor_key: str
    timestamp: datetime
    reading_ids: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class PreparationResult:
    readings: tuple[ContractReading, ...]
    excluded: tuple[ExcludedReading, ...]
    duplicate_groups: tuple[DuplicateGroup, ...]


@dataclass(frozen=True)
class SourceDecision:
    at: datetime
    selected: ContractReading | None
    reason: str
    candidates: tuple[ContractReading, ...] = field(default_factory=tuple)
    contract_version: str = CONTRACT_VERSION

    @property
    def abstained(self) -> bool:
        return self.selected is None

    def to_log_dict(self) -> dict:
        return {
            "event": "cgm_contract.source_decision",
            "contract_version": self.contract_version,
            "at": _iso(self.at),
            "reason": self.reason,
            "abstained": self.abstained,
            "selected": self.selected.safe_ref() if self.selected else None,
            "candidates": [candidate.safe_ref() for candidate in self.candidates],
        }


@dataclass(frozen=True)
class LabelResult:
    decision_at: datetime
    target_at: datetime
    reading: ContractReading | None
    reason: str
    contract_version: str = CONTRACT_VERSION

    @property
    def value(self) -> float | None:
        return self.reading.value if self.reading else None


DecisionSink = Callable[[SourceDecision], None]


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _aware_utc(value: datetime, field_name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    offset = value.utcoffset()
    if offset is None:
        raise ValueError(f"{field_name} must have a valid UTC offset")
    return value.astimezone(UTC)


def _source_family(source: str) -> str:
    if source.startswith("libre"):
        return "libre"
    if source.startswith("dexcom"):
        return "dexcom"
    if source.startswith("syai"):
        # SYAI-1 (2026-10-27): Syai Tag ~5 min native cadence (like Dexcom) ->
        # strict default label-path gap; named family instead of the raw value.
        return "syai"
    return source


def _sensor_key(sensor_serial: str | None) -> str:
    normalized = (sensor_serial or "").strip()
    return normalized if normalized else "<unknown>"


def _session_id(source: str, sensor_key: str, started_at: datetime) -> str:
    payload = f"{CONTRACT_VERSION}|{source}|{sensor_key}|{_iso(started_at)}"
    digest = sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f"{source}:{digest}"


def exclusion_reason(reading: RawCgmReading) -> str | None:
    """Return the first deterministic exclusion reason, or ``None``.

    The four M0 hard exclusions are deliberately explicit rather than inferred
    from a list of known good sources, so a future real sensor source is not
    silently dropped.
    """

    source = (reading.source or "").strip().lower()
    if reading.is_deleted:
        return "deleted"
    if source == "manual":
        return "manual"
    if source == "mock":
        return "mock"
    if reading.is_calibration:
        return "calibration"
    if not source:
        return "missing_source"
    try:
        value = float(reading.value)
    except (TypeError, ValueError):
        return "invalid_value"
    if not math.isfinite(value) or not 0.5 <= value <= 40.0:
        return "invalid_value"
    try:
        _aware_utc(reading.timestamp, "timestamp")
        if reading.available_at is not None:
            _aware_utc(reading.available_at, "available_at")
    except ValueError:
        return "invalid_timestamp"
    return None


def prepare_readings(
    raw_readings: Iterable[RawCgmReading],
    *,
    config: ContractConfig | None = None,
) -> PreparationResult:
    """Filter, normalize, deduplicate and sessionize CGM readings.

    Equivalent duplicates keep one stable row. Conflicting values for the same
    source/sensor/timestamp are all excluded: choosing one would be arbitrary.
    """

    cfg = config or ContractConfig()
    excluded: list[ExcludedReading] = []
    normalized: list[ContractReading] = []

    for raw in raw_readings:
        reason = exclusion_reason(raw)
        if reason is not None:
            excluded.append(ExcludedReading(raw.reading_id, reason))
            continue
        measured_at = _aware_utc(raw.timestamp, "timestamp")
        available_at = _aware_utc(
            raw.available_at if raw.available_at is not None else raw.timestamp,
            "available_at",
        )
        source = raw.source.strip().lower()
        normalized.append(
            ContractReading(
                reading_id=raw.reading_id,
                value=float(raw.value),
                timestamp=measured_at,
                available_at=available_at,
                source=source,
                source_family=_source_family(source),
                sensor_key=_sensor_key(raw.sensor_serial),
            )
        )

    normalized.sort(
        key=lambda r: (r.source, r.sensor_key, r.timestamp, str(r.reading_id))
    )

    deduplicated: list[ContractReading] = []
    duplicate_groups: list[DuplicateGroup] = []
    index = 0
    while index < len(normalized):
        first = normalized[index]
        key = (first.source, first.sensor_key, first.timestamp)
        end = index + 1
        while end < len(normalized):
            candidate = normalized[end]
            if (candidate.source, candidate.sensor_key, candidate.timestamp) != key:
                break
            end += 1
        group = normalized[index:end]
        if len(group) == 1:
            deduplicated.append(first)
        else:
            values = {round(item.value, 9) for item in group}
            ids = tuple(str(item.reading_id) for item in group)
            if len(values) == 1:
                kept = min(group, key=lambda item: str(item.reading_id))
                deduplicated.append(kept)
                for item in group:
                    if item is not kept:
                        excluded.append(
                            ExcludedReading(item.reading_id, "duplicate_exact")
                        )
                duplicate_groups.append(
                    DuplicateGroup(*key, ids, "duplicate_exact")
                )
            else:
                for item in group:
                    excluded.append(
                        ExcludedReading(item.reading_id, "duplicate_conflict")
                    )
                duplicate_groups.append(
                    DuplicateGroup(*key, ids, "duplicate_conflict")
                )
        index = end

    # A session boundary depends only on source, sensor identifier and the gap
    # from the previous reading. Its ID is anchored at the session start, so no
    # future session end or full-period coverage enters a feature at time t.
    deduplicated.sort(
        key=lambda r: (r.source, r.sensor_key, r.timestamp, str(r.reading_id))
    )
    sessionized: list[ContractReading] = []
    previous_by_sensor: dict[tuple[str, str], ContractReading] = {}
    current_session: dict[tuple[str, str], str] = {}
    for reading in deduplicated:
        key = (reading.source, reading.sensor_key)
        previous = previous_by_sensor.get(key)
        if previous is None or reading.timestamp - previous.timestamp > cfg.session_gap:
            current_session[key] = _session_id(
                reading.source, reading.sensor_key, reading.timestamp
            )
        sessionized_reading = replace(reading, session_id=current_session[key])
        sessionized.append(sessionized_reading)
        previous_by_sensor[key] = sessionized_reading

    sessionized.sort(key=lambda r: (r.timestamp, r.source, r.session_id, str(r.reading_id)))
    excluded.sort(key=lambda item: (item.reason, str(item.reading_id)))
    duplicate_groups.sort(key=lambda item: (item.timestamp, item.source, item.sensor_key))
    return PreparationResult(
        readings=tuple(sessionized),
        excluded=tuple(excluded),
        duplicate_groups=tuple(duplicate_groups),
    )


class CgmDataContract:
    """Indexed causal selector and +30 minute label constructor."""

    def __init__(
        self,
        raw_readings: Iterable[RawCgmReading],
        *,
        config: ContractConfig | None = None,
        decision_sink: DecisionSink | None = None,
    ) -> None:
        self.config = config or ContractConfig()
        self.preparation = prepare_readings(raw_readings, config=self.config)
        self.readings = self.preparation.readings
        self._timestamps = [reading.timestamp for reading in self.readings]
        self._by_session: dict[str, list[ContractReading]] = {}
        for reading in self.readings:
            self._by_session.setdefault(reading.session_id, []).append(reading)
        self._session_timestamps = {
            session_id: [reading.timestamp for reading in values]
            for session_id, values in self._by_session.items()
        }
        self._decision_sink = decision_sink

    def decision_times(self) -> tuple[datetime, ...]:
        """Times at which a newly available reading could trigger inference."""

        return tuple(
            sorted(
                {
                    max(reading.timestamp, reading.available_at)
                    for reading in self.readings
                }
            )
        )

    def select_source(self, at: datetime) -> SourceDecision:
        """Select a source using only information available at or before ``at``.

        A recent candidate is the newest available reading per sensor session.
        Concurrent sessions that disagree by more than 1.0 mmol/L cause an
        explicit abstention. Agreement permits a deterministic freshest-reading
        choice; no fixed source priority or future/full-period coverage is used.
        """

        decision_at = _aware_utc(at, "at")
        lower = decision_at - min(self.config.freshness, self.config.concurrent_window)
        start = bisect_left(self._timestamps, lower)
        end = bisect_right(self._timestamps, decision_at)
        latest_by_session: dict[str, ContractReading] = {}
        for reading in self.readings[start:end]:
            if reading.available_at > decision_at:
                continue
            previous = latest_by_session.get(reading.session_id)
            if previous is None or (
                reading.timestamp,
                reading.available_at,
                str(reading.reading_id),
            ) > (
                previous.timestamp,
                previous.available_at,
                str(previous.reading_id),
            ):
                latest_by_session[reading.session_id] = reading

        candidates = tuple(
            sorted(
                latest_by_session.values(),
                key=lambda item: (
                    item.timestamp,
                    item.available_at,
                    item.source,
                    item.session_id,
                    str(item.reading_id),
                ),
            )
        )
        if not candidates:
            return self._emit(
                SourceDecision(decision_at, None, "no_fresh_available_candidate")
            )
        if len(candidates) == 1:
            return self._emit(
                SourceDecision(decision_at, candidates[0], "single_causal_candidate", candidates)
            )

        values = [candidate.value for candidate in candidates]
        if max(values) - min(values) > self.config.conflict_delta_mmol:
            return self._emit(
                SourceDecision(
                    decision_at,
                    None,
                    "concurrent_sensor_conflict",
                    candidates,
                )
            )
        selected = max(
            candidates,
            key=lambda item: (
                item.timestamp,
                item.available_at,
                item.source,
                item.session_id,
                str(item.reading_id),
            ),
        )
        return self._emit(
            SourceDecision(
                decision_at,
                selected,
                "concurrent_sensors_agree_freshest_causal",
                candidates,
            )
        )

    def construct_label(self, decision: SourceDecision) -> LabelResult:
        """Construct direct ``CGM(t+30)`` without interpolation.

        The nearest observed reading within +/-2m30s is accepted only from the
        selected anchor's sensor session and only if every observed interval on
        the anchor-to-label path is within that source family's frozen cadence
        guard (Libre 16 minutes; strict default 10 minutes). Missing targets,
        source/session transitions and paths crossing larger gaps produce no label.
        """

        target_at = decision.at + self.config.label_horizon
        anchor = decision.selected
        if anchor is None:
            return LabelResult(decision.at, target_at, None, "source_abstained")

        session = self._by_session.get(anchor.session_id, [])
        timestamps = self._session_timestamps.get(anchor.session_id, [])
        left = bisect_left(timestamps, target_at - self.config.label_tolerance)
        right = bisect_right(timestamps, target_at + self.config.label_tolerance)
        candidates = [
            item
            for item in session[left:right]
            if item.timestamp > decision.at
        ]
        if not candidates:
            return LabelResult(decision.at, target_at, None, "missing_target_in_session")
        label = min(
            candidates,
            key=lambda item: (
                abs((item.timestamp - target_at).total_seconds()),
                item.timestamp,
                str(item.reading_id),
            ),
        )

        anchor_index = bisect_left(timestamps, anchor.timestamp)
        while (
            anchor_index < len(session)
            and session[anchor_index].timestamp == anchor.timestamp
            and session[anchor_index].reading_id != anchor.reading_id
        ):
            anchor_index += 1
        label_index = bisect_left(timestamps, label.timestamp)
        path = session[anchor_index : label_index + 1]
        if not path or path[0].reading_id != anchor.reading_id:
            return LabelResult(decision.at, target_at, None, "anchor_not_in_session")
        # Source-aware (v2): the whole path is within the anchor's session, so
        # every point shares the anchor's source_family -- one gap threshold applies.
        path_gap = self.config.path_gap_for(anchor.source_family)
        if any(
            right_item.timestamp - left_item.timestamp > path_gap
            for left_item, right_item in zip(path, path[1:])
        ):
            return LabelResult(decision.at, target_at, None, "label_path_crosses_gap")
        return LabelResult(decision.at, target_at, label, "observed_same_session")

    def _emit(self, decision: SourceDecision) -> SourceDecision:
        # Every source decision carries and emits its reason. The sink enables a
        # serving/audit caller to persist structured logs without coupling this
        # read-only library to a DB table.
        if logger.isEnabledFor(logging.INFO):
            logger.info(
                "cgm_contract.source_decision",
                extra={"cgm_contract": decision.to_log_dict()},
            )
        if self._decision_sink is not None:
            self._decision_sink(decision)
        return decision


def independent_window_count(
    decisions: Sequence[SourceDecision],
    *,
    stride: timedelta = timedelta(minutes=60),
) -> int:
    """Conservative deterministic count of non-overlapping decision windows."""

    count = 0
    next_allowed: datetime | None = None
    for decision in sorted(decisions, key=lambda item: item.at):
        if decision.selected is None:
            continue
        if next_allowed is None or decision.at >= next_allowed:
            count += 1
            next_allowed = decision.at + stride
    return count

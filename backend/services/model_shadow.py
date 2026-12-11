"""Pure shadow-observation and rollback-policy skeleton for future M4.

No scheduler, database table, endpoint or user-visible output is created here.
Callers may provide a sink later after explicit infrastructure approval.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
import math
from typing import Callable, Sequence

from services.model_service import PredictionResponse


SHADOW_SCHEMA_VERSION = "model-a-shadow-v1"
CONTRACT_ABSTAIN_REASONS = frozenset(
    {
        "no_fresh_available_candidate",
        "concurrent_sensor_conflict",
        "causal_history_unavailable",
        "required_cgm_lags_unavailable",
    }
)
NON_ATTEMPT_REASONS = frozenset(
    {
        "model_not_deployed",
        "shadow_rolled_back",
    }
)
# Model self-abstention (#17, owner decision (b'), 2026-10-26).
#
# "Prediction interval too wide" is an abstention of the MODEL itself, NOT a
# contract abstention: the input was eligible and the model chose not to answer.
# It therefore stays in the frozen M4 eligible-availability denominator
# (is_eligible_shadow_attempt and CONTRACT_ABSTAIN_REASONS are unchanged).
# Only the in-process operational auto-rollback in
# services/model_shadow_service.py counts it separately (it is not a runtime
# failure there; a separate abstain-rate cap keeps a broken model visible).
MODEL_SELF_ABSTAIN_REASONS = frozenset(
    {
        "prediction_interval_too_wide",
    }
)


def is_eligible_shadow_attempt(*, status: str, reason: str) -> bool:
    """Whether a row belongs in the frozen eligible-availability denominator."""

    normalized_reason = (reason or "").strip()
    if normalized_reason in CONTRACT_ABSTAIN_REASONS:
        return False
    if normalized_reason in NON_ATTEMPT_REASONS:
        return False
    return status in {"available", "ok", "unavailable"}


@dataclass(frozen=True)
class ShadowRecord:
    prediction_id: str
    user_scope_hash: str
    decision_at: datetime
    target_at: datetime
    status: str
    reason: str
    model_id: str | None
    contract_version: str
    prediction_mmol: float | None
    interval_low_mmol: float | None
    interval_high_mmol: float | None
    actual_mmol: float | None
    latency_ms: float

    def to_log_dict(self) -> dict:
        payload = asdict(self)
        payload["shadow_schema_version"] = SHADOW_SCHEMA_VERSION
        payload["decision_at"] = self.decision_at.isoformat()
        payload["target_at"] = self.target_at.isoformat()
        return payload


ShadowSink = Callable[[ShadowRecord], None]


def make_shadow_record(
    *,
    prediction_id: str,
    user_scope_hash: str,
    response: PredictionResponse,
    latency_ms: float,
    actual_mmol: float | None = None,
) -> ShadowRecord:
    if latency_ms < 0:
        raise ValueError("latency_ms cannot be negative")
    return ShadowRecord(
        prediction_id=prediction_id,
        user_scope_hash=user_scope_hash,
        decision_at=response.at,
        target_at=response.target_at,
        status=response.status,
        reason=response.reason,
        model_id=response.model_id,
        contract_version=response.contract_version,
        prediction_mmol=response.prediction_mmol,
        interval_low_mmol=response.interval_low_mmol,
        interval_high_mmol=response.interval_high_mmol,
        actual_mmol=actual_mmol,
        latency_ms=float(latency_ms),
    )


@dataclass(frozen=True)
class RollbackPolicy:
    minimum_eligible_availability_pct: float = 95.0
    maximum_p95_latency_ms: float = 250.0
    maximum_mae_degradation_pct: float = 0.0
    maximum_identity_or_causality_incidents: int = 0


def evaluate_rollback(
    records: Sequence[ShadowRecord],
    *,
    policy: RollbackPolicy,
    eligible_count: int,
    baseline_mae_mmol: float | None,
    identity_or_causality_incidents: int,
) -> dict:
    if eligible_count < 0 or identity_or_causality_incidents < 0:
        raise ValueError("counts cannot be negative")
    available = [item for item in records if item.status == "available"]
    latencies = sorted(item.latency_ms for item in records)
    p95_index = (
        max(0, min(len(latencies) - 1, math.ceil(0.95 * len(latencies)) - 1))
        if latencies
        else 0
    )
    p95_latency = latencies[p95_index] if latencies else None
    paired = [
        item
        for item in available
        if item.actual_mmol is not None and item.prediction_mmol is not None
    ]
    model_mae = (
        sum(abs(item.prediction_mmol - item.actual_mmol) for item in paired) / len(paired)
        if paired
        else None
    )
    degradation = (
        100.0 * (model_mae - baseline_mae_mmol) / baseline_mae_mmol
        if model_mae is not None and baseline_mae_mmol and baseline_mae_mmol > 0
        else None
    )
    availability = 100.0 * len(available) / eligible_count if eligible_count else None
    triggers = []
    if identity_or_causality_incidents > policy.maximum_identity_or_causality_incidents:
        triggers.append("identity_or_causality_incident")
    if availability is not None and availability < policy.minimum_eligible_availability_pct:
        triggers.append("eligible_availability_below_floor")
    if p95_latency is not None and p95_latency > policy.maximum_p95_latency_ms:
        triggers.append("p95_latency_above_limit")
    if degradation is not None and degradation > policy.maximum_mae_degradation_pct:
        triggers.append("prospective_mae_degradation")
    return {
        "rollback_required": bool(triggers),
        "triggers": triggers,
        "eligible_availability_pct": round(availability, 3) if availability is not None else None,
        "p95_latency_ms": round(p95_latency, 3) if p95_latency is not None else None,
        "prospective_model_mae_mmol": round(model_mae, 4) if model_mae is not None else None,
        "mae_degradation_pct": round(degradation, 3) if degradation is not None else None,
        "identity_or_causality_incidents": identity_or_causality_incidents,
    }

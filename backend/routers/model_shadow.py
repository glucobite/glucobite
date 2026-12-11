"""Model A SHADOW — INTERNÍ read-only status endpoint (jen pro provozovatele).

JEDINÝ endpoint celého shadow subsystému. Chráněný ``X-API-Key`` (STATUS_API_KEY)
STEJNĚ jako ``/api/health/ops`` a ``/status/last-meal`` (fail-closed: bez klíče /
při neshodě → 401). NEVRACÍ predikci do uživatelské appky — je to provozní kontrola
sběru predikce↔realita pro user_id=1. Žádný jiný endpoint neexistuje (guardrail:
serving_approved=false, žádné UI).
"""
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Header, HTTPException, Query
from sqlalchemy import select

from config import settings
from database import AsyncSessionLocal
from models.model_shadow_prediction import ModelAShadowPrediction
from services.model_shadow_service import SHADOW_NENASTAVEN_REASON, shadow_user_id
from utils.logging import get_logger

logger = get_logger(__name__)

# Bez /v1 prefixu (mount v main.py bez prefixu) → cesta je /api/model-shadow/...,
# stejně jako /api/health/ops.
router = APIRouter(prefix="/api/model-shadow", tags=["model-shadow"])

# Strop řádků v odpovědi (ať interní kontrola nevytáhne neomezeně velké okno).
_MAX_ROWS = 5000


@router.get(
    "/recent",
    summary="SHADOW predikce vs. realita (interní, chráněno API klíčem)",
    description=(
        "Posledních N dní shadow řádků pro user_id=1 + souhrn (count, "
        "availability %, průměrné |pred-actual| kde je actual). Read-only, "
        "interní. Chráněno X-API-Key (STATUS_API_KEY) — fail-closed 401. "
        "NEVRACÍ nic do uživatelské appky."
    ),
    responses={
        200: {"description": "Shadow řádky + souhrn"},
        401: {"description": "Chybějící/neplatný X-API-Key nebo STATUS_API_KEY nenastaven"},
    },
)
async def recent_shadow(
    days: int = Query(7, ge=1, le=90, description="Kolik dní zpět (1-90)."),
    x_api_key: str | None = Header(None, alias="X-API-Key"),
):
    # Fail-closed — stejný vzor jako /health/ops (konstantní čas porovnání).
    if not settings.status_api_key or not (
        x_api_key and secrets.compare_digest(x_api_key, settings.status_api_key)
    ):
        raise HTTPException(status_code=401, detail="invalid_api_key")

    since = datetime.now(timezone.utc) - timedelta(days=days)

    # ⭐ VV-S3 (29. 10. 2026): účet z konfigurace; nenastaveno ⇒ prázdno + proč (DK11).
    uid = shadow_user_id()
    if uid is None:
        return {
            "summary": {
                "count": 0, "ok_count": 0, "unavailable_count": 0,
                "availability_pct": None, "paired_count": 0,
                "mean_abs_error_mmol": None, "days": days,
                "reason": SHADOW_NENASTAVEN_REASON,
            },
            "rows": [],
        }

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(ModelAShadowPrediction)
            .where(
                ModelAShadowPrediction.user_id == uid,
                ModelAShadowPrediction.decision_at >= since,
            )
            .order_by(ModelAShadowPrediction.decision_at.desc())
            .limit(_MAX_ROWS)
        )
        rows = result.scalars().all()

    payload = [
        {
            "decision_at": r.decision_at.isoformat(),
            "target_at": r.target_at.isoformat(),
            "sensor_source": r.sensor_source,
            "status": r.status,
            "reason": r.reason,
            "predicted_value": r.predicted_value,
            "interval_low": r.interval_low,
            "interval_high": r.interval_high,
            "actual_cgm": r.actual_cgm,
            "actual_filled_at": r.actual_filled_at.isoformat() if r.actual_filled_at else None,
            "latency_ms": r.latency_ms,
            "model_id": r.model_id,
            "contract_version": r.contract_version,
        }
        for r in rows
    ]

    total = len(rows)
    ok_count = sum(1 for r in rows if r.status == "ok")
    abs_errors = [
        abs(r.predicted_value - r.actual_cgm)
        for r in rows
        if r.status == "ok" and r.predicted_value is not None and r.actual_cgm is not None
    ]
    summary = {
        "count": total,
        "ok_count": ok_count,
        "unavailable_count": total - ok_count,
        "availability_pct": round(100.0 * ok_count / total, 2) if total else None,
        "paired_count": len(abs_errors),
        "mean_abs_error_mmol": round(sum(abs_errors) / len(abs_errors), 3) if abs_errors else None,
        "days": days,
    }

    return {"summary": summary, "rows": payload}

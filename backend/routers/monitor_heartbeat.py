"""``POST /api/v1/monitor-heartbeat`` — provozní tep telefonu.

Zavírá ``TODO(O-04, backend)`` z ``mobile/lib/core/services/background_cgm_service.dart``:
mobil ví, jestli mu běží sledování na pozadí a jestli má oprávnění — jen to
dosud **neměl komu říct**.

⛔ ŽÁDNÁ ZDRAVOTNÍ DATA. Kontrakt (``schemas/monitor_heartbeat``) je
``extra="forbid"`` a neobsahuje jediné desetinné pole.

⚠️ **Odpověď nese ``next_after_seconds``** — dolní mez, jak často má telefon
tepat. Je to jediná páka, jak frekvenci (a tedy spotřebu rádia) změnit BEZ
nového APK.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from routers.auth import get_current_user
from schemas.monitor_heartbeat import MonitorHeartbeatAck, MonitorHeartbeatIn
from services.monitor_heartbeat_service import record_heartbeat

router = APIRouter(prefix="/monitor-heartbeat", tags=["monitor-heartbeat"])


@router.post(
    "",
    response_model=MonitorHeartbeatAck,
    status_code=status.HTTP_200_OK,
    summary="Provozní tep sledování na pozadí (bez zdravotních dat)",
)
async def post_heartbeat(
    payload: MonitorHeartbeatIn,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MonitorHeartbeatAck:
    row = await record_heartbeat(db, current_user.id, payload)
    return MonitorHeartbeatAck(
        received_at=row.received_at or datetime.now(timezone.utc),
        next_after_seconds=int(
            getattr(settings, "patient_ops_heartbeat_interval_sec", 1800)
        ),
    )


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................

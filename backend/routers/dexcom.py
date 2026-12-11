"""
Dexcom Share API endpointy.

POST   /api/v1/dexcom/connect    — uloží Fernet-šifrované Dexcom Share creds (z mobilu)
DELETE /api/v1/dexcom/disconnect — odpojí (deaktivuje + smaže creds)
GET    /api/v1/dexcom/status     — stav připojení (nevyžaduje šifrovací klíč)

Creds posílá MOBIL po přihlášení k Dexcomu → rozjede serverovou (záložní) 24/7
cestu sběru vedle telefonní real-time cesty. Heslo se NIKDY neloguje.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from models.consent_purpose import ConsentPurpose
from utils.consent_gate import require_consent
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from models.dexcom_connection import DexcomConnection
from routers.auth import get_current_user
from schemas.dexcom import (
    DexcomConnectRequest,
    DexcomConnectResponse,
    DexcomStatusResponse,
)
from services.dexcom_share_service import DexcomShareService

# 🔴 AUD-07/2 (14. 9. 2026): souhlas se ZPRACOVANIM dat z tohoto zdroje.
#
# ⚠️ NEBLOKUJE, dokud `CONSENT_ENFORCED=False` (utils/consent_gate.py:49) —
# tohle je PRIPRAVA, ⛔ ne zapnuti. Zamek se zapina jednim registrem, az bude
# vynuceni hotove VSUDE.
#
# ⛔ ZAMERNE NENI na:
#   * `disconnect` / `DELETE` — *cestu VEN nikdy nezamykej.* Kdo odvolal
#     souhlas, se musi umet odpojit; jinak ho odvolani uvezni.
#   * `status` / `GET` cteni — clovek musi videt, v jakem stavu je, aby se
#     mohl rozhodnout.
#   * cokoli na ALARMOVE ceste glykemie — viz
#     `tests/test_alarmova_cesta_neni_za_zamkem_2026_09_14.py`.
_CONSENT_GATE = Depends(require_consent(ConsentPurpose.THIRD_PARTY_INTEGRATIONS.value))


router = APIRouter(prefix="/dexcom", tags=["dexcom"])


def _get_encryption_key() -> str:
    # Genericky app-wide klic (fallback na legacy garmin) → uzivatel nemusi
    # pridavat NIC noveho do .env (Dexcom LOGIN chodi z appky; tohle je jen
    # sifrovaci klic, kterym server zamyka ulozene creds v DB).
    key = settings.cred_encryption_key
    if not key:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Dexcom encryption key not configured",
        )
    return key


def _service(
    db: AsyncSession = Depends(get_db),
    key: str = Depends(_get_encryption_key),
) -> DexcomShareService:
    return DexcomShareService(db, key)


@router.post(
    "/connect",
    response_model=DexcomConnectResponse,
    summary="Connect Dexcom Share account",
    description=(
        "Uloží Dexcom Share přihlašovací údaje (Fernet-šifrované). Ověří je "
        "testovacím fetchem. Heslo se NIKDY neloguje ani neukládá v plaintextu."
    ),
    dependencies=[_CONSENT_GATE],
)
async def connect(
    data: DexcomConnectRequest,
    current_user=Depends(get_current_user),
    service: DexcomShareService = Depends(_service),
) -> DexcomConnectResponse:
    try:
        await service.connect(current_user.id, data.username, data.password, data.region)
        return DexcomConnectResponse(connected=True, message="Dexcom Share připojen")
    except ValueError as e:
        if "BAD_CREDENTIALS" in str(e):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="BAD_CREDENTIALS"
            )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="DEXCOM_UNAVAILABLE"
        )


@router.delete(
    "/disconnect",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Disconnect Dexcom Share account",
)
async def disconnect(
    current_user=Depends(get_current_user),
    service: DexcomShareService = Depends(_service),
):
    await service.disconnect(current_user.id)
    return None


@router.get(
    "/status",
    response_model=DexcomStatusResponse,
    summary="Dexcom Share connection status",
)
async def get_status(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DexcomStatusResponse:
    # Nevyžaduje šifrovací klíč (nic nedešifruje) → funguje i když klíč chybí.
    res = await db.execute(
        select(DexcomConnection).where(DexcomConnection.user_id == current_user.id)
    )
    conn = res.scalar_one_or_none()
    if not conn or not conn.is_active:
        return DexcomStatusResponse(connected=False)
    return DexcomStatusResponse(
        connected=True,
        region=conn.region,
        last_sync=conn.last_sync_at.isoformat() if conn.last_sync_at else None,
    )

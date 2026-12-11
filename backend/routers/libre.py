"""
LibreLinkUp (LLU) API endpointy (mirror routers/dexcom.py).

POST   /api/v1/libre/connect    — uloží Fernet-šifrované LLU creds (z mobilu / seedu)
DELETE /api/v1/libre/disconnect — odpojí (deaktivuje + smaže creds)
GET    /api/v1/libre/status     — stav připojení + sensor info + stav výběru člověka (nevyžaduje šifrovací klíč)

Creds posílá MOBIL po přihlášení k LibreLinkUp → rozjede serverový (24/7 redundantní)
sběr Libre vedle telefonní cesty. Heslo se NIKDY neloguje.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from models.consent_purpose import ConsentPurpose
from utils.consent_gate import require_consent
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from models.libre_connection import LibreConnection
from routers.auth import get_current_user
from schemas.libre import (
    LibreConnectRequest,
    LibreConnectResponse,
    LibreStatusResponse,
)
from services.libre_link_up_poller import (
    LLU_MULTIPLE_PATIENTS,
    LibreLinkUpPoller,
    LluPatientChoiceError,
    status_patient_fields,
)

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


router = APIRouter(prefix="/libre", tags=["libre"])


def _get_encryption_key() -> str:
    # Generický app-wide klíč (fallback na legacy garmin) → uživatel nemusí
    # přidávat NIC nového do .env (LLU LOGIN chodí z appky; tohle je jen
    # šifrovací klíč, kterým server zamyká uložené creds v DB).
    key = settings.cred_encryption_key
    if not key:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Libre encryption key not configured",
        )
    return key


def _service(
    db: AsyncSession = Depends(get_db),
    key: str = Depends(_get_encryption_key),
) -> LibreLinkUpPoller:
    return LibreLinkUpPoller(db, key)


@router.post(
    "/connect",
    response_model=LibreConnectResponse,
    summary="Connect LibreLinkUp account",
    description=(
        "Uloží LibreLinkUp přihlašovací údaje (Fernet-šifrované). Ověří je "
        "testovacím loginem. Heslo se NIKDY neloguje ani neukládá v plaintextu."
    ),
    dependencies=[_CONSENT_GATE],
)
async def connect(
    data: LibreConnectRequest,
    current_user=Depends(get_current_user),
    service: LibreLinkUpPoller = Depends(_service),
) -> LibreConnectResponse:
    try:
        await service.connect(
            current_user.id, data.email, data.password, data.region,
            patient_id=data.patient_id,
        )
        return LibreConnectResponse(connected=True, message="LibreLinkUp připojen")
    except LluPatientChoiceError as e:
        # INT01 / Q16 B: kontrakt pro mobil (V1-B) — viz záznam V1-G1.
        # Detail je dict s klíčem `error` ⇒ handler v main.py ho ROZBALÍ do těla:
        #   {"error": "...", "message": "...", "patients": [...], "status_code": N}
        if e.code == LLU_MULTIPLE_PATIENTS:
            code = status.HTTP_409_CONFLICT
            message = (
                "Tento LibreLinkUp účet sleduje víc lidí. Vyberte, koho má "
                "GlucoBite sledovat — jeden LLU účet = jeden člověk."
            )
        else:
            code = status.HTTP_422_UNPROCESSABLE_ENTITY
            message = "Zvolený člověk v tomto LibreLinkUp účtu není."
        raise HTTPException(status_code=code, detail={
            "error": e.code,
            "message": message,
            "patients": e.patients,
        })
    except ValueError as e:
        if "BAD_CREDENTIALS" in str(e):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="BAD_CREDENTIALS"
            )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="LIBRE_UNAVAILABLE"
        )


@router.delete(
    "/disconnect",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Disconnect LibreLinkUp account",
)
async def disconnect(
    current_user=Depends(get_current_user),
    service: LibreLinkUpPoller = Depends(_service),
):
    await service.disconnect(current_user.id)
    return None


@router.get(
    "/status",
    response_model=LibreStatusResponse,
    summary="LibreLinkUp connection status",
)
async def get_status(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LibreStatusResponse:
    # Nevyžaduje šifrovací klíč (nic nedešifruje) → funguje i když klíč chybí.
    res = await db.execute(
        select(LibreConnection).where(LibreConnection.user_id == current_user.id)
    )
    conn = res.scalar_one_or_none()
    if not conn or not conn.is_active:
        return LibreStatusResponse(connected=False)
    return LibreStatusResponse(
        connected=True,
        region=conn.region,
        last_sync=conn.last_sync_at.isoformat() if conn.last_sync_at else None,
        sensor_serial=conn.sensor_serial,
        sensor_activated_at=(
            conn.sensor_activated_at.isoformat() if conn.sensor_activated_at else None
        ),
        sensor_expires_at=(
            conn.sensor_expires_at.isoformat() if conn.sensor_expires_at else None
        ),
        # INT01 / Q16 B: „zmizí-li ze seznamu ⇒ … appka to řekne"
        **status_patient_fields(current_user.id, conn.patient_id),
    )

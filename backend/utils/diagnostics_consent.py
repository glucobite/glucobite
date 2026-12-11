"""Consent gate pro diagnostickou telemetrii — účel ``analytics_diagnostics``.

⚠️ ZÁMĚRNĚ **NENÍ** to ``utils.consent_gate.require_consent``. Ten je vázaný na
config flag ``consent_enforced`` a dokud je vypnutý (default), **vždy projde**.
To je správně pro ingest klinických dat, která appka potřebuje k provozu — a
špatně pro nepovinný sběr diagnostiky, který je čistě opt-in.

TENHLE gate je **fail-closed a bezpodmínečný**:

  * souhlas ``analytics_diagnostics`` udělen  → projde,
  * odvolán / nikdy neudělen / stav nezjistitelný (chyba DB) → **403**
    ``consent_required:analytics_diagnostics`` a NIC se neuloží.

Nezávisí to na ``consent_enforced`` — sběr diagnostiky se nesmí rozjet jen
proto, že globální vynucování souhlasů ještě není zapnuté.

Účel samotný (řádek v ``ConsentPurpose`` + právní text + mobilní UI) dodává
JINÁ změna; tenhle modul se na něj jen napojuje. Proto se hodnota bere přes
``getattr`` s literálovým fallbackem — než účel doputuje do enumu, gate funguje
dál a chová se fail-closed (nikdo souhlas nemá → nikdo nic neuloží), místo aby
shodil start aplikace ``ValueError``em z ``require_consent``.
"""
from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.consent_purpose import ConsentPurpose
from routers.auth import get_current_user
from services.consent_service import ConsentService
from utils.logging import get_logger

logger = get_logger(__name__)

# Klíč účelu — přesně tak, jak ho zavádí consent změna.
ANALYTICS_DIAGNOSTICS = getattr(
    ConsentPurpose, "ANALYTICS_DIAGNOSTICS", None
)
ANALYTICS_DIAGNOSTICS_PURPOSE: str = (
    ANALYTICS_DIAGNOSTICS.value
    if ANALYTICS_DIAGNOSTICS is not None
    else "analytics_diagnostics"
)


async def has_diagnostics_consent(db: AsyncSession, user_id: int) -> bool:
    """True JEN když má uživatel ``granted`` souhlas ``analytics_diagnostics``.

    Jakákoli chyba (výpadek DB, chybějící tabulka) → ``False`` (fail-closed).
    """
    try:
        return await ConsentService(db).has_consent(
            user_id, ANALYTICS_DIAGNOSTICS_PURPOSE
        )
    except Exception as exc:
        logger.warning(
            "diagnostics_consent.check_failed",
            user_id=user_id,
            error=type(exc).__name__,
        )
        return False


async def require_diagnostics_consent(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """FastAPI dependency — 403, dokud není ``analytics_diagnostics`` udělen."""
    if await has_diagnostics_consent(db, current_user.id):
        return
    logger.info(
        "diagnostics_consent.denied",
        user_id=getattr(current_user, "id", None),
    )
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"consent_required:{ANALYTICS_DIAGNOSTICS_PURPOSE}",
    )

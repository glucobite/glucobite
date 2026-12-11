"""F9: brána souhlasu ``data_donation`` — fail-closed, NEZÁVISLÁ na ``consent_enforced``.

⛔ ``utils.consent_gate.require_consent`` se tu NEPOUŽÍVÁ: při
``consent_enforced=False`` je no-op. Vzor: ``utils/diagnostics_consent``.
⭐ ``ConsentService.has_consent`` zahrnuje i zastavení po lhůtě (re-consent C3).
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from models.consent_purpose import ConsentPurpose
from services.consent_service import ConsentService
from utils.logging import get_logger

logger = get_logger(__name__)

DATA_DONATION_PURPOSE: str = ConsentPurpose.DATA_DONATION.value
#: ⭐ F9-M (25. 10. 2026): ZVLÁŠTNÍ výslovný souhlas pro kategorii ``cycle``.
DATA_DONATION_CYCLE_PURPOSE: str = ConsentPurpose.DATA_DONATION_CYCLE.value


async def ma_souhlas_darovani(db: AsyncSession, user_id: int) -> bool:
    """True JEN při ``granted`` souhlasu. Chyba (DB…) ⇒ False (fail-closed)."""
    try:
        return bool(await ConsentService(db).has_consent(user_id, DATA_DONATION_PURPOSE))
    except Exception as exc:  # noqa: BLE001
        logger.warning("donation_consent.check_failed", user_id=user_id,
                       error=type(exc).__name__)
        return False


async def ma_souhlas_cyklu(db: AsyncSession, user_id: int) -> bool:
    """F9-M: ``data_donation_cycle`` — True JEN při ``granted``. Chyba ⇒ False
    (fail-closed, ⛔ závislé na ``consent_enforced``) ⇒ cyklus do balíčku nejde."""
    try:
        return bool(await ConsentService(db).has_consent(user_id, DATA_DONATION_CYCLE_PURPOSE))
    except Exception as exc:  # noqa: BLE001
        logger.warning("donation_cycle_consent.check_failed", user_id=user_id,
                       error=type(exc).__name__)
        return False

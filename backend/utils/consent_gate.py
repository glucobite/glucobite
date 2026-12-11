"""require_consent(purpose) — FastAPI dependency factory pro consent-gating (D-01).

Tato dependency je MECHANISMUS, kterým lze endpoint podmínit uděleným souhlasem —
ale ve výchozím stavu NEBLOKUJE.

Režim řídí config flag `consent_enforced` (env CONSENT_ENFORCED, default False):
  * consent_enforced=False (DEFAULT) → dependency VŽDY projde (jen debug log
    'consent.check_skipped'). NIC se neblokuje → NULOVÁ změna chování.
  * consent_enforced=True            → 403, pokud current_user nemá 'granted'
    souhlas pro daný účel (ConsentService.has_consent).

Zapojení: přidej na route přes `dependencies=[Depends(require_consent(...))]`.
Dokud je enforced=False, je to no-op. Plné vynucení + mobilní consent UI přijdou
později; ingestion cesty (app-events), outcome monitory a labs processing budou
používat své účely (care_analytics / model_training / labs_docs_processing).
"""
from enum import Enum

from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from models.consent_purpose import is_valid_purpose
from routers.auth import get_current_user
from services.consent_service import ConsentService
from utils.logging import get_logger

logger = get_logger(__name__)


def require_consent(purpose):
    """Vrátí FastAPI dependency, která — JEN když consent_enforced=True — vyžaduje
    'granted' souhlas `purpose` pro current_usera, jinak vrátí 403.

    `purpose` smí být ConsentPurpose člen i plain string; normalizuje se na string
    hodnotu. Validuje se HNED při definici route → fail-fast při startu na překlep.
    """
    purpose_value = purpose.value if isinstance(purpose, Enum) else str(purpose)
    if not is_valid_purpose(purpose_value):
        raise ValueError(f"require_consent: neznámý účel '{purpose_value}'")

    async def _dependency(
        current_user=Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> None:
        # NON-ENFORCING default: nic neblokuj, jen (volitelně) zaloguj skip.
        # Záměrně jen debug log (NE zápis do DB), aby se hot-path ingestion
        # nezpomalila ani nezměnila při enforced=False.
        if not settings.consent_enforced:
            logger.debug(
                "consent.check_skipped",
                purpose=purpose_value,
                user_id=getattr(current_user, "id", None),
            )
            return

        service = ConsentService(db)
        if not await service.has_consent(current_user.id, purpose_value):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"consent_required:{purpose_value}",
            )
        return

    return _dependency

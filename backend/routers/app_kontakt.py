"""⭐ U14 / E6 A (rozhodnutí majitele 18. 10. 2026, zkušebna U11-B / B17):
kontakt pro Nastavení → Kontakt v mobilu ze KONFIGURACE SERVERU.

Dřív měla appka v `settings_page.dart` natvrdo osobní e-mail majitele —
u „GlucoBite Open" (každý svůj server) by vedl ke špatnému člověku.

    GET /api/v1/app/kontakt  →  {"email": str | null}

* Hodnota z ``settings.support_contact_email`` (env ``SUPPORT_CONTACT_EMAIL``);
  ⭐ VV-S1 (28. 10. 2026): default prázdný (⛔ žádná adresa majitele v kódu).
* Prázdná / jen mezery ⇒ ``{"email": null, "reason": "not_configured",
  "message": "Správce serveru nenastavil kontakt."}`` (DK11: appka řekne,
  že kontakt na tomhle serveru není nastavený — ⛔ nevymýšlí si žádný).
  ``reason`` / ``message`` jsou aditivní (starší appka je ignoruje).
* Auth jako ostatní uživatelské endpointy (``get_current_user``), ⛔ bez
  zámku souhlasu (kontakt nesmí zmizet kvůli odvolanému souhlasu).
* ⛔ E-mail se nikde neloguje.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from config import settings
from routers.auth import get_current_user

router = APIRouter(prefix="/app", tags=["app"])


#: DK11: proč kontakt chybí (stabilní kód + věta pro člověka).
DUVOD_NENASTAVENO = "not_configured"
ZPRAVA_NENASTAVENO = "Správce serveru nenastavil kontakt."


class KontaktResponse(BaseModel):
    email: Optional[str] = None
    reason: Optional[str] = None
    message: Optional[str] = None


def kontakt_z_konfigurace() -> Optional[str]:
    """Kontaktní e-mail z konfigurace, nebo ``None``, když není nastavený."""
    hodnota = (settings.support_contact_email or "").strip()
    return hodnota or None


@router.get("/kontakt", response_model=KontaktResponse,
            summary="U14 / E6: kontakt pro Nastavení → Kontakt (z konfigurace serveru)")
async def app_kontakt(_user=Depends(get_current_user)) -> KontaktResponse:
    email = kontakt_z_konfigurace()
    if email is None:
        return KontaktResponse(
            email=None, reason=DUVOD_NENASTAVENO, message=ZPRAVA_NENASTAVENO,
        )
    return KontaktResponse(email=email)

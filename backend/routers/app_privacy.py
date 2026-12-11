"""Zásady ochrany osobních údajů pro appku — ze SERVERU (majitel 17. 11. 2026).

    GET /api/v1/app/privacy?lang=cs|en|sk   (chybí / neznámý jazyk ⇒ cs)
    → {"version": "1.0.1", "lang": "cs", "updated": "2026-11-19",
       "title": str, "sections": [{"heading": str, "body": str}],
       "controller_name": str | null, "controller_email": str | null}

* ⛔ BEZ přihlášení — zásady musí jít přečíst ještě před registrací /
  přihlášením (stejně jako ``/version-info``).
* ⛔ Žádný dotaz do DB; texty z ``contracts/privacy/texts/*.json``
  (``services/privacy_policy.py``).
* Správce = provozovatel serveru: ``DONATION_CONTROLLER_NAME`` /
  ``DONATION_CONTROLLER_EMAIL`` (nenastaveno ⇒ ``null``, appka oddíl se
  správcem jen vynechá; pokrývá to věta v 1. oddílu zásad „… pokud je
  provozovatel … vyplnil“ — DK11, V-6).
* Nejde načíst ani česká verze ⇒ 503 ``{"reason": "privacy_unavailable",
  "message": …}`` (⛔ nikdy 500).
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from services import privacy_policy

router = APIRouter(prefix="/app", tags=["app"])

ZPRAVA_NEDOSTUPNE = "Zásady ochrany osobních údajů se teď nepodařilo načíst. Zkuste to později."


class PrivacySectionOut(BaseModel):
    heading: str
    body: str


class PrivacyPolicyOut(BaseModel):
    version: str
    lang: str
    updated: str
    title: str
    sections: list[PrivacySectionOut]
    controller_name: Optional[str] = None
    controller_email: Optional[str] = None


@router.get(
    "/privacy",
    response_model=PrivacyPolicyOut,
    summary="Zásady ochrany osobních údajů (texty ze serveru, bez přihlášení)",
    responses={503: {"description": "Texty zásad se nepodařilo načíst"}},
)
async def app_privacy(
    lang: Optional[str] = Query(default=None, max_length=16,
                                description="cs | en | sk (jiný / chybí ⇒ cs)"),
):
    data = privacy_policy.zasady(lang)
    if data is None:
        return JSONResponse(
            status_code=503,
            content={"reason": privacy_policy.R_PRIVACY_UNAVAILABLE,
                     "message": ZPRAVA_NEDOSTUPNE},
        )
    return PrivacyPolicyOut(**data)

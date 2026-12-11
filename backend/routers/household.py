"""⭐ VV-R1 B (28. 10. 2026) — pozvánky „člen domácnosti" (jen správce).

Majitel 28. 10. 2026 doslova: *„ohledne registrace a domacnosti -> prosim B -> jednoznacne“*.

    POST   /api/v1/household/invites        → 201 {id, code, invite_link, note, expires_at, created_at}
    GET    /api/v1/household/invites        → 200 [{id, note, status, …}]  (⛔ bez kódů)
    DELETE /api/v1/household/invites/{id}   → 204 (použitá ⇒ 409)

Kód + odkaz se vrací JEDINKRÁT (v DB jen otisk). Pozvaný se registruje přes
``POST /api/v1/auth/register`` s ``invite_code``. ⛔ Kód se nikde neloguje.
⛔ Bez zámku souhlasu (správa účtů nesouvisí se zpracováním zdravotních dat).
Návrh: ``docs/NAVRH-VV-R1-REGISTRACE-DOMACNOST-2026-10-28.md``.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from models.household_invite import HouseholdInvite
from routers.auth import require_admin
from services import household_invite_service as hi
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/household", tags=["household"])


class HouseholdInviteCreateRequest(BaseModel):
    note: Optional[str] = Field(default=None, max_length=120)


class HouseholdInviteCreateResponse(BaseModel):
    id: int
    code: str
    invite_link: str
    note: Optional[str] = None
    expires_at: str
    created_at: Optional[str] = None


class HouseholdInviteItem(BaseModel):
    id: int
    note: Optional[str] = None
    status: str  # active | used | expired | revoked
    expires_at: str
    created_at: Optional[str] = None
    used_at: Optional[str] = None
    revoked_at: Optional[str] = None


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


@router.post(
    "/invites",
    status_code=status.HTTP_201_CREATED,
    response_model=HouseholdInviteCreateResponse,
    summary="VV-R1 B: vytvoř pozvánku člena domácnosti (jen správce)",
    responses={
        403: {"description": "Není správce"},
        409: {"description": "Příliš mnoho aktivních pozvánek"},
    },
)
async def create_household_invite(
    body: HouseholdInviteCreateRequest,
    admin=Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> HouseholdInviteCreateResponse:
    if await hi.pocet_aktivnich(db, admin.id) >= hi.MAX_AKTIVNICH_NA_SPRAVCE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Máš {hi.MAX_AKTIVNICH_NA_SPRAVCE} aktivních pozvánek — "
                "nejdřív nějakou zruš nebo počkej, až vyprší."
            ),
        )
    row, kod = await hi.vytvor_pozvanku(db, spravce_id=admin.id, note=body.note)
    await db.commit()
    logger.info("household.invite_created", invite_id=row.id, admin_id=admin.id)
    return HouseholdInviteCreateResponse(
        id=row.id,
        code=kod,
        invite_link=hi.odkaz_pozvanky(kod, settings.public_base_url),
        note=row.note,
        expires_at=_iso(row.expires_at),
        created_at=_iso(row.created_at),
    )


@router.get(
    "/invites",
    response_model=list[HouseholdInviteItem],
    summary="VV-R1 B: seznam pozvánek domácnosti (jen správce, bez kódů)",
    responses={403: {"description": "Není správce"}},
)
async def list_household_invites(
    _admin=Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[HouseholdInviteItem]:
    ted = datetime.now(timezone.utc)
    return [
        HouseholdInviteItem(
            id=r.id,
            note=r.note,
            status=hi.stav_pozvanky(r, ted),
            expires_at=_iso(r.expires_at),
            created_at=_iso(r.created_at),
            used_at=_iso(r.used_at),
            revoked_at=_iso(r.revoked_at),
        )
        for r in await hi.seznam(db)
    ]


@router.delete(
    "/invites/{invite_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="VV-R1 B: zruš pozvánku domácnosti (jen správce)",
    responses={
        403: {"description": "Není správce"},
        404: {"description": "Pozvánka neexistuje"},
        409: {"description": "Pozvánka už byla použita"},
    },
)
async def revoke_household_invite(
    invite_id: int,
    admin=Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> Response:
    row = await db.get(HouseholdInvite, invite_id, with_for_update=True)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pozvánka neexistuje.")
    # ⭐ R2-5: použitá = i ta, jejíž člen mezitím smazal účet (used_at zůstává)
    if row.used_by_user_id is not None or row.used_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Pozvánka už byla použita — účet člena se ruší jinde.",
        )
    if row.revoked_at is None:  # už zrušená ⇒ idempotentně 204
        row.revoked_at = datetime.now(timezone.utc)
        row.revoked_by = admin.id
        await db.commit()
        logger.info("household.invite_revoked", invite_id=row.id, admin_id=admin.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

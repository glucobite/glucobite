"""📣 P3 (RUN9b, 10. 11. 2026): ``GET /api/v1/app/server-update`` — vyšla nová verze serveru?

Appka (proužek „vyšla nová verze serveru") se o nové verzi dozví **jen od
vlastního serveru** — ⛔ sama na GitHub nechodí. Server ji zjistí z veřejného
seznamu vydání (``services/update_check_service.py``, nejvýš 1× za 24 h,
vypnutí ``UPDATE_CHECK_ENABLED=false``).

🔒 Jen za přihlášením (``get_current_user``): „tenhle server je zastaralý" je
informace pro útočníka, proto ⛔ ve veřejném ``/version-info``. Pro všechny
přihlášené stejné, žádný dotaz do DB kromě ověření přihlášení.
"""
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from routers.auth import get_current_user
from services import update_check_service

router = APIRouter(prefix="/app", tags=["app"])


class ServerUpdateResponse(BaseModel):
    enabled: bool
    status: str
    latest_release: Optional[str] = None
    release_url: Optional[str] = None
    newer_available: Optional[bool] = None


@router.get("/server-update", response_model=ServerUpdateResponse,
            summary="P3: vyšla nová verze serveru (z veřejného seznamu vydání)")
async def server_update(_user=Depends(get_current_user)) -> ServerUpdateResponse:
    s = update_check_service.get_state()
    return ServerUpdateResponse(
        enabled=s["enabled"],
        status=s["status"],
        latest_release=s["latest_release"],
        release_url=s["release_url"],
        newer_available=s["newer_available"],
    )

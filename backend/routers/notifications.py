"""N5: Notification logging — zápis vyvolaných notifikací + výpis.

POST /api/v1/notifications/log      → zaloguj notifikaci (z mobilu)
GET  /api/v1/notifications/log      → poslední notifikace (pro vyhodnocení)
GET  /api/v1/notifications/history  → stránkovaná historie VČETNĚ textu (0063)

2026-08 („UKLÁDÁME VŠE", migrace 0063): kromě typovaných metrik se archivuje
i celý TEXT notifikace — titulek + tělo, kanál, id z lokální historie mobilu,
příznak akční notifikace a idempotency key. Vše VOLITELNÉ → starý mobil, který
posílá jen původní pole, funguje beze změny.

⚠️ Šifrování (D-02): `title`/`body` jdou do DB Fernetem zašifrované
(utils.field_crypto), `extra` zůstává plaintext JSONB (musí být queryovatelné
pro model). Detailní zdůvodnění je v docstringu models/notification_log.py.
"""
from datetime import datetime, timezone
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

# NaN/Infinity guard (2026-08-28) — viz schemas/base.py
from schemas.base import FiniteFloatModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.notification_log import NotificationLog
from routers.auth import get_current_user
from utils.field_crypto import FieldCryptoError, decrypt_str, encrypt_str
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/notifications", tags=["notifications"])

# Strop délky textu (mobil sám ořezává na 1000 znaků, tohle je pojistka proti
# tomu, aby se do logu dal nacpat neomezený blob).
MAX_TEXT_CHARS = 2000


class NotificationLogIn(FiniteFloatModel):
    type: str
    fired_at: Optional[str] = None
    cgm_value: Optional[float] = None
    trend: Optional[float] = None
    predicted_value: Optional[float] = None
    threshold: Optional[float] = None
    extra: Optional[dict[str, Any]] = None
    # ── 0063: plný text + provozní metadata (VŠE volitelné) ─────────────────
    title: Optional[str] = Field(default=None, max_length=4000)
    body: Optional[str] = Field(default=None, max_length=8000)
    channel_id: Optional[str] = Field(default=None, max_length=60)
    client_notification_id: Optional[str] = Field(default=None, max_length=64)
    is_actionable: Optional[bool] = None
    idempotency_key: Optional[str] = Field(default=None, max_length=64)


class NotificationLogOut(BaseModel):
    id: int
    type: str
    fired_at: str
    cgm_value: Optional[float] = None
    trend: Optional[float] = None
    predicted_value: Optional[float] = None
    threshold: Optional[float] = None
    outcome: Optional[str] = None


class NotificationHistoryItem(NotificationLogOut):
    """0063: položka historie — jako /log, navíc dešifrovaný text + metadata."""

    title: Optional[str] = None
    body: Optional[str] = None
    channel_id: Optional[str] = None
    client_notification_id: Optional[str] = None
    is_actionable: Optional[bool] = None
    extra: Optional[dict[str, Any]] = None
    evaluated_at: Optional[str] = None
    created_at: Optional[str] = None


class NotificationHistoryPage(BaseModel):
    items: List[NotificationHistoryItem]
    total: int
    limit: int
    offset: int
    has_more: bool


def _clip(value: Optional[str]) -> Optional[str]:
    """Ořízne text na MAX_TEXT_CHARS; prázdný/whitespace → None."""
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    return value[:MAX_TEXT_CHARS]


def _encrypt_text(value: Optional[str]) -> Optional[str]:
    """Fernet-zašifruj text notifikace. FAIL-SOFT: když klíč chybí / šifrování
    selže, vrátíme None a řádek se uloží BEZ textu.

    Proč fail-soft a ne fail-fast jako jinde v D-02: `notification_log` je
    záznam o tom, ŽE se spustil alarm — to je klinicky cennější než jeho text.
    Shodit celý zápis kvůli chybějícímu DATA_ENCRYPTION_KEY by znamenalo
    ztratit i typované metriky. Text raději zahodíme (nikdy ho neuložíme
    v plaintextu) a chybu nahlásíme do logu.
    """
    if value is None:
        return None
    try:
        return encrypt_str(value)
    except (FieldCryptoError, ValueError, TypeError) as exc:
        logger.error("notifications.text_encrypt_failed", error=type(exc).__name__)
        return None


@router.post("/log", status_code=201, summary="N5: zaloguj vyvolanou notifikaci")
async def log_notification(
    body: NotificationLogIn,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    fired = datetime.now(timezone.utc)
    if body.fired_at:
        try:
            fired = datetime.fromisoformat(body.fired_at)
        except (ValueError, TypeError):
            pass

    idem = (body.idempotency_key or "").strip()[:64] or None
    if idem:
        # 0063: mobil má lokální ring buffer 80 notifikací, který se může
        # (po reinstalu / re-syncu) poslat víckrát. Idempotence per user.
        existing = await db.execute(
            select(NotificationLog.id).where(
                NotificationLog.user_id == current_user.id,
                NotificationLog.idempotency_key == idem,
            )
        )
        found = existing.scalar_one_or_none()
        if found is not None:
            return {"id": found, "duplicate": True}

    row = NotificationLog(
        user_id=current_user.id,
        type=body.type[:40],
        fired_at=fired,
        cgm_value=body.cgm_value,
        trend=body.trend,
        predicted_value=body.predicted_value,
        threshold=body.threshold,
        # extra = plain JSONB (queryovatelné pro budoucí model → NEšifrujeme;
        # revert D-02). None projde beze změny. cgm_value/trend/predicted/
        # threshold/outcome jsou plaintext (číselné/enum, dotazovatelné/agregovatelné).
        extra=body.extra,
        # 0063: titulek/tělo = volný text se zdravotními údaji → ŠIFRUJEME
        # (D-02). Server je nikdy nefiltruje v SQL, takže to nic neblokuje.
        title=_encrypt_text(_clip(body.title)),
        body=_encrypt_text(_clip(body.body)),
        # provozní metadata — plaintext (žádný volný text, potřeba pro dotazy)
        channel_id=(body.channel_id or None),
        client_notification_id=(body.client_notification_id or None),
        is_actionable=body.is_actionable,
        idempotency_key=idem,
    )
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        # Souběh dvou pushů s týmž idempotency_key — unique index vyhrál.
        await db.rollback()
        if not idem:
            raise
        existing = await db.execute(
            select(NotificationLog.id).where(
                NotificationLog.user_id == current_user.id,
                NotificationLog.idempotency_key == idem,
            )
        )
        found = existing.scalar_one_or_none()
        if found is None:
            raise
        return {"id": found, "duplicate": True}
    await db.refresh(row)
    return {"id": row.id, "duplicate": False}


@router.get(
    "/log",
    response_model=List[NotificationLogOut],
    summary="N5: poslední notifikace (pro zpětné vyhodnocení)",
)
async def list_notifications(
    limit: int = Query(default=100, ge=1, le=500),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(NotificationLog)
        .where(NotificationLog.user_id == current_user.id)
        .order_by(NotificationLog.fired_at.desc())
        .limit(limit)
    )
    rows = res.scalars().all()
    return [
        NotificationLogOut(
            id=r.id, type=r.type, fired_at=r.fired_at.isoformat(),
            cgm_value=r.cgm_value, trend=r.trend,
            predicted_value=r.predicted_value, threshold=r.threshold,
            outcome=r.outcome,
        )
        for r in rows
    ]


@router.get(
    "/history",
    response_model=NotificationHistoryPage,
    summary="0063: stránkovaná historie notifikací (vč. textu)",
    description=(
        "Serverová archivace notifikací — obnovitelná na novém telefonu "
        "(lokální historie v SharedPreferences se nepřenáší). Vrací POUZE "
        "notifikace přihlášeného uživatele. Text je v DB šifrovaný a "
        "dešifruje se až tady."
    ),
)
async def notification_history(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    since: Optional[str] = Query(
        default=None, description="ISO 8601 — jen notifikace s fired_at >= since"
    ),
    type: Optional[str] = Query(default=None, max_length=40),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NotificationHistoryPage:
    # Per-user izolace — user_id filtr je v OBOU dotazech (count i stránka).
    filters = [NotificationLog.user_id == current_user.id]
    if since:
        try:
            filters.append(NotificationLog.fired_at >= datetime.fromisoformat(since))
        except (ValueError, TypeError):
            pass  # nevalidní since = ignorujeme (nezhodíme čtení historie)
    if type:
        filters.append(NotificationLog.type == type)

    total_res = await db.execute(
        select(func.count()).select_from(NotificationLog).where(*filters)
    )
    total = int(total_res.scalar_one() or 0)

    res = await db.execute(
        select(NotificationLog)
        .where(*filters)
        # id jako tiebreaker — stabilní stránkování i u shodného fired_at.
        .order_by(NotificationLog.fired_at.desc(), NotificationLog.id.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = res.scalars().all()
    items = [
        NotificationHistoryItem(
            id=r.id,
            type=r.type,
            fired_at=r.fired_at.isoformat(),
            cgm_value=r.cgm_value,
            trend=r.trend,
            predicted_value=r.predicted_value,
            threshold=r.threshold,
            outcome=r.outcome,
            # decrypt_str je transitional — legacy plaintext / None projde beze změny.
            title=decrypt_str(r.title),
            body=decrypt_str(r.body),
            channel_id=r.channel_id,
            client_notification_id=r.client_notification_id,
            is_actionable=r.is_actionable,
            extra=r.extra,
            evaluated_at=r.evaluated_at.isoformat() if r.evaluated_at else None,
            created_at=r.created_at.isoformat() if r.created_at else None,
        )
        for r in rows
    ]
    return NotificationHistoryPage(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
    )

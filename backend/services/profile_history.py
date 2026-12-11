"""K9: čtení historie parametrů profilu (``user_profile_history``) — ⛔ nic nepočítá.

Zápis dělá háček v ``models/user_profile_history.py``; tady je jen čtecí API
pro exportér F9: intervaly platnosti nastavení v čase.

⭐ DK11: interval, u kterého nevíme „od kdy" (stav před zavedením historie,
migrace 0104), má ``start=None`` + ``reason`` a ``known_valid_since`` (platí
NEJPOZDĚJI od). ⛔ Nic se nedopočítává (ani pravidlo 100 pro ISF).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.user_profile_history import (
    ENTITY_PROFILE,
    KIND_STAV_PRI_ZAVEDENI,
    SLEDOVANA_POLE_PROFILU,
    UserProfileHistory,
)

__all__ = ["SLEDOVANA_POLE_PROFILU", "IntervalParametru", "parametry_v_case",
           "intervaly_z_radku"]


@dataclass
class IntervalParametru:
    """Nastavení profilu platné od ``start`` (do začátku dalšího intervalu)."""

    start: Optional[datetime]
    hodnoty: dict[str, Any] = field(default_factory=dict)
    known_valid_since: Optional[datetime] = None
    reason: Optional[str] = None
    #: Pole, jejichž hodnotu v tomto intervalu NEZNÁME (⛔ ≠ null hodnota).
    nezname: tuple[str, ...] = ()


def intervaly_z_radku(radky: list) -> list[IntervalParametru]:
    """Čistá funkce: seřazené řádky historie → intervaly (testovatelné bez DB).

    Řádky stejného ``changed_at`` (jeden flush) tvoří jednu změnu."""
    stav: dict[str, Any] = {}
    znamo: set[str] = set()
    out: list[IntervalParametru] = []
    skupiny: list[tuple[datetime, list]] = []
    for r in radky:
        if r.entity != ENTITY_PROFILE or r.field not in SLEDOVANA_POLE_PROFILU:
            continue
        if skupiny and skupiny[-1][0] == r.changed_at:
            skupiny[-1][1].append(r)
        else:
            skupiny.append((r.changed_at, [r]))
    for _ts, skupina in skupiny:
        start: Optional[datetime] = None
        reason = None
        known = None
        for r in skupina:
            stav[r.field] = r.new_value
            znamo.add(r.field)
            if r.change_kind == KIND_STAV_PRI_ZAVEDENI:
                start = r.valid_from if start is None else start
                reason = reason or r.reason
                known = known or r.known_valid_since
            else:
                start = r.valid_from or r.changed_at
        out.append(IntervalParametru(
            start=start,
            hodnoty=dict(stav),
            known_valid_since=known,
            reason=reason if start is None else None,
            nezname=tuple(p for p in SLEDOVANA_POLE_PROFILU if p not in znamo),
        ))
    return out


async def parametry_v_case(db: AsyncSession, user_id: int) -> list[IntervalParametru]:
    """Intervaly platnosti nastavení uživatele (nejstarší první). Jen SELECT."""
    res = await db.execute(
        select(UserProfileHistory)
        .where(UserProfileHistory.user_id == user_id,
               UserProfileHistory.entity == ENTITY_PROFILE)
        .order_by(UserProfileHistory.changed_at.asc(), UserProfileHistory.id.asc())
    )
    return intervaly_z_radku(list(res.scalars().all()))

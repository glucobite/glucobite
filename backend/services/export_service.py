"""
Export service — generates JSON or CSV exports of meal events.
Business logic only here. SQL only in repositories.
"""

import csv
import io
import json
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from repositories.meal_event_repo import MealEventRepository
from schemas.export import ExportFormat
from services.audit_service import AuditService
from utils.logging import get_logger

logger = get_logger(__name__)


#: T2-B (migrace 0095): snímek výživy u zapsaného jídla v exportu.
_NUTRITION_EXPORT_COLUMNS = (
    "nutrition_carbs_g", "nutrition_kcal", "nutrition_protein_g",
    "nutrition_fat_g", "nutrition_fiber_g", "nutrition_source",
)


class ExportService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = MealEventRepository(db)
        self.audit = AuditService(db)

    async def export_meal_events(
        self,
        user_id: int,
        from_dt: datetime,
        to_dt: datetime,
        fmt: ExportFormat,
    ) -> tuple[str, str]:
        """
        Export meal events in the given date range.
        Returns (content: str, media_type: str).
        Max 90 days enforced at schema layer.
        """
        # Fetch all events in range (no pagination — export is bounded to 90 days)
        events, total = await self.repo.list_paginated(
            user_id=user_id,
            page=1,
            page_size=10_000,  # practical maximum for 90-day export
            from_dt=from_dt,
            to_dt=to_dt,
        )

        await self.audit.log(
            action="export.downloaded",
            user_id=user_id,
            new_value={"format": fmt, "count": total, "from": str(from_dt), "to": str(to_dt)},
        )
        await self.db.commit()

        logger.info("export.generated", user_id=user_id, count=total, format=fmt)

        if fmt == ExportFormat.json:
            return self._to_json(events), "application/json"
        else:
            return self._to_csv(events), "text/csv"

    @staticmethod
    def _to_json(events) -> str:
        rows = []
        for e in events:
            rows.append({
                "id": e.id,
                "timestamp": e.timestamp.isoformat(),
                "meal_name": e.meal_name_snapshot,
                "category": e.category_snapshot,
                "portion_value": e.portion_value,
                "portion_unit": e.portion_unit,
                "note": e.note,
                "source": e.source,
                # T2-B (O4b A): snímek výživy za snědenou porci — ADITIVNÍ klíče.
                # null = nevím (DK11), ⛔ ne 0.
                **{col: getattr(e, col, None) for col in _NUTRITION_EXPORT_COLUMNS},
            })
        return json.dumps(rows, ensure_ascii=False, indent=2)

    @staticmethod
    def _to_csv(events) -> str:
        buf = io.StringIO()
        writer = csv.DictWriter(
            buf,
            # T2-B: výživové sloupce jen PŘIDÁNY NA KONEC (stávající pořadí beze změny).
            fieldnames=["id", "timestamp", "meal_name", "category",
                        "portion_value", "portion_unit", "note", "source",
                        *_NUTRITION_EXPORT_COLUMNS],
            extrasaction="ignore",
        )
        writer.writeheader()
        for e in events:
            writer.writerow({
                "id": e.id,
                "timestamp": e.timestamp.isoformat(),
                "meal_name": e.meal_name_snapshot,
                "category": e.category_snapshot or "",
                "portion_value": e.portion_value,
                "portion_unit": e.portion_unit,
                "note": e.note or "",
                "source": e.source,
                # Prázdná buňka = nevím (⛔ ne 0).
                **{col: ("" if getattr(e, col, None) is None else getattr(e, col))
                   for col in _NUTRITION_EXPORT_COLUMNS},
            })
        return buf.getvalue()

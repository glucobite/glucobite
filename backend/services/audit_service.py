from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from repositories.audit_repo import AuditRepository


class AuditService:
    """
    Thin service wrapper around AuditRepository.
    Business logic rule: services call audit_service, never the repo directly.
    """

    def __init__(self, db: AsyncSession) -> None:
        self.repo = AuditRepository(db)

    async def log(
        self,
        action: str,
        user_id: Optional[int] = None,
        entity_type: Optional[str] = None,
        entity_id: Optional[int] = None,
        old_value: Optional[dict] = None,
        new_value: Optional[dict] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> None:
        await self.repo.create(
            action=action,
            user_id=user_id,
            entity_type=entity_type,
            entity_id=entity_id,
            old_value=old_value,
            new_value=new_value,
            ip_address=ip_address,
            user_agent=user_agent,
        )

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog


class AuditLogRepository:
    """Записывает аудит в текущую транзакцию бизнес-операции."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    def add(
        self,
        *,
        actor_id: int | None,
        action: str,
        entity_type: str,
        entity_id: int | None,
        details: str | None = None,
    ) -> None:
        self._db.add(
            AuditLog(
                actor_id=actor_id,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                details=details,
            )
        )

    async def commit(self) -> None:
        await self._db.commit()

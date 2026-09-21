from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import TaskStatusCode
from app.models.task_status import TaskStatus


class TaskStatusRepository:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def get_by_code(self, code: TaskStatusCode) -> TaskStatus | None:
        result = await self._db.execute(select(TaskStatus).where(TaskStatus.code == code.value))
        return result.scalar_one_or_none()

    async def list_all(self) -> list[TaskStatus]:
        result = await self._db.execute(select(TaskStatus))
        return list(result.scalars().all())

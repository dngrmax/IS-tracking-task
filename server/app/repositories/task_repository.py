from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.models.task import Task


class TaskRepository:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    def _base_query(self):
        return select(Task).options(
            joinedload(Task.creator),
            joinedload(Task.assignee),
            joinedload(Task.status),
            joinedload(Task.team),
        )

    async def get_by_id(self, task_id: int) -> Task | None:
        result = await self._db.execute(self._base_query().where(Task.id == task_id))
        return result.unique().scalar_one_or_none()

    async def list_tasks(
        self,
        assignee_ids: list[int] | None = None,
        creator_id: int | None = None,
        status_code: str | None = None,
        team_id: int | None = None,
        visible_to_lead: tuple[int, list[int]] | None = None,
    ) -> list[Task]:
        """visible_to_lead=(lead_id, led_team_ids) — задачи руководимых команд,

        а также созданные тимлидом или назначенные ему.
        """
        query = self._base_query().order_by(Task.id.desc())

        if assignee_ids is not None:
            query = query.where(Task.assignee_id.in_(assignee_ids))
        if visible_to_lead is not None:
            lead_id, led_team_ids = visible_to_lead
            query = query.where(
                or_(
                    Task.team_id.in_(led_team_ids),
                    Task.creator_id == lead_id,
                    Task.assignee_id == lead_id,
                )
            )
        if creator_id is not None:
            query = query.where(Task.creator_id == creator_id)
        if status_code is not None:
            query = query.join(Task.status).where(Task.status.has(code=status_code))
        if team_id is not None:
            query = query.where(Task.team_id == team_id)

        result = await self._db.execute(query)
        return list(result.unique().scalars().all())

    def add(self, task: Task) -> None:
        self._db.add(task)

    async def remove(self, task: Task) -> None:
        await self._db.delete(task)

    async def flush(self) -> None:
        await self._db.flush()

    async def commit(self) -> None:
        await self._db.commit()

    async def refresh(self, task: Task) -> None:
        await self._db.refresh(task, attribute_names=["creator", "assignee", "status", "team"])

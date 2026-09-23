from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, Row, and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import TaskStatusCode
from app.models.task import Task
from app.models.task_status import TaskStatus


class StatisticsRepository:
    """Только агрегирующие запросы (COUNT/SUM/CASE/GROUP BY) — без единого

    правила доступа и без бизнес-логики: какое множество assignee_ids/период
    подставить решает StatisticsService.
    """

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def aggregate(
        self,
        *,
        now: datetime,
        group_by: ColumnElement[int] | None = None,
        assignee_ids: list[int] | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
    ) -> Sequence[Row[Any]]:
        """Без group_by — ровно одна строка сумм по всей выборке.

        С group_by=Task.assignee_id — одна строка на пользователя, у которого
        в выборке есть хотя бы одна задача (пользователей без задач вызывающий
        код дозаполняет нулями). Столбцы строки: `total`, `status_<CODE>` для
        каждого значения TaskStatusCode, `overdue`.
        """
        columns: list[Any] = [func.count(Task.id).label("total")]
        for code in TaskStatusCode:
            columns.append(
                func.sum(case((TaskStatus.code == code.value, 1), else_=0)).label(f"status_{code.value}")
            )
        columns.append(
            func.sum(
                case(
                    (
                        and_(
                            TaskStatus.is_final.is_(False),
                            Task.due_date.is_not(None),
                            Task.due_date < now,
                        ),
                        1,
                    ),
                    else_=0,
                )
            ).label("overdue")
        )

        select_columns: list[Any] = ([group_by] if group_by is not None else []) + columns
        query = select(*select_columns).join(TaskStatus, Task.status_id == TaskStatus.id)

        if assignee_ids is not None:
            query = query.where(Task.assignee_id.in_(assignee_ids))
        if created_from is not None:
            query = query.where(Task.created_at >= created_from)
        if created_to is not None:
            query = query.where(Task.created_at < created_to)
        if group_by is not None:
            query = query.group_by(group_by)

        result = await self._db.execute(query)
        return result.all()

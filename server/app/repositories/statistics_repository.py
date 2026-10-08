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
        team_ids: list[int] | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
    ) -> Sequence[Row[Any]]:
        """Без group_by — ровно одна строка сумм по всей выборке.

        С group_by=Task.assignee_id — одна строка на пользователя, у которого
        в выборке есть хотя бы одна задача (пользователей без задач вызывающий
        код дозаполняет нулями). Столбцы строки: `total`, `status_<CODE>` для
        каждого значения TaskStatusCode, `overdue`, `avg_completion_seconds`
        (среднее время DONE-задач от создания до завершения, None при их
        отсутствии), `on_time_completed` и `due_with_deadline` (для расчёта
        доли завершённых в срок — среди DONE-задач с указанным due_date).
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
        columns.append(
            func.avg(
                case(
                    (
                        TaskStatus.code == TaskStatusCode.DONE.value,
                        func.extract("epoch", Task.completed_at - Task.created_at),
                    ),
                    else_=None,
                )
            ).label("avg_completion_seconds")
        )
        columns.append(
            func.sum(
                case(
                    (
                        and_(
                            TaskStatus.code == TaskStatusCode.DONE.value,
                            Task.due_date.is_not(None),
                            Task.completed_at <= Task.due_date,
                        ),
                        1,
                    ),
                    else_=0,
                )
            ).label("on_time_completed")
        )
        columns.append(
            func.sum(
                case(
                    (
                        and_(
                            TaskStatus.code == TaskStatusCode.DONE.value,
                            Task.due_date.is_not(None),
                        ),
                        1,
                    ),
                    else_=0,
                )
            ).label("due_with_deadline")
        )

        select_columns: list[Any] = ([group_by] if group_by is not None else []) + columns
        query = select(*select_columns).join(TaskStatus, Task.status_id == TaskStatus.id)

        if assignee_ids is not None:
            query = query.where(Task.assignee_id.in_(assignee_ids))
        if team_ids is not None:
            query = query.where(Task.team_id.in_(team_ids))
        if created_from is not None:
            query = query.where(Task.created_at >= created_from)
        if created_to is not None:
            query = query.where(Task.created_at < created_to)
        if group_by is not None:
            query = query.group_by(group_by)

        result = await self._db.execute(query)
        return result.all()

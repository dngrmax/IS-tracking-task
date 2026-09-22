from datetime import datetime, timezone

from app.core.exceptions import BadRequestError, ForbiddenError, NotFoundError
from app.core.logging import get_logger
from app.models.enums import RoleCode, TaskStatusCode
from app.models.task import Task
from app.models.user import User, UserStatus
from app.repositories.task_repository import TaskRepository
from app.repositories.task_status_repository import TaskStatusRepository
from app.repositories.team_repository import TeamRepository
from app.repositories.user_repository import UserRepository
from app.schemas.task import TaskCreate, TaskRead, TaskUpdate
from app.schemas.ws import (
    TaskCreatedEvent,
    TaskDeletedEvent,
    TaskEventData,
    TaskStatusChangedEvent,
    TaskUpdatedEvent,
)
from app.websocket.manager import ConnectionManager

logger = get_logger(__name__)

# Разрешённые переходы статуса, доступные сотруднику (WORKER) для своей задачи.
# TEAM_LEAD и ADMIN не ограничены этим списком.
WORKER_ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    TaskStatusCode.NEW.value: {TaskStatusCode.IN_PROGRESS.value},
    TaskStatusCode.IN_PROGRESS.value: {TaskStatusCode.DONE.value},
}


class TaskService:
    """Видимость и управление задачами тимлидом определяются через команды:

    сотрудник "принадлежит" тимлиду, если состоит в команде (team),
    которой этот тимлид руководит (Team.team_lead_id). См. TeamRepository.
    """

    def __init__(
        self,
        task_repository: TaskRepository,
        user_repository: UserRepository,
        task_status_repository: TaskStatusRepository,
        team_repository: TeamRepository,
        connection_manager: ConnectionManager,
    ) -> None:
        self._tasks = task_repository
        self._users = user_repository
        self._statuses = task_status_repository
        self._teams = team_repository
        self._ws = connection_manager

    async def create_task(self, current_user: User, data: TaskCreate) -> Task:
        assignee = await self._users.get_by_id(data.assignee_id)
        if assignee is None:
            raise NotFoundError("Исполнитель не найден")
        self._ensure_assignable(assignee)

        if current_user.role.code == RoleCode.TEAM_LEAD.value:
            is_managed = await self._teams.is_user_managed_by(current_user.id, assignee.id)
            if not is_managed:
                raise ForbiddenError("Можно назначать задачи только сотрудникам своей команды")

        new_status = await self._statuses.get_by_code(TaskStatusCode.NEW)
        if new_status is None:
            raise NotFoundError("Статус NEW не найден — проверьте миграции")

        team_id = await self._resolve_team_id(current_user, data.team_id)

        task = Task(
            title=data.title,
            description=data.description,
            creator_id=current_user.id,
            assignee_id=assignee.id,
            status_id=new_status.id,
            due_date=data.due_date,
            team_id=team_id,
        )
        self._tasks.add(task)
        await self._tasks.flush()
        await self._tasks.commit()
        await self._tasks.refresh(task)

        logger.info("Создана задача id=%s создателем=%s", task.id, current_user.login)
        await self._notify(TaskCreatedEvent, task, [assignee.id, current_user.id])
        return task

    async def list_tasks(
        self,
        current_user: User,
        status_code: TaskStatusCode | None = None,
        team_id: int | None = None,
    ) -> list[Task]:
        code_value = status_code.value if status_code else None
        role_code = current_user.role.code

        if role_code == RoleCode.ADMIN.value:
            return await self._tasks.list_tasks(status_code=code_value, team_id=team_id)

        if role_code == RoleCode.TEAM_LEAD.value:
            member_ids = await self._teams.list_member_user_ids_for_lead(current_user.id)
            assignee_ids = member_ids + [current_user.id]
            return await self._tasks.list_tasks(
                assignee_ids=assignee_ids, status_code=code_value, team_id=team_id
            )

        return await self._tasks.list_tasks(
            assignee_ids=[current_user.id], status_code=code_value, team_id=team_id
        )

    async def get_task(self, current_user: User, task_id: int) -> Task:
        task = await self._get_task_or_404(task_id)
        if not await self._can_view(current_user, task):
            raise ForbiddenError("Нет доступа к этой задаче")
        return task

    async def update_task(self, current_user: User, task_id: int, data: TaskUpdate) -> Task:
        task = await self._get_task_or_404(task_id)
        if not await self._can_view(current_user, task):
            raise ForbiddenError("Нет доступа к этой задаче")

        fields_set = data.model_fields_set
        role_code = current_user.role.code

        if role_code == RoleCode.WORKER.value:
            forbidden_fields = fields_set - {"status_code"}
            if forbidden_fields:
                raise ForbiddenError("Сотрудник может изменять только статус своей задачи")
            if data.status_code is None:
                raise BadRequestError("Не указан новый статус")
            await self._apply_worker_status_change(task, data.status_code)
        else:
            await self._apply_manager_update(current_user, task, data, fields_set)

        await self._tasks.commit()
        await self._tasks.refresh(task)

        logger.info("Задача обновлена id=%s пользователем=%s", task.id, current_user.login)
        recipients = [task.assignee_id, task.creator_id]
        await self._notify(TaskUpdatedEvent, task, recipients)
        if "status_code" in fields_set:
            await self._notify(TaskStatusChangedEvent, task, recipients)
        return task

    async def delete_task(self, current_user: User, task_id: int) -> None:
        task = await self._get_task_or_404(task_id)
        role_code = current_user.role.code

        if role_code == RoleCode.WORKER.value:
            raise ForbiddenError("Недостаточно прав для удаления задачи")
        if not await self._can_manage(current_user, task):
            raise ForbiddenError("Нет доступа к этой задаче")

        recipients = list({task.assignee_id, task.creator_id})
        event = TaskDeletedEvent(data=TaskEventData(task=TaskRead.model_validate(task)))

        await self._tasks.remove(task)
        await self._tasks.commit()

        logger.info("Задача удалена id=%s пользователем=%s", task_id, current_user.login)
        await self._ws.send_to_users(recipients, event.model_dump(mode="json"))

    async def _get_task_or_404(self, task_id: int) -> Task:
        task = await self._tasks.get_by_id(task_id)
        if task is None:
            raise NotFoundError("Задача не найдена")
        return task

    async def _can_view(self, current_user: User, task: Task) -> bool:
        role_code = current_user.role.code
        if role_code == RoleCode.ADMIN.value:
            return True
        if role_code == RoleCode.TEAM_LEAD.value:
            return await self._can_manage(current_user, task)
        return task.assignee_id == current_user.id

    async def _can_manage(self, current_user: User, task: Task) -> bool:
        """TEAM_LEAD управляет задачами, которые сам создал, либо назначенными

        сотрудникам, состоящим в команде, которой он руководит.
        """
        if current_user.role.code == RoleCode.ADMIN.value:
            return True
        if task.creator_id == current_user.id:
            return True
        return await self._teams.is_user_managed_by(current_user.id, task.assignee_id)

    async def _apply_worker_status_change(self, task: Task, new_status_code: TaskStatusCode) -> None:
        current_code = task.status.code
        allowed = WORKER_ALLOWED_TRANSITIONS.get(current_code, set())
        if new_status_code.value not in allowed:
            raise BadRequestError(
                f"Недопустимый переход статуса: {current_code} -> {new_status_code.value}"
            )
        await self._set_status(task, new_status_code)

    async def _apply_manager_update(
        self, current_user: User, task: Task, data: TaskUpdate, fields_set: set[str]
    ) -> None:
        if "title" in fields_set and data.title is not None:
            task.title = data.title
        if "description" in fields_set:
            task.description = data.description
        if "due_date" in fields_set:
            task.due_date = data.due_date

        if (
            "assignee_id" in fields_set
            and data.assignee_id is not None
            and data.assignee_id != task.assignee_id
        ):
            new_assignee = await self._users.get_by_id(data.assignee_id)
            if new_assignee is None:
                raise NotFoundError("Исполнитель не найден")
            self._ensure_assignable(new_assignee)
            if current_user.role.code == RoleCode.TEAM_LEAD.value:
                is_managed = await self._teams.is_user_managed_by(current_user.id, new_assignee.id)
                if not is_managed:
                    raise ForbiddenError("Можно назначать задачи только сотрудникам своей команды")
            task.assignee_id = new_assignee.id

        if "team_id" in fields_set and data.team_id != task.team_id:
            task.team_id = await self._resolve_team_id(current_user, data.team_id)

        if "status_code" in fields_set and data.status_code is not None:
            await self._set_status(task, data.status_code)

    def _ensure_assignable(self, user: User) -> None:
        """Деактивированного или отклонённого пользователя нельзя назначить

        исполнителем задачи — клиент скрывает таких пользователей в списке
        выбора, но реальная проверка здесь, на сервере.
        """
        if not user.is_active or user.status == UserStatus.REJECTED:
            raise BadRequestError("Нельзя назначить задачу деактивированному или отклонённому пользователю")

    async def _resolve_team_id(self, current_user: User, team_id: int | None) -> int | None:
        if team_id is None:
            return None
        # current_user.role читаем до запроса в TeamRepository: get_by_id грузит
        # team_lead через joinedload с populate_existing=True, и если team_lead —
        # это тот же current_user (тимлид ставит тег своей же команды), это
        # сбрасывает уже загруженную связь current_user.role, а её ленивая
        # подгрузка вне greenlet-контекста падает с MissingGreenlet.
        is_team_lead = current_user.role.code == RoleCode.TEAM_LEAD.value
        team = await self._teams.get_by_id(team_id)
        if team is None:
            raise NotFoundError("Команда не найдена")
        if is_team_lead and team.team_lead_id != current_user.id:
            raise ForbiddenError("Можно указывать только команду, которой вы руководите")
        return team.id

    async def _set_status(self, task: Task, status_code: TaskStatusCode) -> None:
        status = await self._statuses.get_by_code(status_code)
        if status is None:
            raise NotFoundError("Статус не найден")
        task.status_id = status.id
        task.completed_at = datetime.now(timezone.utc) if status.is_final else None

    async def _notify(self, event_cls: type, task: Task, recipient_ids: list[int]) -> None:
        event = event_cls(data=TaskEventData(task=TaskRead.model_validate(task)))
        await self._ws.send_to_users(list(set(recipient_ids)), event.model_dump(mode="json"))

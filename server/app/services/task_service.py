from datetime import datetime, timezone

from app.core.exceptions import BadRequestError, ForbiddenError, NotFoundError
from app.core.logging import get_logger
from app.models.enums import RoleCode, TaskStatusCode
from app.models.task import Task
from app.models.user import User, UserStatus
from app.repositories.task_repository import TaskRepository
from app.repositories.audit_log_repository import AuditLogRepository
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


class TaskService:
    """Права на задачу определяются командой задачи (Task.team_id):

    - ADMIN управляет любой задачей;
    - TEAM_LEAD управляет задачами команд, которыми руководит, и задачами,
      которые создал сам;
    - исполнитель (любой роли) может менять статус и описание своей задачи.

    Исполнитель задачи с командой обязан состоять в этой команде (тимлид
    считается участником своих команд, см. TeamRepository.is_member).
    """

    def __init__(
        self,
        task_repository: TaskRepository,
        user_repository: UserRepository,
        task_status_repository: TaskStatusRepository,
        team_repository: TeamRepository,
        audit_log_repository: AuditLogRepository,
        connection_manager: ConnectionManager,
    ) -> None:
        self._tasks = task_repository
        self._users = user_repository
        self._statuses = task_status_repository
        self._teams = team_repository
        self._audit = audit_log_repository
        self._ws = connection_manager

    async def create_task(self, current_user: User, data: TaskCreate) -> Task:
        assignee = await self._users.get_by_id(data.assignee_id)
        if assignee is None:
            raise NotFoundError("Исполнитель не найден")
        await self._validate_assignment(current_user, assignee, data.team_id)

        new_status = await self._statuses.get_by_code(TaskStatusCode.NEW)
        if new_status is None:
            raise NotFoundError("Статус NEW не найден — проверьте миграции")

        task = Task(
            title=data.title,
            description=data.description,
            creator_id=current_user.id,
            assignee_id=assignee.id,
            status_id=new_status.id,
            due_date=data.due_date,
            team_id=data.team_id,
        )
        self._tasks.add(task)
        await self._tasks.flush()
        self._audit.add(
            actor_id=current_user.id,
            action="TASK_CREATED",
            entity_type="task",
            entity_id=task.id,
            details="task created",
        )
        await self._tasks.commit()
        await self._tasks.refresh(task)

        logger.info("Создана задача id=%s создателем=%s", task.id, current_user.login)
        await self._notify(TaskCreatedEvent, task, await self._recipients(task))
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
            led_team_ids = await self._teams.list_led_team_ids(current_user.id)
            return await self._tasks.list_tasks(
                visible_to_lead=(current_user.id, led_team_ids),
                status_code=code_value,
                team_id=team_id,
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
        fields_set = data.model_fields_set
        # Прежние исполнитель и тимлид команды должны узнать, что задача у них пропала.
        previous_recipients = [task.assignee_id]
        if task.team_id is not None:
            previous_lead_id = await self._teams.get_lead_id(task.team_id)
            if previous_lead_id is not None:
                previous_recipients.append(previous_lead_id)

        if await self._is_manager(current_user, task):
            await self._apply_manager_update(current_user, task, data, fields_set)
        elif task.assignee_id == current_user.id:
            forbidden_fields = fields_set - {"status_code", "description"}
            if forbidden_fields:
                raise ForbiddenError("Исполнитель может изменять только статус и описание своей задачи")
            if "description" in fields_set:
                task.description = data.description
            if "status_code" in fields_set:
                if data.status_code is None:
                    raise BadRequestError("Не указан новый статус")
                await self._set_status(task, data.status_code)
        else:
            raise ForbiddenError("Нет доступа к этой задаче")

        changed_fields = ",".join(sorted(fields_set))
        self._audit.add(
            actor_id=current_user.id,
            action="TASK_UPDATED",
            entity_type="task",
            entity_id=task.id,
            details=f"fields={changed_fields}",
        )
        await self._tasks.commit()
        await self._tasks.refresh(task)

        logger.info("Задача обновлена id=%s пользователем=%s", task.id, current_user.login)
        recipients = await self._recipients(task, previous_recipients)
        await self._notify(TaskUpdatedEvent, task, recipients)
        if "status_code" in fields_set:
            await self._notify(TaskStatusChangedEvent, task, recipients)
        return task

    async def delete_task(self, current_user: User, task_id: int) -> None:
        task = await self._get_task_or_404(task_id)

        if current_user.role.code == RoleCode.WORKER.value:
            raise ForbiddenError("Недостаточно прав для удаления задачи")
        if not await self._is_manager(current_user, task):
            raise ForbiddenError("Нет доступа к этой задаче")

        recipients = await self._recipients(task)
        event = TaskDeletedEvent(data=TaskEventData(task=TaskRead.model_validate(task)))

        self._audit.add(
            actor_id=current_user.id,
            action="TASK_DELETED",
            entity_type="task",
            entity_id=task.id,
            details="task deleted",
        )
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
        return task.assignee_id == current_user.id or await self._is_manager(current_user, task)

    async def _is_manager(self, current_user: User, task: Task) -> bool:
        role_code = current_user.role.code
        if role_code == RoleCode.ADMIN.value:
            return True
        if role_code != RoleCode.TEAM_LEAD.value:
            return False
        if task.creator_id == current_user.id:
            return True
        if task.team_id is None:
            return False
        return task.team_id in await self._teams.list_led_team_ids(current_user.id)

    async def _apply_manager_update(
        self, current_user: User, task: Task, data: TaskUpdate, fields_set: set[str]
    ) -> None:
        if "title" in fields_set and data.title is not None:
            task.title = data.title
        if "description" in fields_set:
            task.description = data.description
        if "due_date" in fields_set:
            task.due_date = data.due_date

        assignee_changed = (
            "assignee_id" in fields_set
            and data.assignee_id is not None
            and data.assignee_id != task.assignee_id
        )
        team_changed = "team_id" in fields_set and data.team_id != task.team_id
        if assignee_changed or team_changed:
            # Проверяется итоговая пара "исполнитель — команда", а не каждое поле отдельно.
            if assignee_changed:
                new_assignee = await self._users.get_by_id(data.assignee_id)
                if new_assignee is None:
                    raise NotFoundError("Исполнитель не найден")
            else:
                new_assignee = task.assignee
            new_team_id = data.team_id if team_changed else task.team_id
            await self._validate_assignment(current_user, new_assignee, new_team_id)
            task.assignee_id = new_assignee.id
            task.team_id = new_team_id

        if "status_code" in fields_set and data.status_code is not None:
            await self._set_status(task, data.status_code)

    async def _validate_assignment(self, current_user: User, assignee: User, team_id: int | None) -> None:
        # role.code читаем до запросов в TeamRepository — см. TeamRepository.get_lead_id.
        is_team_lead = current_user.role.code == RoleCode.TEAM_LEAD.value
        self._ensure_assignable(assignee)

        if team_id is not None:
            lead_id = await self._teams.get_lead_id(team_id)
            if lead_id is None:
                raise NotFoundError("Команда не найдена")
            if is_team_lead and lead_id != current_user.id:
                raise ForbiddenError("Можно указывать только команду, которой вы руководите")
            if not await self._teams.is_member(team_id, assignee.id):
                raise BadRequestError("Исполнитель не состоит в выбранной команде")
            return

        if is_team_lead:
            member_ids = await self._teams.list_member_user_ids_for_lead(current_user.id)
            if assignee.id not in member_ids:
                raise ForbiddenError("Можно назначать задачи только участникам своих команд")

    def _ensure_assignable(self, user: User) -> None:
        """Исполнителем может быть только активный подтверждённый пользователь —

        клиент скрывает остальных в списке выбора, но реальная проверка здесь.
        """
        if not user.is_active or user.status != UserStatus.APPROVED:
            raise BadRequestError("Исполнителем может быть только активный подтверждённый пользователь")

    async def _set_status(self, task: Task, status_code: TaskStatusCode) -> None:
        if task.status.code == status_code.value:
            return
        status = await self._statuses.get_by_code(status_code)
        if status is None:
            raise NotFoundError("Статус не найден")
        task.status_id = status.id
        task.completed_at = datetime.now(timezone.utc) if status.is_final else None

    async def _recipients(self, task: Task, extra: list[int] | None = None) -> list[int]:
        """Все, кто видит задачу: исполнитель, создатель, тимлид её команды и

        администраторы (+ extra — например, прежний исполнитель).
        """
        recipient_ids = {task.assignee_id, task.creator_id, *(extra or [])}
        if task.team_id is not None:
            lead_id = await self._teams.get_lead_id(task.team_id)
            if lead_id is not None:
                recipient_ids.add(lead_id)
        recipient_ids.update(await self._users.list_ids_by_role_code(RoleCode.ADMIN))
        return sorted(recipient_ids)

    async def _notify(self, event_cls: type, task: Task, recipient_ids: list[int]) -> None:
        event = event_cls(data=TaskEventData(task=TaskRead.model_validate(task)))
        await self._ws.send_to_users(recipient_ids, event.model_dump(mode="json"))

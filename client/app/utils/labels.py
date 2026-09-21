"""Русские подписи для клиентских enum-кодов.

Сервер присылает локализованное `name` вместе с задачами и пользователями,
но часть элементов интерфейса (фильтры, комбобоксы статусов, диалог смены
роли) строится до первой загрузки данных — им нужен свой список подписей.
"""

from __future__ import annotations

from app.models.dto import RoleCode, TaskStatusCode, UserStatus

ROLE_LABELS: dict[RoleCode, str] = {
    RoleCode.WORKER: "Сотрудник",
    RoleCode.TEAM_LEAD: "Тимлид",
    RoleCode.ADMIN: "Администратор",
}

TASK_STATUS_LABELS: dict[TaskStatusCode, str] = {
    TaskStatusCode.NEW: "Новая",
    TaskStatusCode.IN_PROGRESS: "В работе",
    TaskStatusCode.DONE: "Выполнена",
    TaskStatusCode.CANCELLED: "Отменена",
}

USER_STATUS_LABELS: dict[UserStatus, str] = {
    UserStatus.PENDING: "Ожидает подтверждения",
    UserStatus.APPROVED: "Подтверждён",
    UserStatus.REJECTED: "Отклонён",
}

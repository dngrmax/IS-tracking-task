from typing import Literal

from pydantic import BaseModel

from app.schemas.task import TaskRead
from app.schemas.user import UserRead


class TaskEventData(BaseModel):
    task: TaskRead


class UserEventData(BaseModel):
    user: UserRead


class TaskCreatedEvent(BaseModel):
    event: Literal["task.created"] = "task.created"
    data: TaskEventData


class TaskUpdatedEvent(BaseModel):
    event: Literal["task.updated"] = "task.updated"
    data: TaskEventData


class TaskStatusChangedEvent(BaseModel):
    event: Literal["task.status_changed"] = "task.status_changed"
    data: TaskEventData


class TaskDeletedEvent(BaseModel):
    event: Literal["task.deleted"] = "task.deleted"
    data: TaskEventData


class UserRegistrationPendingEvent(BaseModel):
    event: Literal["user.registration_pending"] = "user.registration_pending"
    data: UserEventData


class UserRegistrationApprovedEvent(BaseModel):
    event: Literal["user.registration_approved"] = "user.registration_approved"
    data: UserEventData


class UserRegistrationRejectedEvent(BaseModel):
    event: Literal["user.registration_rejected"] = "user.registration_rejected"
    data: UserEventData


class UserUpdatedEvent(BaseModel):
    """Изменение роли или активности учётной записи администратором."""

    event: Literal["user.updated"] = "user.updated"
    data: UserEventData


WSEvent = (
    TaskCreatedEvent
    | TaskUpdatedEvent
    | TaskStatusChangedEvent
    | TaskDeletedEvent
    | UserRegistrationPendingEvent
    | UserRegistrationApprovedEvent
    | UserRegistrationRejectedEvent
    | UserUpdatedEvent
)

from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

from app.models.enums import TaskStatusCode
from app.schemas.team import TeamBrief
from app.schemas.user import UserBrief


class TaskStatusRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: TaskStatusCode
    name: str
    is_final: bool


def _validate_title(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("Название задачи не может быть пустым")
    if len(value) > 200:
        raise ValueError("Название задачи не должно превышать 200 символов")
    return value


class TaskCreate(BaseModel):
    title: str
    description: str | None = None
    assignee_id: int
    due_date: datetime | None = None
    team_id: int | None = None

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str) -> str:
        return _validate_title(value)

    @field_validator("due_date")
    @classmethod
    def due_date_must_have_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("Дата и время должны содержать часовой пояс")
        return value


class TaskUpdate(BaseModel):
    """Поля задачи, доступные для изменения.

    Какие именно поля разрешено менять — определяет TaskService в зависимости
    от роли текущего пользователя. Незаданные поля (см. model_fields_set)
    не изменяются.
    """

    title: str | None = None
    description: str | None = None
    assignee_id: int | None = None
    due_date: datetime | None = None
    status_code: TaskStatusCode | None = None
    team_id: int | None = None

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str | None) -> str | None:
        return None if value is None else _validate_title(value)

    @field_validator("due_date")
    @classmethod
    def due_date_must_have_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("Дата и время должны содержать часовой пояс")
        return value


class TaskRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str | None
    creator: UserBrief
    assignee: UserBrief
    status: TaskStatusRead
    created_at: datetime
    due_date: datetime | None
    completed_at: datetime | None
    team: TeamBrief | None

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import RoleCode
from app.models.user import UserStatus


class RoleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: RoleCode
    name: str


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    login: str
    role: RoleRead
    status: UserStatus
    is_active: bool
    created_at: datetime


class UserBrief(BaseModel):
    """Краткое представление пользователя для вложения в другие сущности (задачи, команды).

    is_active/status вложены, чтобы клиент мог убрать деактивированных и
    отклонённых пользователей из списков выбора (исполнитель, тимлид,
    участник команды) без отдельного запроса.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    login: str
    email: str
    is_active: bool
    status: UserStatus


class UserUpdateByAdmin(BaseModel):
    """Поля, которые администратор может изменить у пользователя.

    Поле считается заданным только если оно присутствует в теле запроса
    (см. model_fields_set) — это позволяет отличить "не менять" от "сбросить в null".
    """

    role_code: RoleCode | None = None
    is_active: bool | None = None

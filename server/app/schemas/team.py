from pydantic import BaseModel, ConfigDict, field_validator

from app.schemas.user import UserBrief


class TeamBrief(BaseModel):
    """Краткое представление команды для вложения в задачу (Task.team)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class TeamRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    team_lead: UserBrief
    members: list[UserBrief]


def _validate_team_name(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("Название команды не может быть пустым")
    if len(value) > 100:
        raise ValueError("Название команды не должно превышать 100 символов")
    return value


class TeamCreate(BaseModel):
    name: str
    team_lead_id: int

    @field_validator("name")
    @classmethod
    def name_must_be_valid(cls, value: str) -> str:
        return _validate_team_name(value)


class TeamUpdate(BaseModel):
    """Поля команды, доступные для изменения. Незаданные поля не меняются."""

    name: str | None = None
    team_lead_id: int | None = None

    @field_validator("name")
    @classmethod
    def name_must_be_valid(cls, value: str | None) -> str | None:
        return None if value is None else _validate_team_name(value)


class TeamMemberAdd(BaseModel):
    user_id: int

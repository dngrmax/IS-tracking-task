from pydantic import BaseModel, ConfigDict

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


class TeamCreate(BaseModel):
    name: str
    team_lead_id: int


class TeamUpdate(BaseModel):
    """Поля команды, доступные для изменения. Незаданные поля не меняются."""

    name: str | None = None
    team_lead_id: int | None = None


class TeamMemberAdd(BaseModel):
    user_id: int

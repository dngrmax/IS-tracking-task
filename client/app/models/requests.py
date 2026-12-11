"""Тела запросов, которые клиент отправляет серверу, и сентинел UNSET.

UNSET нужен для PATCH-запросов: сервер различает "поле не передано"
(не менять) и "поле передано как null" (сбросить значение) через
model_fields_set. Явные kwargs с значением по умолчанию UNSET передают
это же различие с клиента, не отправляя в теле запроса непереданные поля.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.models.dto import RoleCode, TaskStatusCode

JsonValue = str | int | bool | None


class Unset:
    def __repr__(self) -> str:
        return "UNSET"

    def __bool__(self) -> bool:
        return False


UNSET = Unset()


@dataclass(frozen=True)
class LoginRequest:
    login: str
    password: str

    def to_dict(self) -> dict[str, str]:
        return {"login": self.login, "password": self.password}


@dataclass(frozen=True)
class RegisterRequest:
    email: str
    login: str
    password: str
    password_confirmation: str
    personal_data_consent: bool

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "email": self.email,
            "login": self.login,
            "password": self.password,
            "password_confirmation": self.password_confirmation,
            "personal_data_consent": self.personal_data_consent,
        }


@dataclass(frozen=True)
class TaskCreateRequest:
    title: str
    assignee_id: int
    description: str | None = None
    due_date: datetime | None = None
    team_id: int | None = None

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "title": self.title,
            "assignee_id": self.assignee_id,
            "description": self.description,
            "due_date": self.due_date.isoformat() if self.due_date else None,
            "team_id": self.team_id,
        }


def build_task_update_payload(
    *,
    title: str | Unset = UNSET,
    description: str | None | Unset = UNSET,
    assignee_id: int | Unset = UNSET,
    due_date: datetime | None | Unset = UNSET,
    status_code: TaskStatusCode | Unset = UNSET,
    team_id: int | None | Unset = UNSET,
) -> dict[str, JsonValue]:
    payload: dict[str, JsonValue] = {}
    if not isinstance(title, Unset):
        payload["title"] = title
    if not isinstance(description, Unset):
        payload["description"] = description
    if not isinstance(assignee_id, Unset):
        payload["assignee_id"] = assignee_id
    if not isinstance(due_date, Unset):
        payload["due_date"] = due_date.isoformat() if due_date else None
    if not isinstance(status_code, Unset):
        payload["status_code"] = status_code.value
    if not isinstance(team_id, Unset):
        payload["team_id"] = team_id
    return payload


def build_user_update_payload(
    *,
    role_code: RoleCode | Unset = UNSET,
    is_active: bool | Unset = UNSET,
) -> dict[str, JsonValue]:
    payload: dict[str, JsonValue] = {}
    if not isinstance(role_code, Unset):
        payload["role_code"] = role_code.value
    if not isinstance(is_active, Unset):
        payload["is_active"] = is_active
    return payload


@dataclass(frozen=True)
class TeamCreateRequest:
    name: str
    team_lead_id: int

    def to_dict(self) -> dict[str, JsonValue]:
        return {"name": self.name, "team_lead_id": self.team_lead_id}


def build_team_update_payload(
    *,
    name: str | Unset = UNSET,
    team_lead_id: int | Unset = UNSET,
) -> dict[str, JsonValue]:
    payload: dict[str, JsonValue] = {}
    if not isinstance(name, Unset):
        payload["name"] = name
    if not isinstance(team_lead_id, Unset):
        payload["team_lead_id"] = team_lead_id
    return payload

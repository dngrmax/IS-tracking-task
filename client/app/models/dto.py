"""DTO клиента, отражающие контракт HTTP API сервера.

Это не копии серверных SQLAlchemy-моделей — только те поля, которые
сервер реально отдаёт в JSON. Вся бизнес-логика (кто что может делать,
переходы статусов) остаётся на сервере; здесь только разбор ответа.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import cast

JsonObject = dict[str, object]


class RoleCode(StrEnum):
    WORKER = "WORKER"
    TEAM_LEAD = "TEAM_LEAD"
    ADMIN = "ADMIN"


class UserStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class TaskStatusCode(StrEnum):
    NEW = "NEW"
    IN_PROGRESS = "IN_PROGRESS"
    DONE = "DONE"
    CANCELLED = "CANCELLED"


class PeriodFilter(StrEnum):
    ALL_TIME = "ALL_TIME"
    WEEK = "WEEK"
    MONTH = "MONTH"
    CUSTOM = "CUSTOM"


def _as_object(value: object) -> JsonObject:
    return cast(JsonObject, value)


def _as_optional_str(value: object) -> str | None:
    return None if value is None else str(value)


def _parse_datetime(value: object) -> datetime:
    return datetime.fromisoformat(str(value))


def _parse_optional_datetime(value: object) -> datetime | None:
    return None if value is None else _parse_datetime(value)


@dataclass(frozen=True)
class RoleDto:
    id: int
    code: RoleCode
    name: str

    @staticmethod
    def from_dict(data: JsonObject) -> "RoleDto":
        return RoleDto(id=int(data["id"]), code=RoleCode(data["code"]), name=str(data["name"]))


@dataclass(frozen=True)
class UserBriefDto:
    """Краткие данные о пользователе, вложенные в задачу (creator/assignee) или команду.

    is_active/status позволяют клиенту убрать деактивированных и отклонённых
    пользователей из списков выбора (исполнитель, тимлид, участник команды).
    """

    id: int
    login: str
    email: str
    is_active: bool
    status: UserStatus

    @staticmethod
    def from_dict(data: JsonObject) -> "UserBriefDto":
        return UserBriefDto(
            id=int(data["id"]),
            login=str(data["login"]),
            email=str(data["email"]),
            is_active=bool(data["is_active"]),
            status=UserStatus(data["status"]),
        )


@dataclass(frozen=True)
class UserDto:
    id: int
    email: str
    login: str
    role: RoleDto
    status: UserStatus
    is_active: bool
    created_at: datetime

    @staticmethod
    def from_dict(data: JsonObject) -> "UserDto":
        return UserDto(
            id=int(data["id"]),
            email=str(data["email"]),
            login=str(data["login"]),
            role=RoleDto.from_dict(_as_object(data["role"])),
            status=UserStatus(data["status"]),
            is_active=bool(data["is_active"]),
            created_at=_parse_datetime(data["created_at"]),
        )


@dataclass(frozen=True)
class TeamBriefDto:
    """Краткие данные о команде, вложенные в задачу (Task.team)."""

    id: int
    name: str

    @staticmethod
    def from_dict(data: JsonObject) -> "TeamBriefDto":
        return TeamBriefDto(id=int(data["id"]), name=str(data["name"]))


@dataclass(frozen=True)
class TaskStatusDto:
    id: int
    code: TaskStatusCode
    name: str
    is_final: bool

    @staticmethod
    def from_dict(data: JsonObject) -> "TaskStatusDto":
        return TaskStatusDto(
            id=int(data["id"]),
            code=TaskStatusCode(data["code"]),
            name=str(data["name"]),
            is_final=bool(data["is_final"]),
        )


@dataclass(frozen=True)
class TaskDto:
    id: int
    title: str
    description: str | None
    creator: UserBriefDto
    assignee: UserBriefDto
    status: TaskStatusDto
    created_at: datetime
    due_date: datetime | None
    completed_at: datetime | None
    team: TeamBriefDto | None

    @staticmethod
    def from_dict(data: JsonObject) -> "TaskDto":
        team_data = data.get("team")
        return TaskDto(
            id=int(data["id"]),
            title=str(data["title"]),
            description=_as_optional_str(data["description"]),
            creator=UserBriefDto.from_dict(_as_object(data["creator"])),
            assignee=UserBriefDto.from_dict(_as_object(data["assignee"])),
            status=TaskStatusDto.from_dict(_as_object(data["status"])),
            created_at=_parse_datetime(data["created_at"]),
            due_date=_parse_optional_datetime(data["due_date"]),
            completed_at=_parse_optional_datetime(data["completed_at"]),
            team=TeamBriefDto.from_dict(_as_object(team_data)) if team_data is not None else None,
        )


@dataclass(frozen=True)
class TeamDto:
    id: int
    name: str
    team_lead: UserBriefDto
    members: list[UserBriefDto]

    @staticmethod
    def from_dict(data: JsonObject) -> "TeamDto":
        members = cast(list[object], data["members"])
        return TeamDto(
            id=int(data["id"]),
            name=str(data["name"]),
            team_lead=UserBriefDto.from_dict(_as_object(data["team_lead"])),
            members=[UserBriefDto.from_dict(_as_object(item)) for item in members],
        )


@dataclass(frozen=True)
class StatisticsSummaryDto:
    total_tasks: int
    new_tasks: int
    in_progress_tasks: int
    completed_tasks: int
    overdue_tasks: int
    cancelled_tasks: int
    completion_rate: float
    overdue_rate: float
    avg_completion_hours: float | None
    on_time_completion_rate: float | None
    status_breakdown: dict[str, int]

    @staticmethod
    def from_dict(data: JsonObject) -> "StatisticsSummaryDto":
        breakdown = cast(dict[str, object], data["status_breakdown"])
        avg_completion_hours = data.get("avg_completion_hours")
        on_time_completion_rate = data.get("on_time_completion_rate")
        return StatisticsSummaryDto(
            total_tasks=int(data["total_tasks"]),
            new_tasks=int(data["new_tasks"]),
            in_progress_tasks=int(data["in_progress_tasks"]),
            completed_tasks=int(data["completed_tasks"]),
            overdue_tasks=int(data["overdue_tasks"]),
            cancelled_tasks=int(cast(int, data["cancelled_tasks"])),
            completion_rate=float(cast(float, data["completion_rate"])),
            overdue_rate=float(cast(float, data["overdue_rate"])),
            avg_completion_hours=(
                float(cast(float, avg_completion_hours)) if avg_completion_hours is not None else None
            ),
            on_time_completion_rate=(
                float(cast(float, on_time_completion_rate))
                if on_time_completion_rate is not None
                else None
            ),
            status_breakdown={code: int(cast(int, count)) for code, count in breakdown.items()},
        )


@dataclass(frozen=True)
class UserStatisticsDto:
    user_id: int
    login: str
    email: str
    teams: list[str]
    total_tasks: int
    new_tasks: int
    in_progress_tasks: int
    completed_tasks: int
    overdue_tasks: int
    completion_rate: float
    avg_completion_hours: float | None
    on_time_completion_rate: float | None

    @staticmethod
    def from_dict(data: JsonObject) -> "UserStatisticsDto":
        teams = cast(list[object], data["teams"])
        avg_completion_hours = data.get("avg_completion_hours")
        on_time_completion_rate = data.get("on_time_completion_rate")
        return UserStatisticsDto(
            user_id=int(data["user_id"]),
            login=str(data["login"]),
            email=str(data["email"]),
            teams=[str(item) for item in teams],
            total_tasks=int(data["total_tasks"]),
            new_tasks=int(data["new_tasks"]),
            in_progress_tasks=int(data["in_progress_tasks"]),
            completed_tasks=int(data["completed_tasks"]),
            overdue_tasks=int(data["overdue_tasks"]),
            completion_rate=float(cast(float, data["completion_rate"])),
            avg_completion_hours=(
                float(cast(float, avg_completion_hours)) if avg_completion_hours is not None else None
            ),
            on_time_completion_rate=(
                float(cast(float, on_time_completion_rate))
                if on_time_completion_rate is not None
                else None
            ),
        )


@dataclass(frozen=True)
class TeamStatisticsDto:
    team_id: int
    team_name: str
    total_tasks: int
    new_tasks: int
    in_progress_tasks: int
    completed_tasks: int
    overdue_tasks: int
    completion_rate: float
    overdue_rate: float
    avg_completion_hours: float | None
    on_time_completion_rate: float | None
    status_breakdown: dict[str, int]

    @staticmethod
    def from_dict(data: JsonObject) -> "TeamStatisticsDto":
        breakdown = cast(dict[str, object], data["status_breakdown"])
        avg_completion_hours = data.get("avg_completion_hours")
        on_time_completion_rate = data.get("on_time_completion_rate")
        return TeamStatisticsDto(
            team_id=int(data["team_id"]),
            team_name=str(data["team_name"]),
            total_tasks=int(data["total_tasks"]),
            new_tasks=int(data["new_tasks"]),
            in_progress_tasks=int(data["in_progress_tasks"]),
            completed_tasks=int(data["completed_tasks"]),
            overdue_tasks=int(data["overdue_tasks"]),
            completion_rate=float(cast(float, data["completion_rate"])),
            overdue_rate=float(cast(float, data["overdue_rate"])),
            avg_completion_hours=(
                float(cast(float, avg_completion_hours)) if avg_completion_hours is not None else None
            ),
            on_time_completion_rate=(
                float(cast(float, on_time_completion_rate))
                if on_time_completion_rate is not None
                else None
            ),
            status_breakdown={code: int(cast(int, count)) for code, count in breakdown.items()},
        )

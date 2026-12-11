from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator


class PeriodFilter(StrEnum):
    """Фильтр периода для статистики — задачи учитываются по дате создания (created_at)."""

    ALL_TIME = "ALL_TIME"
    WEEK = "WEEK"
    MONTH = "MONTH"
    CUSTOM = "CUSTOM"


class PeriodQuery(BaseModel):
    """Параметры периода статистики из query string.

    utc_offset_minutes — смещение часового пояса клиента: границы
    "текущей недели"/"текущего месяца" считаются по его местному времени.
    """

    period: PeriodFilter = PeriodFilter.ALL_TIME
    date_from: datetime | None = None
    date_to: datetime | None = None
    utc_offset_minutes: int = Field(default=0, ge=-720, le=840)

    @field_validator("date_from", "date_to")
    @classmethod
    def dates_must_have_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("Дата и время должны содержать часовой пояс")
        return value


class StatisticsSummary(BaseModel):
    """Сводные показатели по набору задач (свои/команда/вся система)."""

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


class UserStatistics(BaseModel):
    """Статистика по одному пользователю (строка таблицы у TEAM_LEAD/ADMIN)."""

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


class TeamStatistics(BaseModel):
    """Статистика по одной команде (строка таблицы у ADMIN)."""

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

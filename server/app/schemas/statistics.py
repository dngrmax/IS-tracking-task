from enum import StrEnum

from pydantic import BaseModel


class PeriodFilter(StrEnum):
    """Фильтр периода для статистики — задачи учитываются по дате создания (created_at)."""

    ALL_TIME = "ALL_TIME"
    WEEK = "WEEK"
    MONTH = "MONTH"
    CUSTOM = "CUSTOM"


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

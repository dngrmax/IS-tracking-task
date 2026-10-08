from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Row

from app.core.exceptions import BadRequestError, NotFoundError
from app.models.enums import TaskStatusCode
from app.models.task import Task
from app.models.team import Team
from app.models.user import User
from app.repositories.statistics_repository import StatisticsRepository
from app.repositories.team_repository import TeamRepository
from app.repositories.user_repository import UserRepository
from app.schemas.statistics import (
    PeriodFilter,
    PeriodQuery,
    StatisticsSummary,
    TeamStatistics,
    UserStatistics,
)


class StatisticsService:
    """Статистика выполнения задач: свои задачи (любая роль), команды

    тимлида (только руководимые), вся система (ADMIN). Здесь же — разрешение
    фильтра периода в конкретные границы дат и превращение "сырых" агрегатов
    репозитория в DTO. Проверки роли остаются на уровне endpoint
    (require_roles) — для TEAM_LEAD-сценариев физически невозможно запросить
    чужую команду, так как множество команд всегда строится из current_user.id.

    "Задача команды" — задача с Task.team_id этой команды (то же правило,
    что и для прав в TaskService). Поэтому статистика команд всегда
    фильтруется/группируется по team_id: задачи "без команды" в неё не
    попадают, а участник нескольких команд не учитывается дважды.
    """

    def __init__(
        self,
        statistics_repository: StatisticsRepository,
        team_repository: TeamRepository,
        user_repository: UserRepository,
    ) -> None:
        self._stats = statistics_repository
        self._teams = team_repository
        self._users = user_repository

    async def get_my_statistics(self, current_user: User, query: PeriodQuery) -> StatisticsSummary:
        created_from, created_to = self._resolve_period(query)
        rows = await self._stats.aggregate(
            now=self._now(), assignee_ids=[current_user.id], created_from=created_from, created_to=created_to
        )
        return self._row_to_summary(rows[0] if rows else None)

    async def get_team_statistics(self, current_user: User, query: PeriodQuery) -> StatisticsSummary:
        """Сводка по всем задачам команд, которыми руководит тимлид."""
        created_from, created_to = self._resolve_period(query)
        led_team_ids = await self._teams.list_led_team_ids(current_user.id)
        if not led_team_ids:
            return self._row_to_summary(None)
        rows = await self._stats.aggregate(
            now=self._now(), team_ids=led_team_ids, created_from=created_from, created_to=created_to
        )
        return self._row_to_summary(rows[0] if rows else None)

    async def get_team_users_statistics(
        self, current_user: User, query: PeriodQuery
    ) -> list[UserStatistics]:
        """По каждому участнику команд тимлида (включая его самого) — только

        задачи этих команд.
        """
        created_from, created_to = self._resolve_period(query)
        led_team_ids = await self._teams.list_led_team_ids(current_user.id)
        member_ids = await self._teams.list_member_user_ids_for_lead(current_user.id)
        if not member_ids:
            return []

        rows = await self._stats.aggregate(
            now=self._now(),
            group_by=Task.assignee_id,
            assignee_ids=member_ids,
            team_ids=led_team_ids,
            created_from=created_from,
            created_to=created_to,
        )
        rows_by_user = {int(row._mapping["assignee_id"]): row for row in rows}

        led_teams = await self._teams.list_led_by(current_user.id)
        teams_by_user = self._teams_by_user(led_teams)

        members = await self._users_by_ids(member_ids)
        return [
            self._row_to_user_statistics(user, teams_by_user.get(user.id, []), rows_by_user.get(user.id))
            for user in members
        ]

    async def get_lead_teams_statistics(
        self, current_user: User, query: PeriodQuery
    ) -> list[TeamStatistics]:
        teams = await self._teams.list_led_by(current_user.id)
        return await self._build_teams_statistics(teams, query)

    async def get_my_teams_statistics(
        self, current_user: User, query: PeriodQuery
    ) -> list[TeamStatistics]:
        """Свои задачи сотрудника в разрезе команд, в которых он состоит."""
        created_from, created_to = self._resolve_period(query)
        teams = await self._teams.list_by_user(current_user.id)
        if not teams:
            return []

        rows = await self._stats.aggregate(
            now=self._now(),
            group_by=Task.team_id,
            assignee_ids=[current_user.id],
            team_ids=[team.id for team in teams],
            created_from=created_from,
            created_to=created_to,
        )
        rows_by_team = {int(row._mapping["team_id"]): row for row in rows}
        return [
            self._build_team_statistics(team, self._row_to_summary(rows_by_team.get(team.id)))
            for team in teams
        ]

    async def get_admin_summary(self, query: PeriodQuery) -> StatisticsSummary:
        created_from, created_to = self._resolve_period(query)
        rows = await self._stats.aggregate(
            now=self._now(), created_from=created_from, created_to=created_to
        )
        return self._row_to_summary(rows[0] if rows else None)

    async def get_teams_statistics(self, query: PeriodQuery) -> list[TeamStatistics]:
        teams = await self._teams.list_all()
        return await self._build_teams_statistics(teams, query)

    async def get_all_users_statistics(self, query: PeriodQuery) -> list[UserStatistics]:
        created_from, created_to = self._resolve_period(query)
        users = await self._users.list_all()
        teams = await self._teams.list_all()
        teams_by_user = self._teams_by_user(teams)

        rows = await self._stats.aggregate(
            now=self._now(), group_by=Task.assignee_id, created_from=created_from, created_to=created_to
        )
        rows_by_user = {int(row._mapping["assignee_id"]): row for row in rows}

        return [
            self._row_to_user_statistics(user, teams_by_user.get(user.id, []), rows_by_user.get(user.id))
            for user in users
        ]

    async def get_user_statistics(self, user_id: int, query: PeriodQuery) -> UserStatistics:
        user = await self._users.get_by_id(user_id)
        if user is None:
            raise NotFoundError("Пользователь не найден")

        created_from, created_to = self._resolve_period(query)
        teams = await self._teams.list_all()
        teams_by_user = self._teams_by_user(teams)

        rows = await self._stats.aggregate(
            now=self._now(), assignee_ids=[user_id], created_from=created_from, created_to=created_to
        )
        return self._row_to_user_statistics(user, teams_by_user.get(user.id, []), rows[0] if rows else None)

    @staticmethod
    def _as_aware(value: datetime | None) -> datetime | None:
        """Дата без часового пояса трактуется как UTC."""
        if value is None or value.tzinfo is not None:
            return value
        return value.replace(tzinfo=timezone.utc)

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    def _resolve_period(self, query: PeriodQuery) -> tuple[datetime | None, datetime | None]:
        """Границы периода в UTC. "Текущая неделя"/"текущий месяц" начинаются

        в 00:00 по местному времени клиента (utc_offset_minutes).
        """
        if query.period == PeriodFilter.ALL_TIME:
            return None, None

        client_tz = timezone(timedelta(minutes=query.utc_offset_minutes))
        local_now = datetime.now(client_tz)
        local_midnight = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        if query.period == PeriodFilter.WEEK:
            start = local_midnight - timedelta(days=local_now.weekday())
            return start.astimezone(timezone.utc), None
        if query.period == PeriodFilter.MONTH:
            start = local_midnight.replace(day=1)
            return start.astimezone(timezone.utc), None

        date_from, date_to = self._as_aware(query.date_from), self._as_aware(query.date_to)
        if date_from is None:
            raise BadRequestError("Для произвольного периода необходимо указать date_from")
        if date_from > local_now:
            raise BadRequestError("date_from не может быть позже текущего момента")
        if date_to is not None and date_to < date_from:
            raise BadRequestError("date_to не может быть раньше date_from")
        return date_from, date_to

    def _row_to_summary(self, row: Row[Any] | None) -> StatisticsSummary:
        mapping = row._mapping if row is not None else {}
        total = int(mapping.get("total") or 0)
        status_breakdown = {
            code.value: int(mapping.get(f"status_{code.value}") or 0) for code in TaskStatusCode
        }
        overdue = int(mapping.get("overdue") or 0)
        completed = status_breakdown[TaskStatusCode.DONE.value]

        avg_completion_seconds = mapping.get("avg_completion_seconds")
        avg_completion_hours = (
            float(avg_completion_seconds) / 3600 if avg_completion_seconds is not None else None
        )
        due_with_deadline = int(mapping.get("due_with_deadline") or 0)
        on_time_completed = int(mapping.get("on_time_completed") or 0)
        on_time_completion_rate = (
            self._rate(on_time_completed, due_with_deadline) if due_with_deadline > 0 else None
        )

        return StatisticsSummary(
            total_tasks=total,
            new_tasks=status_breakdown[TaskStatusCode.NEW.value],
            in_progress_tasks=status_breakdown[TaskStatusCode.IN_PROGRESS.value],
            completed_tasks=completed,
            overdue_tasks=overdue,
            cancelled_tasks=status_breakdown[TaskStatusCode.CANCELLED.value],
            completion_rate=self._rate(completed, total),
            overdue_rate=self._rate(overdue, total),
            avg_completion_hours=avg_completion_hours,
            on_time_completion_rate=on_time_completion_rate,
            status_breakdown=status_breakdown,
        )

    def _row_to_user_statistics(
        self, user: User, teams: list[str], row: Row[Any] | None
    ) -> UserStatistics:
        summary = self._row_to_summary(row)
        return UserStatistics(
            user_id=user.id,
            login=user.login,
            email=user.email,
            teams=teams,
            total_tasks=summary.total_tasks,
            new_tasks=summary.new_tasks,
            in_progress_tasks=summary.in_progress_tasks,
            completed_tasks=summary.completed_tasks,
            overdue_tasks=summary.overdue_tasks,
            completion_rate=summary.completion_rate,
            avg_completion_hours=summary.avg_completion_hours,
            on_time_completion_rate=summary.on_time_completion_rate,
        )

    async def _build_teams_statistics(
        self, teams: Sequence[Team], query: PeriodQuery
    ) -> list[TeamStatistics]:
        """Одна строка на команду: задачи с её team_id (нули, если задач нет)."""
        if not teams:
            return []
        created_from, created_to = self._resolve_period(query)
        rows = await self._stats.aggregate(
            now=self._now(),
            group_by=Task.team_id,
            team_ids=[team.id for team in teams],
            created_from=created_from,
            created_to=created_to,
        )
        rows_by_team = {int(row._mapping["team_id"]): row for row in rows}
        return [
            self._build_team_statistics(team, self._row_to_summary(rows_by_team.get(team.id)))
            for team in teams
        ]

    def _build_team_statistics(self, team: Team, summary: StatisticsSummary) -> TeamStatistics:
        return TeamStatistics(
            team_id=team.id,
            team_name=team.name,
            total_tasks=summary.total_tasks,
            new_tasks=summary.new_tasks,
            in_progress_tasks=summary.in_progress_tasks,
            completed_tasks=summary.completed_tasks,
            overdue_tasks=summary.overdue_tasks,
            completion_rate=summary.completion_rate,
            overdue_rate=summary.overdue_rate,
            avg_completion_hours=summary.avg_completion_hours,
            on_time_completion_rate=summary.on_time_completion_rate,
            status_breakdown=summary.status_breakdown,
        )

    def _teams_by_user(self, teams: Sequence[Team]) -> dict[int, list[str]]:
        """Команды каждого пользователя (Team.members уже включает тимлида)."""
        teams_by_user: dict[int, list[str]] = {}
        for team in teams:
            for member in team.members:
                teams_by_user.setdefault(member.id, []).append(team.name)
        return teams_by_user

    async def _users_by_ids(self, user_ids: list[int]) -> list[User]:
        users = await self._users.list_all()
        wanted = set(user_ids)
        return [user for user in users if user.id in wanted]

    @staticmethod
    def _rate(part: int, total: int) -> float:
        if total <= 0:
            return 0.0
        return round(part / total * 100, 1)

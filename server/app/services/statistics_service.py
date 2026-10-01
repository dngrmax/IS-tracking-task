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
from app.schemas.statistics import PeriodFilter, StatisticsSummary, TeamStatistics, UserStatistics


class StatisticsService:
    """Статистика выполнения задач: свои задачи (любая роль), команда

    (TEAM_LEAD — только своя, через ту же membership-модель, что и
    TaskService), вся система (ADMIN). Здесь же — разрешение фильтра периода
    в конкретные границы дат и превращение "сырых" агрегатов репозитория в
    DTO. Проверки роли остаются на уровне endpoint (require_roles) — здесь
    для TEAM_LEAD-сценариев физически невозможно запросить чужую команду,
    так как множество assignee_ids всегда строится из current_user.id.

    Тимлид может руководить несколькими командами, а сотрудник может состоять
    в нескольких командах — поэтому помимо объединённых get_team_statistics/
    get_my_statistics есть отдельные разрезы по каждой команде:
    get_lead_teams_statistics (команды тимлида по отдельности, как в
    админ-панели) и get_my_teams_statistics (свои задачи сотрудника в разрезе
    по их team_id).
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

    async def get_my_statistics(
        self,
        current_user: User,
        period: PeriodFilter,
        date_from: datetime | None,
        date_to: datetime | None,
    ) -> StatisticsSummary:
        created_from, created_to = self._resolve_period(period, date_from, date_to)
        now = datetime.now(timezone.utc)
        rows = await self._stats.aggregate(
            now=now, assignee_ids=[current_user.id], created_from=created_from, created_to=created_to
        )
        return self._row_to_summary(rows[0] if rows else None)

    async def get_team_statistics(
        self,
        current_user: User,
        period: PeriodFilter,
        date_from: datetime | None,
        date_to: datetime | None,
    ) -> StatisticsSummary:
        created_from, created_to = self._resolve_period(period, date_from, date_to)
        now = datetime.now(timezone.utc)
        assignee_ids = await self._teams.list_member_user_ids_for_lead(current_user.id)
        assignee_ids = list({*assignee_ids, current_user.id})
        rows = await self._stats.aggregate(
            now=now, assignee_ids=assignee_ids, created_from=created_from, created_to=created_to
        )
        return self._row_to_summary(rows[0] if rows else None)

    async def get_team_users_statistics(
        self,
        current_user: User,
        period: PeriodFilter,
        date_from: datetime | None,
        date_to: datetime | None,
    ) -> list[UserStatistics]:
        created_from, created_to = self._resolve_period(period, date_from, date_to)
        now = datetime.now(timezone.utc)
        member_ids = await self._teams.list_member_user_ids_for_lead(current_user.id)
        if not member_ids:
            return []

        rows = await self._stats.aggregate(
            now=now,
            group_by=Task.assignee_id,
            assignee_ids=member_ids,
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
        self,
        current_user: User,
        period: PeriodFilter,
        date_from: datetime | None,
        date_to: datetime | None,
    ) -> list[TeamStatistics]:
        created_from, created_to = self._resolve_period(period, date_from, date_to)
        teams = await self._teams.list_led_by(current_user.id)
        return await self._build_teams_statistics(teams, created_from, created_to)

    async def get_my_teams_statistics(
        self,
        current_user: User,
        period: PeriodFilter,
        date_from: datetime | None,
        date_to: datetime | None,
    ) -> list[TeamStatistics]:
        created_from, created_to = self._resolve_period(period, date_from, date_to)
        teams = await self._teams.list_by_user(current_user.id)
        if not teams:
            return []

        now = datetime.now(timezone.utc)
        rows = await self._stats.aggregate(
            now=now,
            group_by=Task.team_id,
            assignee_ids=[current_user.id],
            created_from=created_from,
            created_to=created_to,
        )
        rows_by_team = {
            int(row._mapping["team_id"]): row for row in rows if row._mapping["team_id"] is not None
        }
        return [
            self._build_team_statistics(team, self._row_to_summary(rows_by_team.get(team.id)))
            for team in teams
        ]

    async def get_admin_summary(
        self, period: PeriodFilter, date_from: datetime | None, date_to: datetime | None
    ) -> StatisticsSummary:
        created_from, created_to = self._resolve_period(period, date_from, date_to)
        now = datetime.now(timezone.utc)
        rows = await self._stats.aggregate(now=now, created_from=created_from, created_to=created_to)
        return self._row_to_summary(rows[0] if rows else None)

    async def get_teams_statistics(
        self, period: PeriodFilter, date_from: datetime | None, date_to: datetime | None
    ) -> list[TeamStatistics]:
        created_from, created_to = self._resolve_period(period, date_from, date_to)
        teams = await self._teams.list_all()
        return await self._build_teams_statistics(teams, created_from, created_to)

    async def get_all_users_statistics(
        self, period: PeriodFilter, date_from: datetime | None, date_to: datetime | None
    ) -> list[UserStatistics]:
        created_from, created_to = self._resolve_period(period, date_from, date_to)
        now = datetime.now(timezone.utc)
        users = await self._users.list_all()
        teams = await self._teams.list_all()
        teams_by_user = self._teams_by_user(teams)

        rows = await self._stats.aggregate(
            now=now, group_by=Task.assignee_id, created_from=created_from, created_to=created_to
        )
        rows_by_user = {int(row._mapping["assignee_id"]): row for row in rows}

        return [
            self._row_to_user_statistics(user, teams_by_user.get(user.id, []), rows_by_user.get(user.id))
            for user in users
        ]

    async def get_user_statistics(
        self,
        user_id: int,
        period: PeriodFilter,
        date_from: datetime | None,
        date_to: datetime | None,
    ) -> UserStatistics:
        user = await self._users.get_by_id(user_id)
        if user is None:
            raise NotFoundError("Пользователь не найден")

        created_from, created_to = self._resolve_period(period, date_from, date_to)
        now = datetime.now(timezone.utc)
        teams = await self._teams.list_all()
        teams_by_user = self._teams_by_user(teams)

        rows = await self._stats.aggregate(
            now=now, assignee_ids=[user_id], created_from=created_from, created_to=created_to
        )
        return self._row_to_user_statistics(user, teams_by_user.get(user.id, []), rows[0] if rows else None)

    def _resolve_period(
        self, period: PeriodFilter, date_from: datetime | None, date_to: datetime | None
    ) -> tuple[datetime | None, datetime | None]:
        if period == PeriodFilter.ALL_TIME:
            return None, None

        now = datetime.now(timezone.utc)
        if period == PeriodFilter.WEEK:
            start = (now - timedelta(days=now.weekday())).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            return start, None
        if period == PeriodFilter.MONTH:
            start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            return start, None

        if date_from is None:
            raise BadRequestError("Для произвольного периода необходимо указать date_from")
        if date_from.date() > now.date():
            raise BadRequestError("date_from не может быть позже сегодняшней даты")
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
        self, teams: Sequence[Team], created_from: datetime | None, created_to: datetime | None
    ) -> list[TeamStatistics]:
        now = datetime.now(timezone.utc)
        result: list[TeamStatistics] = []
        for team in teams:
            assignee_ids = list({team.team_lead_id, *[member.id for member in team.members]})
            rows = await self._stats.aggregate(
                now=now, assignee_ids=assignee_ids, created_from=created_from, created_to=created_to
            )
            summary = self._row_to_summary(rows[0] if rows else None)
            result.append(self._build_team_statistics(team, summary))
        return result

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

    def _teams_by_user(self, teams: Sequence[Any]) -> dict[int, list[str]]:
        teams_by_user: dict[int, list[str]] = {}
        for team in teams:
            teams_by_user.setdefault(team.team_lead_id, []).append(team.name)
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

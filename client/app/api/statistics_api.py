from __future__ import annotations

from datetime import datetime
from typing import cast

from app.api.http_client import HttpClient
from app.models.dto import (
    JsonObject,
    PeriodFilter,
    StatisticsSummaryDto,
    TeamStatisticsDto,
    UserStatisticsDto,
)


class StatisticsApi:
    """Статистика выполнения задач: сервер уже отдаёт готовые агрегаты —

    клиент только собирает параметры периода и разбирает ответ в DTO,
    никаких вычислений здесь нет.
    """

    def __init__(self, http_client: HttpClient) -> None:
        self._http = http_client

    def get_my_statistics(
        self,
        period: PeriodFilter = PeriodFilter.ALL_TIME,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> StatisticsSummaryDto:
        body = cast(JsonObject, self._http.get("/statistics/me", params=_params(period, date_from, date_to)))
        return StatisticsSummaryDto.from_dict(body)

    def get_my_teams_statistics(
        self,
        period: PeriodFilter = PeriodFilter.ALL_TIME,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> list[TeamStatisticsDto]:
        body = cast(
            list[object],
            self._http.get("/statistics/me/teams", params=_params(period, date_from, date_to)),
        )
        return [TeamStatisticsDto.from_dict(cast(JsonObject, item)) for item in body]

    def get_team_statistics(
        self,
        period: PeriodFilter = PeriodFilter.ALL_TIME,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> StatisticsSummaryDto:
        body = cast(
            JsonObject, self._http.get("/statistics/team", params=_params(period, date_from, date_to))
        )
        return StatisticsSummaryDto.from_dict(body)

    def get_team_users_statistics(
        self,
        period: PeriodFilter = PeriodFilter.ALL_TIME,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> list[UserStatisticsDto]:
        body = cast(
            list[object],
            self._http.get("/statistics/team/users", params=_params(period, date_from, date_to)),
        )
        return [UserStatisticsDto.from_dict(cast(JsonObject, item)) for item in body]

    def get_lead_teams_statistics(
        self,
        period: PeriodFilter = PeriodFilter.ALL_TIME,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> list[TeamStatisticsDto]:
        body = cast(
            list[object],
            self._http.get("/statistics/team/teams", params=_params(period, date_from, date_to)),
        )
        return [TeamStatisticsDto.from_dict(cast(JsonObject, item)) for item in body]

    def get_admin_summary(
        self,
        period: PeriodFilter = PeriodFilter.ALL_TIME,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> StatisticsSummaryDto:
        body = cast(
            JsonObject, self._http.get("/statistics/admin", params=_params(period, date_from, date_to))
        )
        return StatisticsSummaryDto.from_dict(body)

    def get_teams_statistics(
        self,
        period: PeriodFilter = PeriodFilter.ALL_TIME,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> list[TeamStatisticsDto]:
        body = cast(
            list[object],
            self._http.get("/statistics/admin/teams", params=_params(period, date_from, date_to)),
        )
        return [TeamStatisticsDto.from_dict(cast(JsonObject, item)) for item in body]

    def get_all_users_statistics(
        self,
        period: PeriodFilter = PeriodFilter.ALL_TIME,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> list[UserStatisticsDto]:
        body = cast(
            list[object],
            self._http.get("/statistics/admin/users", params=_params(period, date_from, date_to)),
        )
        return [UserStatisticsDto.from_dict(cast(JsonObject, item)) for item in body]

    def get_user_statistics(
        self,
        user_id: int,
        period: PeriodFilter = PeriodFilter.ALL_TIME,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> UserStatisticsDto:
        body = cast(
            JsonObject,
            self._http.get(
                f"/statistics/admin/users/{user_id}", params=_params(period, date_from, date_to)
            ),
        )
        return UserStatisticsDto.from_dict(body)


def _params(
    period: PeriodFilter, date_from: datetime | None, date_to: datetime | None
) -> dict[str, str]:
    params = {"period": period.value, "utc_offset_minutes": str(_local_utc_offset_minutes())}
    if date_from is not None:
        params["date_from"] = date_from.isoformat()
    if date_to is not None:
        params["date_to"] = date_to.isoformat()
    return params


def _local_utc_offset_minutes() -> int:
    """Смещение часового пояса компьютера: сервер считает начало "текущей

    недели/месяца" по местному времени пользователя.
    """
    offset = datetime.now().astimezone().utcoffset()
    return int(offset.total_seconds() // 60) if offset is not None else 0

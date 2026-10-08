from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.dependencies import get_current_user, get_statistics_service, require_roles
from app.models.enums import RoleCode
from app.models.user import User
from app.schemas.statistics import PeriodQuery, StatisticsSummary, TeamStatistics, UserStatistics
from app.services.statistics_service import StatisticsService

router = APIRouter(prefix="/statistics", tags=["statistics"])

team_lead_only = require_roles(RoleCode.TEAM_LEAD)
admin_only = require_roles(RoleCode.ADMIN)

# period, date_from, date_to, utc_offset_minutes — общие query-параметры всех маршрутов.
Period = Annotated[PeriodQuery, Query()]


@router.get("/me", response_model=StatisticsSummary)
async def get_my_statistics(
    query: Period,
    current_user: User = Depends(get_current_user),
    service: StatisticsService = Depends(get_statistics_service),
) -> StatisticsSummary:
    return await service.get_my_statistics(current_user, query)


@router.get("/me/teams", response_model=list[TeamStatistics])
async def get_my_teams_statistics(
    query: Period,
    current_user: User = Depends(get_current_user),
    service: StatisticsService = Depends(get_statistics_service),
) -> list[TeamStatistics]:
    return await service.get_my_teams_statistics(current_user, query)


@router.get("/team", response_model=StatisticsSummary, dependencies=[Depends(team_lead_only)])
async def get_team_statistics(
    query: Period,
    current_user: User = Depends(get_current_user),
    service: StatisticsService = Depends(get_statistics_service),
) -> StatisticsSummary:
    return await service.get_team_statistics(current_user, query)


@router.get(
    "/team/users", response_model=list[UserStatistics], dependencies=[Depends(team_lead_only)]
)
async def get_team_users_statistics(
    query: Period,
    current_user: User = Depends(get_current_user),
    service: StatisticsService = Depends(get_statistics_service),
) -> list[UserStatistics]:
    return await service.get_team_users_statistics(current_user, query)


@router.get(
    "/team/teams", response_model=list[TeamStatistics], dependencies=[Depends(team_lead_only)]
)
async def get_lead_teams_statistics(
    query: Period,
    current_user: User = Depends(get_current_user),
    service: StatisticsService = Depends(get_statistics_service),
) -> list[TeamStatistics]:
    return await service.get_lead_teams_statistics(current_user, query)


@router.get("/admin", response_model=StatisticsSummary, dependencies=[Depends(admin_only)])
async def get_admin_statistics(
    query: Period,
    service: StatisticsService = Depends(get_statistics_service),
) -> StatisticsSummary:
    return await service.get_admin_summary(query)


@router.get(
    "/admin/teams", response_model=list[TeamStatistics], dependencies=[Depends(admin_only)]
)
async def get_admin_teams_statistics(
    query: Period,
    service: StatisticsService = Depends(get_statistics_service),
) -> list[TeamStatistics]:
    return await service.get_teams_statistics(query)


@router.get(
    "/admin/users", response_model=list[UserStatistics], dependencies=[Depends(admin_only)]
)
async def get_admin_users_statistics(
    query: Period,
    service: StatisticsService = Depends(get_statistics_service),
) -> list[UserStatistics]:
    return await service.get_all_users_statistics(query)


@router.get(
    "/admin/users/{user_id}", response_model=UserStatistics, dependencies=[Depends(admin_only)]
)
async def get_admin_user_statistics(
    user_id: int,
    query: Period,
    service: StatisticsService = Depends(get_statistics_service),
) -> UserStatistics:
    return await service.get_user_statistics(user_id, query)

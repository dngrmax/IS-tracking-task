from fastapi import APIRouter, Depends, status

from app.core.dependencies import get_current_user, get_team_service, require_roles
from app.models.enums import RoleCode
from app.models.team import Team
from app.models.user import User
from app.schemas.team import TeamCreate, TeamMemberAdd, TeamRead, TeamUpdate
from app.services.team_service import TeamService

router = APIRouter(prefix="/teams", tags=["teams"])

admin_only = require_roles(RoleCode.ADMIN)
admin_or_team_lead = require_roles(RoleCode.ADMIN, RoleCode.TEAM_LEAD)


@router.get("", response_model=list[TeamRead], dependencies=[Depends(admin_or_team_lead)])
async def list_teams(
    current_user: User = Depends(get_current_user),
    team_service: TeamService = Depends(get_team_service),
) -> list[Team]:
    """ADMIN видит все команды. TEAM_LEAD — только те, которыми руководит сам

    (нужно, например, чтобы заполнить список исполнителей при создании задачи).
    """
    return await team_service.list_teams(current_user)


@router.get("/mine", response_model=list[TeamRead])
async def list_my_teams(
    current_user: User = Depends(get_current_user),
    team_service: TeamService = Depends(get_team_service),
) -> list[Team]:
    """Команды текущего пользователя как участника — доступно любой роли

    (в т.ч. WORKER, у которого нет доступа к GET /teams).
    """
    return await team_service.list_my_teams(current_user)


@router.get("/{team_id}", response_model=TeamRead, dependencies=[Depends(admin_or_team_lead)])
async def get_team(
    team_id: int,
    current_user: User = Depends(get_current_user),
    team_service: TeamService = Depends(get_team_service),
) -> Team:
    return await team_service.get_team(current_user, team_id)


@router.post(
    "",
    response_model=TeamRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(admin_only)],
)
async def create_team(
    data: TeamCreate,
    current_user: User = Depends(get_current_user),
    team_service: TeamService = Depends(get_team_service),
) -> Team:
    return await team_service.create_team(current_user, data)


@router.patch("/{team_id}", response_model=TeamRead, dependencies=[Depends(admin_only)])
async def update_team(
    team_id: int,
    data: TeamUpdate,
    current_user: User = Depends(get_current_user),
    team_service: TeamService = Depends(get_team_service),
) -> Team:
    return await team_service.update_team(current_user, team_id, data)


@router.delete(
    "/{team_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(admin_only)]
)
async def delete_team(
    team_id: int,
    current_user: User = Depends(get_current_user),
    team_service: TeamService = Depends(get_team_service),
) -> None:
    await team_service.delete_team(current_user, team_id)


@router.post(
    "/{team_id}/members",
    response_model=TeamRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(admin_only)],
)
async def add_member(
    team_id: int,
    data: TeamMemberAdd,
    current_user: User = Depends(get_current_user),
    team_service: TeamService = Depends(get_team_service),
) -> Team:
    return await team_service.add_member(current_user, team_id, data.user_id)


@router.delete(
    "/{team_id}/members/{user_id}", response_model=TeamRead, dependencies=[Depends(admin_only)]
)
async def remove_member(
    team_id: int,
    user_id: int,
    current_user: User = Depends(get_current_user),
    team_service: TeamService = Depends(get_team_service),
) -> Team:
    return await team_service.remove_member(current_user, team_id, user_id)

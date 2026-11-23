from fastapi import APIRouter, Depends

from app.core.dependencies import get_current_user, get_user_service, require_roles
from app.models.enums import RoleCode
from app.models.user import User, UserStatus
from app.schemas.user import UserRead, UserUpdateByAdmin
from app.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["users"])

admin_only = require_roles(RoleCode.ADMIN)


@router.get("", response_model=list[UserRead], dependencies=[Depends(admin_only)])
async def list_users(
    status_filter: UserStatus | None = None,
    user_service: UserService = Depends(get_user_service),
) -> list[User]:
    return await user_service.list_users(status=status_filter)


@router.get("/pending", response_model=list[UserRead], dependencies=[Depends(admin_only)])
async def list_pending_users(
    user_service: UserService = Depends(get_user_service),
) -> list[User]:
    return await user_service.list_pending()


@router.get("/{user_id}", response_model=UserRead, dependencies=[Depends(admin_only)])
async def get_user(
    user_id: int,
    user_service: UserService = Depends(get_user_service),
) -> User:
    return await user_service.get_user(user_id)


@router.patch("/{user_id}", response_model=UserRead, dependencies=[Depends(admin_only)])
async def update_user(
    user_id: int,
    data: UserUpdateByAdmin,
    user_service: UserService = Depends(get_user_service),
    current_user: User = Depends(get_current_user),
) -> User:
    return await user_service.update_user(user_id, data, current_user.id)


@router.post("/{user_id}/approve", response_model=UserRead, dependencies=[Depends(admin_only)])
async def approve_user(
    user_id: int,
    user_service: UserService = Depends(get_user_service),
    current_user: User = Depends(get_current_user),
) -> User:
    return await user_service.approve_registration(user_id, current_user.id)


@router.post("/{user_id}/reject", response_model=UserRead, dependencies=[Depends(admin_only)])
async def reject_user(
    user_id: int,
    user_service: UserService = Depends(get_user_service),
    current_user: User = Depends(get_current_user),
) -> User:
    return await user_service.reject_registration(user_id, current_user.id)


@router.delete("/{user_id}", response_model=UserRead, dependencies=[Depends(admin_only)])
async def deactivate_user(
    user_id: int,
    user_service: UserService = Depends(get_user_service),
    current_user: User = Depends(get_current_user),
) -> User:
    return await user_service.deactivate_user(user_id, current_user.id)


@router.post("/{user_id}/reactivate", response_model=UserRead, dependencies=[Depends(admin_only)])
async def reactivate_user(
    user_id: int,
    user_service: UserService = Depends(get_user_service),
    current_user: User = Depends(get_current_user),
) -> User:
    return await user_service.reactivate_user(user_id, current_user.id)

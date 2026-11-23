from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.db.session import get_db_session
from app.models.enums import RoleCode
from app.models.user import User
from app.repositories.role_repository import RoleRepository
from app.repositories.audit_log_repository import AuditLogRepository
from app.repositories.statistics_repository import StatisticsRepository
from app.repositories.task_repository import TaskRepository
from app.repositories.task_status_repository import TaskStatusRepository
from app.repositories.team_repository import TeamRepository
from app.repositories.user_repository import UserRepository
from app.services.auth_service import AuthService
from app.services.statistics_service import StatisticsService
from app.services.task_service import TaskService
from app.services.team_service import TeamService
from app.services.user_service import UserService
from app.websocket.manager import ConnectionManager, connection_manager


def get_connection_manager() -> ConnectionManager:
    return connection_manager


def get_auth_service(
    db: AsyncSession = Depends(get_db_session),
    manager: ConnectionManager = Depends(get_connection_manager),
) -> AuthService:
    return AuthService(UserRepository(db), RoleRepository(db), AuditLogRepository(db), manager)


def get_user_service(
    db: AsyncSession = Depends(get_db_session),
    manager: ConnectionManager = Depends(get_connection_manager),
) -> UserService:
    return UserService(
        UserRepository(db), RoleRepository(db), TeamRepository(db), AuditLogRepository(db), manager
    )


def get_task_service(
    db: AsyncSession = Depends(get_db_session),
    manager: ConnectionManager = Depends(get_connection_manager),
) -> TaskService:
    return TaskService(
        TaskRepository(db), UserRepository(db), TaskStatusRepository(db), TeamRepository(db),
        AuditLogRepository(db), manager
    )


def get_team_service(db: AsyncSession = Depends(get_db_session)) -> TeamService:
    return TeamService(TeamRepository(db), UserRepository(db), AuditLogRepository(db))


def get_statistics_service(db: AsyncSession = Depends(get_db_session)) -> StatisticsService:
    return StatisticsService(StatisticsRepository(db), TeamRepository(db), UserRepository(db))


async def get_current_user(
    request: Request,
    auth_service: AuthService = Depends(get_auth_service),
) -> User:
    token = request.cookies.get(settings.cookie_name)
    if not token:
        raise UnauthorizedError("Не авторизован")
    return await auth_service.get_current_user(token)


def require_roles(*allowed: RoleCode) -> Callable[..., Coroutine[Any, Any, User]]:
    allowed_codes = {role.value for role in allowed}

    async def checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role.code not in allowed_codes:
            raise ForbiddenError("Недостаточно прав для выполнения операции")
        return current_user

    return checker

from app.core.exceptions import BadRequestError, NotFoundError
from app.core.logging import get_logger
from app.models.user import User, UserStatus
from app.repositories.role_repository import RoleRepository
from app.repositories.user_repository import UserRepository
from app.schemas.user import UserRead, UserUpdateByAdmin
from app.schemas.ws import (
    UserEventData,
    UserRegistrationApprovedEvent,
    UserRegistrationRejectedEvent,
)
from app.websocket.manager import ConnectionManager

logger = get_logger(__name__)


class UserService:
    """Административные операции над пользователями.

    Доступ на уровне роли (только ADMIN) проверяется зависимостью FastAPI
    (require_roles) на уровне endpoint — здесь проверяются только
    бизнес-правила, зависящие от состояния данных.
    """

    def __init__(
        self,
        user_repository: UserRepository,
        role_repository: RoleRepository,
        connection_manager: ConnectionManager,
    ) -> None:
        self._users = user_repository
        self._roles = role_repository
        self._ws = connection_manager

    async def list_users(self, status: UserStatus | None = None) -> list[User]:
        return await self._users.list_all(status=status)

    async def list_pending(self) -> list[User]:
        return await self._users.list_all(status=UserStatus.PENDING)

    async def get_user(self, user_id: int) -> User:
        user = await self._users.get_by_id(user_id)
        if user is None:
            raise NotFoundError("Пользователь не найден")
        return user

    async def approve_registration(self, user_id: int) -> User:
        user = await self.get_user(user_id)
        if user.status != UserStatus.PENDING:
            raise BadRequestError("Регистрация уже была обработана")

        user.status = UserStatus.APPROVED
        await self._users.commit()
        await self._users.refresh(user)

        logger.info("Регистрация подтверждена: login=%s", user.login)
        event = UserRegistrationApprovedEvent(data=UserEventData(user=UserRead.model_validate(user)))
        await self._ws.send_to_user(user.id, event.model_dump(mode="json"))
        return user

    async def reject_registration(self, user_id: int) -> User:
        user = await self.get_user(user_id)
        if user.status != UserStatus.PENDING:
            raise BadRequestError("Регистрация уже была обработана")

        user.status = UserStatus.REJECTED
        await self._users.commit()
        await self._users.refresh(user)

        logger.info("Регистрация отклонена: login=%s", user.login)
        event = UserRegistrationRejectedEvent(data=UserEventData(user=UserRead.model_validate(user)))
        await self._ws.send_to_user(user.id, event.model_dump(mode="json"))
        return user

    async def update_user(self, user_id: int, data: UserUpdateByAdmin, current_user_id: int) -> User:
        user = await self.get_user(user_id)
        fields_set = data.model_fields_set

        if "role_code" in fields_set and data.role_code is not None:
            role = await self._roles.get_by_code(data.role_code)
            if role is None:
                raise NotFoundError("Роль не найдена")
            user.role_id = role.id

        if "is_active" in fields_set and data.is_active is not None:
            if data.is_active is False and user_id == current_user_id:
                raise BadRequestError("Нельзя деактивировать самого себя")
            user.is_active = data.is_active

        await self._users.commit()
        await self._users.refresh(user)
        logger.info("Пользователь обновлён администратором: login=%s", user.login)
        return user

    async def deactivate_user(self, user_id: int, current_user_id: int) -> User:
        if user_id == current_user_id:
            raise BadRequestError("Нельзя деактивировать самого себя")

        user = await self.get_user(user_id)
        user.is_active = False
        await self._users.commit()
        await self._users.refresh(user)
        logger.info("Пользователь деактивирован: login=%s", user.login)
        return user

    async def reactivate_user(self, user_id: int) -> User:
        user = await self.get_user(user_id)
        user.is_active = True
        await self._users.commit()
        await self._users.refresh(user)
        logger.info("Пользователь активирован: login=%s", user.login)
        return user

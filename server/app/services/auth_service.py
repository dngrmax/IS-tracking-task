from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, UnauthorizedError
from app.core.logging import get_logger
from app.core.security import create_access_token, decode_access_token, hash_password, verify_password
from app.models.enums import RoleCode, UserStatusCode
from app.models.user import User
from app.repositories.role_repository import RoleRepository
from app.repositories.user_repository import UserRepository
from app.repositories.user_status_repository import UserStatusRepository
from app.schemas.auth import RegisterRequest, RegisterResponse
from app.schemas.user import UserRead
from app.schemas.ws import UserEventData, UserRegistrationPendingEvent
from app.websocket.manager import ConnectionManager

logger = get_logger(__name__)


class AuthService:
    def __init__(
        self,
        user_repository: UserRepository,
        role_repository: RoleRepository,
        statuses: UserStatusRepository,
        connection_manager: ConnectionManager,
    ) -> None:
        self._users = user_repository
        self._roles = role_repository
        self._statuses = statuses
        self._ws = connection_manager

    async def register(self, data: RegisterRequest) -> RegisterResponse:
        if await self._users.get_by_login(data.login) is not None:
            raise ConflictError("Пользователь с таким логином уже существует")
        if await self._users.get_by_email(data.email) is not None:
            raise ConflictError("Пользователь с таким email уже существует")

        worker_role = await self._roles.get_by_code(RoleCode.WORKER)
        if worker_role is None:
            raise NotFoundError("Роль WORKER не найдена — проверьте миграции/seed данных")

        user = User(
            email=data.email,
            login=data.login,
            password_hash=hash_password(data.password),
            role_id=worker_role.id,
            registration_status=await self._statuses.get_by_code(UserStatusCode.PENDING),
        )
        self._users.add(user)
        await self._users.flush()
        await self._users.commit()
        await self._users.refresh(user)

        logger.info("Новая регистрация ожидает подтверждения: login=%s", user.login)

        admin_ids = await self._users.list_ids_by_role_code(RoleCode.ADMIN)
        event = UserRegistrationPendingEvent(data=UserEventData(user=UserRead.model_validate(user)))
        await self._ws.send_to_users(admin_ids, event.model_dump(mode="json"))

        return RegisterResponse()

    async def authenticate(self, login: str, password: str) -> User:
        user = await self._users.get_by_login(login)
        if user is None or not verify_password(password, user.password_hash):
            logger.info("Неудачная попытка входа: login=%s", login)
            raise UnauthorizedError("Неверный логин или пароль")

        if user.status == UserStatusCode.PENDING:
            raise ForbiddenError("Регистрация ещё не подтверждена администратором")
        if user.status == UserStatusCode.REJECTED:
            raise ForbiddenError("Регистрация отклонена администратором")
        if not user.is_active:
            raise ForbiddenError("Учётная запись деактивирована")

        logger.info("Успешный вход: login=%s", login)
        return user

    def issue_token(self, user: User) -> str:
        return create_access_token(user.id)

    async def get_current_user(self, token: str) -> User:
        payload = decode_access_token(token)
        user = await self._users.get_by_id(payload.user_id)
        if user is None:
            raise UnauthorizedError("Пользователь не найден")
        if not user.is_active:
            raise ForbiddenError("Учётная запись деактивирована")
        return user

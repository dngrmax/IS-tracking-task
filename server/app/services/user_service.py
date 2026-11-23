from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.logging import get_logger
from app.models.enums import RoleCode
from app.models.user import User, UserStatus
from app.repositories.role_repository import RoleRepository
from app.repositories.audit_log_repository import AuditLogRepository
from app.repositories.team_repository import TeamRepository
from app.repositories.user_repository import UserRepository
from app.schemas.user import UserRead, UserUpdateByAdmin
from app.schemas.ws import (
    UserEventData,
    UserRegistrationApprovedEvent,
    UserRegistrationRejectedEvent,
    UserUpdatedEvent,
)
from app.websocket.manager import ConnectionManager

logger = get_logger(__name__)


class UserService:
    """Административные операции над пользователями.

    Доступ на уровне роли (только ADMIN) проверяется зависимостью FastAPI
    (require_roles) на уровне endpoint — здесь проверяются только
    бизнес-правила, зависящие от состояния данных:

    - администратор в системе ровно один: роль ADMIN назначить нельзя
      (дополнительно это гарантирует триггер БД, см. models/user.py), а сам
      администратор не может менять собственную роль и деактивировать себя;
    - тимлида, руководящего командами, нельзя понизить или деактивировать,
      пока в этих командах не сменён тимлид.

    Изменения учётных записей рассылаются по WebSocket всем администраторам,
    а смена роли/активности — ещё и самому пользователю.
    """

    def __init__(
        self,
        user_repository: UserRepository,
        role_repository: RoleRepository,
        team_repository: TeamRepository,
        audit_log_repository: AuditLogRepository,
        connection_manager: ConnectionManager,
    ) -> None:
        self._users = user_repository
        self._roles = role_repository
        self._teams = team_repository
        self._audit = audit_log_repository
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

    async def approve_registration(self, user_id: int, current_user_id: int) -> User:
        """Подтвердить можно и ожидающую, и ранее отклонённую заявку."""
        user = await self.get_user(user_id)
        if user.status == UserStatus.APPROVED:
            raise BadRequestError("Регистрация уже подтверждена")

        user.status = UserStatus.APPROVED
        self._audit.add(
            actor_id=current_user_id,
            action="USER_REGISTRATION_APPROVED",
            entity_type="user",
            entity_id=user.id,
            details=None,
        )
        await self._users.commit()
        await self._users.refresh(user)

        logger.info("Регистрация подтверждена: login=%s", user.login)
        await self._notify_admins(UserRegistrationApprovedEvent, user)
        return user

    async def reject_registration(self, user_id: int, current_user_id: int) -> User:
        user = await self.get_user(user_id)
        if user.status != UserStatus.PENDING:
            raise BadRequestError("Отклонить можно только заявку, ожидающую подтверждения")

        user.status = UserStatus.REJECTED
        self._audit.add(
            actor_id=current_user_id,
            action="USER_REGISTRATION_REJECTED",
            entity_type="user",
            entity_id=user.id,
            details=None,
        )
        await self._users.commit()
        await self._users.refresh(user)

        logger.info("Регистрация отклонена: login=%s", user.login)
        await self._notify_admins(UserRegistrationRejectedEvent, user)
        return user

    async def update_user(self, user_id: int, data: UserUpdateByAdmin, current_user_id: int) -> User:
        user = await self.get_user(user_id)
        fields_set = data.model_fields_set

        if "role_code" in fields_set and data.role_code is not None:
            await self._ensure_role_change_allowed(user, data.role_code, current_user_id)
            role = await self._roles.get_by_code(data.role_code)
            if role is None:
                raise NotFoundError("Роль не найдена")
            user.role_id = role.id

        if "is_active" in fields_set and data.is_active is not None:
            if data.is_active is False:
                await self._ensure_deactivation_allowed(user, current_user_id)
            user.is_active = data.is_active

        return await self._save_and_notify(
            user, current_user_id, "USER_UPDATED", "Пользователь обновлён администратором"
        )

    async def deactivate_user(self, user_id: int, current_user_id: int) -> User:
        user = await self.get_user(user_id)
        await self._ensure_deactivation_allowed(user, current_user_id)
        user.is_active = False
        return await self._save_and_notify(
            user, current_user_id, "USER_DEACTIVATED", "Пользователь деактивирован"
        )

    async def reactivate_user(self, user_id: int, current_user_id: int) -> User:
        user = await self.get_user(user_id)
        user.is_active = True
        return await self._save_and_notify(
            user, current_user_id, "USER_REACTIVATED", "Пользователь активирован"
        )

    async def _ensure_role_change_allowed(
        self, user: User, new_role: RoleCode, current_user_id: int
    ) -> None:
        current_role = user.role.code
        if current_role == new_role.value:
            return
        if new_role == RoleCode.ADMIN:
            raise ConflictError("Администратор в системе может быть только один — роль ADMIN назначить нельзя")
        if user.id == current_user_id:
            raise BadRequestError("Нельзя изменить собственную роль")
        if current_role == RoleCode.TEAM_LEAD.value:
            await self._ensure_leads_no_teams(user, "Нельзя понизить тимлида")

    async def _ensure_deactivation_allowed(self, user: User, current_user_id: int) -> None:
        if user.id == current_user_id:
            raise BadRequestError("Нельзя деактивировать самого себя")
        await self._ensure_leads_no_teams(user, "Нельзя деактивировать тимлида")

    async def _ensure_leads_no_teams(self, user: User, action: str) -> None:
        team_names = await self._teams.list_led_team_names(user.id)
        if team_names:
            names = ", ".join(f"«{name}»" for name in team_names)
            raise ConflictError(f"{action}, пока он руководит командами: {names}. Сначала смените тимлида")

    async def _save_and_notify(
        self, user: User, actor_id: int, action: str, log_message: str
    ) -> User:
        self._audit.add(
            actor_id=actor_id,
            action=action,
            entity_type="user",
            entity_id=user.id,
            details=None,
        )
        await self._users.commit()
        await self._users.refresh(user)
        logger.info("%s: login=%s", log_message, user.login)

        event = UserUpdatedEvent(data=UserEventData(user=UserRead.model_validate(user)))
        admin_ids = await self._users.list_ids_by_role_code(RoleCode.ADMIN)
        await self._ws.send_to_users(list({*admin_ids, user.id}), event.model_dump(mode="json"))
        if not user.is_active:
            # Деактивация блокирует доступ сразу, а не при следующем переподключении.
            await self._ws.disconnect_user(user.id)
        return user

    async def _notify_admins(self, event_cls: type, user: User) -> None:
        """Решение по заявке получают администраторы: сам пользователь до

        подтверждения войти не может и, значит, не может быть подключён по WS.
        """
        event = event_cls(data=UserEventData(user=UserRead.model_validate(user)))
        admin_ids = await self._users.list_ids_by_role_code(RoleCode.ADMIN)
        await self._ws.send_to_users(admin_ids, event.model_dump(mode="json"))

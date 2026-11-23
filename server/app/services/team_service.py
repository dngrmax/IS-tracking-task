from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.core.logging import get_logger
from app.models.enums import RoleCode
from app.models.team import Team
from app.models.team_membership import TeamMembership
from app.models.user import User, UserStatus
from app.repositories.team_repository import TeamRepository
from app.repositories.audit_log_repository import AuditLogRepository
from app.repositories.user_repository import UserRepository
from app.schemas.team import TeamCreate, TeamUpdate

logger = get_logger(__name__)


class TeamService:
    """Команды сотрудников: создание, назначение тимлида, состав участников.

    Создавать команды, назначать тимлидов и добавлять/убирать участников
    может только ADMIN (проверяется зависимостью FastAPI на уровне
    endpoint). Здесь дополнительно проверяются бизнес-правила, зависящие
    от данных: у команды ровно один тимлид с ролью TEAM_LEAD, уникальность
    названия, отсутствие дублирующего членства.
    """

    def __init__(
        self,
        team_repository: TeamRepository,
        user_repository: UserRepository,
        audit_log_repository: AuditLogRepository,
    ) -> None:
        self._teams = team_repository
        self._users = user_repository
        self._audit = audit_log_repository

    async def list_teams(self, current_user: User) -> list[Team]:
        """ADMIN видит все команды, TEAM_LEAD — только те, которыми руководит сам."""
        if current_user.role.code == RoleCode.ADMIN.value:
            return await self._teams.list_all()
        return await self._teams.list_led_by(current_user.id)

    async def list_my_teams(self, current_user: User) -> list[Team]:
        """Команды, в которых текущий пользователь состоит участником

        (team_memberships), независимо от того, руководит ли он ими —
        доступно любой роли, в т.ч. WORKER, у которого нет доступа к list_teams.
        """
        return await self._teams.list_by_user(current_user.id)

    async def get_team(self, current_user: User, team_id: int) -> Team:
        team = await self._get_or_404(team_id)
        if current_user.role.code != RoleCode.ADMIN.value and team.team_lead_id != current_user.id:
            raise ForbiddenError("Нет доступа к этой команде")
        return team

    async def create_team(self, current_user: User, data: TeamCreate) -> Team:
        if await self._teams.get_by_name(data.name) is not None:
            raise ConflictError("Команда с таким названием уже существует")
        lead = await self._get_team_lead_or_400(data.team_lead_id)

        team = Team(name=data.name, team_lead_id=lead.id)
        self._teams.add(team)
        await self._teams.flush()
        self._audit.add(
            actor_id=current_user.id,
            action="TEAM_CREATED",
            entity_type="team",
            entity_id=team.id,
            details="team created",
        )
        await self._teams.commit()

        logger.info("Создана команда id=%s название=%s", team.id, team.name)
        return await self._get_or_404(team.id)

    async def update_team(self, current_user: User, team_id: int, data: TeamUpdate) -> Team:
        team = await self._get_or_404(team_id)
        fields_set = data.model_fields_set

        if "name" in fields_set and data.name is not None:
            existing = await self._teams.get_by_name(data.name)
            if existing is not None and existing.id != team.id:
                raise ConflictError("Команда с таким названием уже существует")
            team.name = data.name

        if "team_lead_id" in fields_set and data.team_lead_id is not None:
            lead = await self._get_team_lead_or_400(data.team_lead_id)
            team.team_lead_id = lead.id

        self._audit.add(
            actor_id=current_user.id,
            action="TEAM_UPDATED",
            entity_type="team",
            entity_id=team.id,
            details=f"fields={','.join(sorted(fields_set))}",
        )
        await self._teams.commit()
        logger.info("Команда обновлена id=%s", team_id)
        return await self._get_or_404(team_id)

    async def delete_team(self, current_user: User, team_id: int) -> None:
        """Задачи удалённой команды остаются "без команды" — tasks.team_id

        обнуляется внешним ключом ON DELETE SET NULL (миграция 0004).
        """
        team = await self._get_or_404(team_id)
        self._audit.add(
            actor_id=current_user.id,
            action="TEAM_DELETED",
            entity_type="team",
            entity_id=team.id,
            details="team deleted",
        )
        await self._teams.remove(team)
        await self._teams.commit()
        logger.info("Команда удалена id=%s", team_id)

    async def add_member(self, current_user: User, team_id: int, user_id: int) -> Team:
        await self._get_or_404(team_id)
        user = await self._users.get_by_id(user_id)
        if user is None:
            raise NotFoundError("Пользователь не найден")
        self._ensure_pickable(user)
        if await self._teams.is_member(team_id, user_id):
            raise ConflictError("Пользователь уже состоит в этой команде")

        self._teams.add_membership(TeamMembership(team_id=team_id, user_id=user_id))
        await self._teams.flush()
        self._audit.add(
            actor_id=current_user.id,
            action="TEAM_MEMBER_ADDED",
            entity_type="team",
            entity_id=team_id,
            details=f"member_id={user_id}",
        )
        await self._teams.commit()

        logger.info("Пользователь id=%s добавлен в команду id=%s", user_id, team_id)
        return await self._get_or_404(team_id)

    async def remove_member(self, current_user: User, team_id: int, user_id: int) -> Team:
        team = await self._get_or_404(team_id)
        if team.team_lead_id == user_id:
            raise BadRequestError("Тимлида нельзя исключить из команды — сначала смените тимлида")
        membership = await self._teams.get_membership(team_id, user_id)
        if membership is None:
            raise NotFoundError("Пользователь не состоит в этой команде")

        self._audit.add(
            actor_id=current_user.id,
            action="TEAM_MEMBER_REMOVED",
            entity_type="team",
            entity_id=team_id,
            details=f"member_id={user_id}",
        )
        await self._teams.remove_membership(membership)
        await self._teams.commit()

        logger.info("Пользователь id=%s удалён из команды id=%s", user_id, team_id)
        return await self._get_or_404(team_id)

    async def _get_or_404(self, team_id: int) -> Team:
        team = await self._teams.get_by_id(team_id)
        if team is None:
            raise NotFoundError("Команда не найдена")
        return team

    async def _get_team_lead_or_400(self, user_id: int) -> User:
        user = await self._users.get_by_id(user_id)
        if user is None:
            raise NotFoundError("Пользователь не найден")
        if user.role.code != RoleCode.TEAM_LEAD.value:
            raise BadRequestError("Тимлидом команды может быть только пользователь с ролью TEAM_LEAD")
        self._ensure_pickable(user)
        return user

    def _ensure_pickable(self, user: User) -> None:
        """В команду можно добавить и тимлидом назначить только активного

        подтверждённого пользователя — клиент скрывает остальных в
        комбобоксах, реальная проверка здесь, на сервере.
        """
        if not user.is_active or user.status != UserStatus.APPROVED:
            raise BadRequestError("Можно выбрать только активного подтверждённого пользователя")

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.models.team import Team
from app.models.team_membership import TeamMembership


class TeamRepository:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    def _base_query(self):
        # populate_existing=True — иначе для Team, уже находящегося в identity map
        # сессии (например, после первого _get_or_404 внутри add_member), SQLAlchemy
        # не перезагрузит уже когда-то загруженную (и с тех пор ставшую устаревшей)
        # коллекцию memberships при повторном select, даже с eager-loading опциями.
        return (
            select(Team)
            .options(
                joinedload(Team.team_lead),
                selectinload(Team.memberships).joinedload(TeamMembership.user),
            )
            .execution_options(populate_existing=True)
        )

    async def get_by_id(self, team_id: int) -> Team | None:
        result = await self._db.execute(self._base_query().where(Team.id == team_id))
        return result.unique().scalar_one_or_none()

    async def get_by_name(self, name: str) -> Team | None:
        result = await self._db.execute(self._base_query().where(Team.name == name))
        return result.unique().scalar_one_or_none()

    async def list_all(self) -> list[Team]:
        result = await self._db.execute(self._base_query().order_by(Team.id))
        return list(result.unique().scalars().all())

    async def list_led_by(self, lead_id: int) -> list[Team]:
        result = await self._db.execute(
            self._base_query().where(Team.team_lead_id == lead_id).order_by(Team.id)
        )
        return list(result.unique().scalars().all())

    async def list_by_user(self, user_id: int) -> list[Team]:
        """Команды, в которых user_id состоит: участником (team_memberships) или тимлидом."""
        member_team_ids = select(TeamMembership.team_id).where(TeamMembership.user_id == user_id)
        result = await self._db.execute(
            self._base_query()
            .where(or_(Team.team_lead_id == user_id, Team.id.in_(member_team_ids)))
            .order_by(Team.id)
        )
        return list(result.unique().scalars().all())

    async def get_membership(self, team_id: int, user_id: int) -> TeamMembership | None:
        result = await self._db.execute(
            select(TeamMembership).where(
                TeamMembership.team_id == team_id, TeamMembership.user_id == user_id
            )
        )
        return result.scalar_one_or_none()

    async def list_led_team_ids(self, lead_id: int) -> list[int]:
        result = await self._db.execute(
            select(Team.id).where(Team.team_lead_id == lead_id).order_by(Team.id)
        )
        return list(result.scalars().all())

    async def list_member_user_ids_for_lead(self, lead_id: int) -> list[int]:
        """id всех участников команд, которыми руководит lead_id, включая его самого

        (если он руководит хотя бы одной командой), без дублей.
        """
        result = await self._db.execute(
            select(TeamMembership.user_id)
            .join(Team, TeamMembership.team_id == Team.id)
            .where(Team.team_lead_id == lead_id)
            .distinct()
        )
        member_ids = set(result.scalars().all())
        if await self.list_led_team_ids(lead_id):
            member_ids.add(lead_id)
        return sorted(member_ids)

    async def list_led_team_names(self, lead_id: int) -> list[str]:
        result = await self._db.execute(
            select(Team.name).where(Team.team_lead_id == lead_id).order_by(Team.name)
        )
        return list(result.scalars().all())

    async def get_lead_id(self, team_id: int) -> int | None:
        """team_lead_id команды без загрузки самой Team — None, если команды нет.

        Не использует _base_query: populate_existing перезагрузил бы связи
        тимлида, если это тот же объект User, что и current_user.
        """
        result = await self._db.execute(select(Team.team_lead_id).where(Team.id == team_id))
        return result.scalar_one_or_none()

    async def is_member(self, team_id: int, user_id: int) -> bool:
        """Состоит ли user_id в команде — тимлидом или через team_memberships."""
        is_lead = await self._db.execute(
            select(Team.id).where(Team.id == team_id, Team.team_lead_id == user_id)
        )
        if is_lead.scalar_one_or_none() is not None:
            return True
        return await self.get_membership(team_id, user_id) is not None

    def add(self, team: Team) -> None:
        self._db.add(team)

    async def remove(self, team: Team) -> None:
        await self._db.delete(team)

    def add_membership(self, membership: TeamMembership) -> None:
        self._db.add(membership)

    async def remove_membership(self, membership: TeamMembership) -> None:
        await self._db.delete(membership)

    async def flush(self) -> None:
        await self._db.flush()

    async def commit(self) -> None:
        await self._db.commit()

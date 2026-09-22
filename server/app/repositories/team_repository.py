from sqlalchemy import select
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
        """Команды, в которых user_id состоит участником (через team_memberships)."""
        result = await self._db.execute(
            self._base_query()
            .join(TeamMembership, TeamMembership.team_id == Team.id)
            .where(TeamMembership.user_id == user_id)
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

    async def list_member_user_ids_for_lead(self, lead_id: int) -> list[int]:
        """id всех участников команд, которыми руководит lead_id (без дублей)."""
        result = await self._db.execute(
            select(TeamMembership.user_id)
            .join(Team, TeamMembership.team_id == Team.id)
            .where(Team.team_lead_id == lead_id)
            .distinct()
        )
        return list(result.scalars().all())

    async def is_user_managed_by(self, lead_id: int, user_id: int) -> bool:
        result = await self._db.execute(
            select(TeamMembership.id)
            .join(Team, TeamMembership.team_id == Team.id)
            .where(Team.team_lead_id == lead_id, TeamMembership.user_id == user_id)
            .limit(1)
        )
        return result.scalar_one_or_none() is not None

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

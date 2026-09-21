from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import RoleCode
from app.models.role import Role


class RoleRepository:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def get_by_code(self, code: RoleCode) -> Role | None:
        result = await self._db.execute(select(Role).where(Role.code == code.value))
        return result.scalar_one_or_none()

    async def list_all(self) -> list[Role]:
        result = await self._db.execute(select(Role))
        return list(result.scalars().all())

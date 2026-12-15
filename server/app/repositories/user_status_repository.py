from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import UserStatusCode
from app.models.user_status import UserStatus


class UserStatusRepository:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def get_by_code(self, code: UserStatusCode) -> UserStatus:
        result = await self._db.execute(select(UserStatus).where(UserStatus.code == code.value))
        return result.scalar_one()

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.enums import RoleCode, UserStatusCode
from app.models.role import Role
from app.models.user import User
from app.models.user_status import UserStatus


class UserRepository:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    def _base_query(self):
        return select(User).options(selectinload(User.role))

    async def get_by_id(self, user_id: int) -> User | None:
        result = await self._db.execute(self._base_query().where(User.id == user_id))
        return result.scalar_one_or_none()

    async def get_by_login(self, login: str) -> User | None:
        result = await self._db.execute(self._base_query().where(User.login == login))
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        result = await self._db.execute(self._base_query().where(User.email == email))
        return result.scalar_one_or_none()

    async def list_all(self, status: UserStatusCode | None = None) -> list[User]:
        query = self._base_query().order_by(User.id)
        if status is not None:
            query = query.join(User.registration_status).where(UserStatus.code == status.value)
        result = await self._db.execute(query)
        return list(result.scalars().all())

    async def list_ids_by_role_code(self, code: RoleCode) -> list[int]:
        result = await self._db.execute(
            select(User.id).join(Role, User.role_id == Role.id).where(Role.code == code.value)
        )
        return list(result.scalars().all())

    def add(self, user: User) -> None:
        self._db.add(user)

    async def flush(self) -> None:
        await self._db.flush()

    async def commit(self) -> None:
        await self._db.commit()

    async def refresh(self, user: User) -> None:
        await self._db.refresh(user, attribute_names=["role"])

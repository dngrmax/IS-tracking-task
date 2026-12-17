"""Создаёт первоначального администратора из переменных окружения.

Запуск: python -m app.seed.seed_admin

Идемпотентен: если администратор уже есть (любой — в системе он может быть
только один) или пользователь с заданным ADMIN_LOGIN или ADMIN_EMAIL уже
существует, повторный запуск ничего не меняет и не создаёт дубликатов.
"""

import asyncio

from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.core.security import hash_password
from app.db.session import async_session_factory
from app.models.enums import RoleCode, UserStatusCode
from app.models.user import User
from app.repositories.role_repository import RoleRepository
from app.repositories.user_repository import UserRepository
from app.repositories.user_status_repository import UserStatusRepository

logger = get_logger(__name__)


async def seed_admin() -> None:
    async with async_session_factory() as db:
        users = UserRepository(db)
        roles = RoleRepository(db)

        # Читаем пользователя вместе со статусом до раннего выхода: та же схема нужна для входа.
        existing = await users.get_by_login(settings.admin_login)
        admin_ids = await users.list_ids_by_role_code(RoleCode.ADMIN)
        if admin_ids:
            logger.info("Администратор уже существует (id=%s), пропускаем seed", admin_ids[0])
            return

        if existing is None:
            existing = await users.get_by_email(settings.admin_email)

        if existing is not None:
            logger.info("Администратор уже существует, пропускаем seed: login=%s", existing.login)
            return

        admin_role = await roles.get_by_code(RoleCode.ADMIN)
        if admin_role is None:
            raise RuntimeError(
                "Роль ADMIN не найдена в базе данных. Убедитесь, что миграции Alembic применены."
            )

        admin = User(
            email=settings.admin_email,
            login=settings.admin_login,
            password_hash=hash_password(settings.admin_password),
            role_id=admin_role.id,
            registration_status=await UserStatusRepository(db).get_by_code(UserStatusCode.APPROVED),
            is_active=True,
        )
        users.add(admin)
        await users.commit()
        logger.info("Создан первоначальный администратор: login=%s", admin.login)


def main() -> None:
    configure_logging()
    asyncio.run(seed_admin())


if __name__ == "__main__":
    main()

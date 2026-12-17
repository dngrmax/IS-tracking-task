import os
import uuid
from collections.abc import AsyncGenerator

import pytest_asyncio

# Настройки читаются при импорте приложения, поэтому секрет задаём заранее.
os.environ.setdefault("JWT_SECRET", "test-only-signing-key-not-for-production")

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db_session
from app.main import app
from app.models.enums import RoleCode, TaskStatusCode, UserStatusCode
from app.models.role import Role
from app.models.task_status import TaskStatus
from app.models.team import Team
from app.models.team_membership import TeamMembership
from app.models.user import User
from app.models.user_status import UserStatus
from app.repositories.user_status_repository import UserStatusRepository

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://task_tracker:change_me@localhost:5432/task_tracker_test"
)

# У каждого запуска собственная схема, в том числе на соединениях WebSocket.
TEST_SCHEMA = f"test_{uuid.uuid4().hex}"
engine = create_async_engine(
    TEST_DATABASE_URL,
    poolclass=NullPool,
    connect_args={"server_settings": {"search_path": TEST_SCHEMA}},
)
TestSessionFactory = async_sessionmaker(bind=engine, expire_on_commit=False)


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _prepare_database() -> AsyncGenerator[None, None]:
    async with engine.begin() as connection:
        await connection.execute(text(f'CREATE SCHEMA "{TEST_SCHEMA}"'))
        await connection.run_sync(Base.metadata.create_all)

    try:
        await _seed_reference_data()
        yield
    finally:
        async with engine.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA "{TEST_SCHEMA}" CASCADE'))
        await engine.dispose()


async def _seed_reference_data() -> None:
    async with TestSessionFactory() as session:
        session.add_all(
            [
                UserStatus(code="PENDING", name="Ожидает подтверждения"),
                UserStatus(code="APPROVED", name="Подтверждена"),
                UserStatus(code="REJECTED", name="Отклонена"),
                Role(code=RoleCode.WORKER.value, name="Сотрудник"),
                Role(code=RoleCode.TEAM_LEAD.value, name="Тимлид"),
                Role(code=RoleCode.ADMIN.value, name="Администратор"),
            ]
        )
        session.add_all(
            [
                TaskStatus(code=TaskStatusCode.NEW.value, name="Новая", is_final=False),
                TaskStatus(code=TaskStatusCode.IN_PROGRESS.value, name="В работе", is_final=False),
                TaskStatus(code=TaskStatusCode.DONE.value, name="Выполнена", is_final=True),
                TaskStatus(code=TaskStatusCode.CANCELLED.value, name="Отменена", is_final=True),
            ]
        )
        await session.commit()


@pytest_asyncio.fixture
async def db() -> AsyncGenerator[AsyncSession, None]:
    connection = await engine.connect()
    outer_transaction = await connection.begin()
    session_factory = async_sessionmaker(
        bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    session = session_factory()

    yield session

    await session.close()
    await outer_transaction.rollback()
    await connection.close()


@pytest_asyncio.fixture
async def client(db: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    async def override_get_db_session() -> AsyncGenerator[AsyncSession, None]:
        yield db

    app.dependency_overrides[get_db_session] = override_get_db_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def create_user(
    db: AsyncSession,
    *,
    login: str,
    email: str,
    password: str,
    role_code: RoleCode,
    status: UserStatusCode = UserStatusCode.APPROVED,
    is_active: bool = True,
) -> User:
    role = (await db.execute(select(Role).where(Role.code == role_code.value))).scalar_one()
    user = User(
        login=login,
        email=email,
        password_hash=hash_password(password),
        role_id=role.id,
        registration_status=await UserStatusRepository(db).get_by_code(status),
        is_active=is_active,
    )
    db.add(user)
    await db.flush()
    await db.commit()
    await db.refresh(user, attribute_names=["role"])
    return user


async def create_team(
    db: AsyncSession,
    *,
    name: str,
    team_lead_id: int,
    member_ids: tuple[int, ...] = (),
) -> Team:
    team = Team(name=name, team_lead_id=team_lead_id)
    db.add(team)
    await db.flush()
    for user_id in member_ids:
        db.add(TeamMembership(team_id=team.id, user_id=user_id))
    await db.commit()
    await db.refresh(team, attribute_names=["team_lead", "memberships"])
    return team

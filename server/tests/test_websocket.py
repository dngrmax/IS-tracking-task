import asyncio
from collections.abc import AsyncGenerator

import pytest
from starlette.testclient import TestClient

from app.db.session import get_db_session
from app.main import app
from app.models.enums import RoleCode
from tests.conftest import TestSessionFactory, create_user


async def _override_get_db_session() -> AsyncGenerator:
    async with TestSessionFactory() as session:
        yield session


@pytest.fixture(autouse=True)
def _override_dependency():
    app.dependency_overrides[get_db_session] = _override_get_db_session
    yield
    app.dependency_overrides.clear()


def test_websocket_rejects_connection_without_session_cookie() -> None:
    with TestClient(app) as test_client, pytest.raises(Exception):
        with test_client.websocket_connect("/ws"):
            pass


def test_websocket_accepts_connection_for_authenticated_user() -> None:
    async def _setup() -> None:
        async with TestSessionFactory() as session:
            await create_user(
                session,
                login="ws_approved_worker",
                email="ws_approved_worker@example.com",
                password="password123",
                role_code=RoleCode.WORKER,
            )

    asyncio.run(_setup())

    with TestClient(app) as test_client:
        login_response = test_client.post(
            "/auth/login",
            json={"login": "ws_approved_worker", "password": "password123"},
        )
        assert login_response.status_code == 200

        with test_client.websocket_connect("/ws") as websocket:
            assert websocket is not None

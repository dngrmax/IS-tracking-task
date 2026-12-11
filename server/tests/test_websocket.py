import asyncio
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from app.db.session import get_db_session
from app.core.config import settings
from app.main import app
from app.models.enums import RoleCode
from tests.conftest import TestSessionFactory, create_user
from app.services.auth_service import AuthService
from app.core.security import TokenPayload
from app.websocket.endpoints import _close_when_token_expires, websocket_endpoint
from fastapi import WebSocketDisconnect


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


def test_websocket_releases_db_before_accept(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeDb:
        closed = False

        async def close(self) -> None:
            self.closed = True

    class FakeWebSocket:
        cookies = {settings.cookie_name: "token"}

        async def close(self, **_kwargs: object) -> None:
            pass

        async def receive_text(self) -> str:
            await asyncio.sleep(0)
            raise WebSocketDisconnect()

    class FakeManager:
        db_was_closed = False

        async def connect(self, _user_id: int, _websocket: object) -> None:
            self.db_was_closed = db.closed

        async def disconnect(self, _user_id: int, _websocket: object) -> None:
            pass

    db = FakeDb()
    manager = FakeManager()

    async def fake_get_current_user(_self: AuthService, _token: str) -> object:
        return SimpleNamespace(id=42)

    monkeypatch.setattr(AuthService, "get_current_user", fake_get_current_user)
    monkeypatch.setattr(
        "app.websocket.endpoints.decode_access_token",
        lambda _token: TokenPayload(
            user_id=42,
            exp=datetime.now(timezone.utc) + timedelta(minutes=5),
        ),
    )
    asyncio.run(websocket_endpoint(FakeWebSocket(), db, manager))

    assert db.closed is True
    assert manager.db_was_closed is True


def test_websocket_expiry_closes_only_current_socket() -> None:
    class FakeWebSocket:
        closed_with: dict[str, object] | None = None

        async def close(self, **kwargs: object) -> None:
            self.closed_with = kwargs

    websocket = FakeWebSocket()
    asyncio.run(
        _close_when_token_expires(
            websocket,
            datetime.now(timezone.utc) - timedelta(seconds=1),
        )
    )

    assert websocket.closed_with == {"code": 4401, "reason": "Сеанс истёк"}


def test_websocket_expiry_task_is_cancelled_after_disconnect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cancelled = asyncio.Event()

    async def fake_expiry(_websocket: object, _expires_at: datetime) -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise

    class FakeDb:
        async def close(self) -> None:
            pass

    class FakeWebSocket:
        cookies = {settings.cookie_name: "token"}

        async def close(self, **_kwargs: object) -> None:
            pass

        async def receive_text(self) -> str:
            await asyncio.sleep(0)
            raise WebSocketDisconnect()

    class FakeManager:
        async def connect(self, _user_id: int, _websocket: object) -> None:
            pass

        async def disconnect(self, _user_id: int, _websocket: object) -> None:
            pass

    monkeypatch.setattr("app.websocket.endpoints._close_when_token_expires", fake_expiry)
    monkeypatch.setattr(
        "app.websocket.endpoints.decode_access_token",
        lambda _token: TokenPayload(
            user_id=42,
            exp=datetime.now(timezone.utc) + timedelta(minutes=5),
        ),
    )

    async def fake_get_current_user(_self: AuthService, _token: str) -> object:
        return SimpleNamespace(id=42)

    monkeypatch.setattr(AuthService, "get_current_user", fake_get_current_user)
    asyncio.run(websocket_endpoint(FakeWebSocket(), FakeDb(), FakeManager()))

    assert cancelled.is_set()


def test_websocket_expiry_does_not_close_other_user_socket() -> None:
    class FakeWebSocket:
        def __init__(self) -> None:
            self.closed_with: dict[str, object] | None = None

        async def close(self, **kwargs: object) -> None:
            self.closed_with = kwargs

    first = FakeWebSocket()
    second = FakeWebSocket()

    async def run() -> None:
        first_task = asyncio.create_task(
            _close_when_token_expires(
                first,
                datetime.now(timezone.utc) - timedelta(seconds=1),
            )
        )
        second_task = asyncio.create_task(
            _close_when_token_expires(
                second,
                datetime.now(timezone.utc) + timedelta(hours=1),
            )
        )
        await first_task
        second_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await second_task

    asyncio.run(run())
    assert first.closed_with == {"code": 4401, "reason": "Сеанс истёк"}
    assert second.closed_with is None

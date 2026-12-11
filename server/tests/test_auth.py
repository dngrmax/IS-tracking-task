import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import RoleCode
from app.models.user import UserStatus
from tests.conftest import create_user

pytestmark = pytest.mark.asyncio


async def test_register_creates_pending_user(client: AsyncClient) -> None:
    response = await client.post(
        "/auth/register",
        json={
            "email": "new.worker@example.com",
            "login": "new_worker",
            "password": "password123",
            "password_confirmation": "password123",
            "personal_data_consent": True,
        },
    )

    assert response.status_code == 201
    assert "подтверждени" in response.json()["message"].lower()


async def test_register_rejects_mismatched_passwords(client: AsyncClient) -> None:
    response = await client.post(
        "/auth/register",
        json={
            "email": "mismatch@example.com",
            "login": "mismatch_user",
            "password": "password123",
            "password_confirmation": "different123",
            "personal_data_consent": True,
        },
    )

    assert response.status_code == 422


async def test_register_requires_personal_data_consent(client: AsyncClient) -> None:
    payload = {
        "email": "no-consent@example.com",
        "login": "no_consent_user",
        "password": "password123",
        "password_confirmation": "password123",
    }
    missing = await client.post("/auth/register", json=payload)
    assert missing.status_code == 422

    declined = await client.post(
        "/auth/register", json={**payload, "personal_data_consent": False}
    )
    assert declined.status_code == 422

    for invalid in ("true", 1, 0):
        response = await client.post(
            "/auth/register", json={**payload, "personal_data_consent": invalid}
        )
        assert response.status_code == 422


async def test_validation_errors_are_safe_and_russian(client: AsyncClient) -> None:
    response = await client.post(
        "/auth/register",
        json={
            "email": "not-an-email",
            "login": "ab",
            "password": "short",
            "password_confirmation": "short",
            "personal_data_consent": True,
        },
    )
    assert response.status_code == 422
    body = response.json()
    serialized = str(body)
    assert "value is not a valid email" not in serialized
    assert "Value error" not in serialized
    assert "input" not in serialized
    assert any("корректный адрес" in item["msg"] for item in body["detail"])
    email_error = next(item for item in body["detail"] if item["loc"][-1] == "email")
    assert email_error["loc"] == ["body", "email"]


async def test_pending_user_cannot_login(client: AsyncClient, db: AsyncSession) -> None:
    await create_user(
        db,
        login="pending_user",
        email="pending_user@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
        status=UserStatus.PENDING,
    )

    response = await client.post(
        "/auth/login", json={"login": "pending_user", "password": "password123"}
    )

    assert response.status_code == 403


async def test_approved_user_can_login_and_receives_session_cookie(
    client: AsyncClient, db: AsyncSession
) -> None:
    await create_user(
        db,
        login="approved_user",
        email="approved_user@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
        status=UserStatus.APPROVED,
    )

    response = await client.post(
        "/auth/login", json={"login": "approved_user", "password": "password123"}
    )

    assert response.status_code == 200
    assert "access_token" in response.cookies
    assert response.json()["login"] == "approved_user"


async def test_me_requires_authentication(client: AsyncClient) -> None:
    response = await client.get("/auth/me")
    assert response.status_code == 401


async def test_me_returns_current_user_after_login(client: AsyncClient, db: AsyncSession) -> None:
    await create_user(
        db,
        login="me_user",
        email="me_user@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
        status=UserStatus.APPROVED,
    )
    await client.post("/auth/login", json={"login": "me_user", "password": "password123"})

    response = await client.get("/auth/me")

    assert response.status_code == 200
    assert response.json()["login"] == "me_user"


async def test_logout_clears_session(client: AsyncClient, db: AsyncSession) -> None:
    await create_user(
        db,
        login="logout_user",
        email="logout_user@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
        status=UserStatus.APPROVED,
    )
    await client.post("/auth/login", json={"login": "logout_user", "password": "password123"})

    logout_response = await client.post("/auth/logout")
    assert logout_response.status_code == 204

    me_response = await client.get("/auth/me")
    assert me_response.status_code == 401

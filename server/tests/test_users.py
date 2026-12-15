import pytest
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import RoleCode, UserStatusCode
from app.models.role import Role
from app.models.user import User
from app.websocket.manager import connection_manager
from tests.conftest import create_team, create_user

pytestmark = pytest.mark.asyncio


async def _login(client: AsyncClient, login: str, password: str = "password123") -> None:
    response = await client.post("/auth/login", json={"login": login, "password": password})
    assert response.status_code == 200


async def test_rejected_registration_can_be_approved_again(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db, login="admin_reapprove", email="admin_reapprove@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    rejected = await create_user(
        db, login="rejected_reapprove", email="rejected_reapprove@example.com",
        password="password123", role_code=RoleCode.WORKER, status=UserStatusCode.REJECTED,
    )

    await _login(client, admin.login)
    assert (await client.post(f"/users/{rejected.id}/reject")).status_code == 400

    approve_response = await client.post(f"/users/{rejected.id}/approve")
    assert approve_response.status_code == 200
    assert approve_response.json()["status"] == "APPROVED"

    assert (await client.post(f"/users/{rejected.id}/approve")).status_code == 400


async def test_admin_cannot_change_own_role(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db, login="admin_own_role", email="admin_own_role@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )

    await _login(client, admin.login)
    response = await client.patch(f"/users/{admin.id}", json={"role_code": "WORKER"})

    assert response.status_code == 400


async def test_team_lead_with_teams_cannot_be_demoted_or_deactivated(
    client: AsyncClient, db: AsyncSession
) -> None:
    admin = await create_user(
        db, login="admin_demote_lead", email="admin_demote_lead@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    team_lead = await create_user(
        db, login="tl_demote", email="tl_demote@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    await create_team(db, name="Demote Team", team_lead_id=team_lead.id)

    await _login(client, admin.login)
    demote_response = await client.patch(f"/users/{team_lead.id}", json={"role_code": "WORKER"})
    assert demote_response.status_code == 409
    assert "Demote Team" in demote_response.json()["detail"]

    assert (await client.delete(f"/users/{team_lead.id}")).status_code == 409
    assert (
        await client.patch(f"/users/{team_lead.id}", json={"is_active": False})
    ).status_code == 409


async def test_team_lead_without_teams_can_be_demoted(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db, login="admin_demote_free", email="admin_demote_free@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    team_lead = await create_user(
        db, login="tl_demote_free", email="tl_demote_free@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )

    await _login(client, admin.login)
    response = await client.patch(f"/users/{team_lead.id}", json={"role_code": "WORKER"})

    assert response.status_code == 200
    assert response.json()["role"]["code"] == "WORKER"


async def test_user_changes_are_sent_to_admins_and_user(
    client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await create_user(
        db, login="admin_user_events", email="admin_user_events@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    worker = await create_user(
        db, login="worker_user_events", email="worker_user_events@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )

    sent: list[tuple[str, set[int]]] = []
    disconnected: list[int] = []
    sequence: list[str] = []

    async def fake_send_to_users(user_ids: list[int], message: dict) -> None:
        sent.append((message["event"], set(user_ids)))
        sequence.append("event")

    async def fake_disconnect_user(user_id: int, code: int = 4403) -> None:
        disconnected.append(user_id)
        sequence.append("disconnect")

    monkeypatch.setattr(connection_manager, "send_to_users", fake_send_to_users)
    monkeypatch.setattr(connection_manager, "disconnect_user", fake_disconnect_user)

    await _login(client, admin.login)
    assert (await client.patch(f"/users/{worker.id}", json={"role_code": "TEAM_LEAD"})).status_code == 200
    event, recipients = sent[-1]
    assert event == "user.updated"
    assert {admin.id, worker.id} <= recipients
    assert disconnected == [worker.id]
    assert sequence[:2] == ["event", "disconnect"]

    assert (await client.delete(f"/users/{worker.id}")).status_code == 200
    assert disconnected == [worker.id, worker.id]


async def test_unchanged_role_does_not_disconnect_websocket(
    client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await create_user(
        db, login="admin_same_role", email="admin_same_role@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    worker = await create_user(
        db, login="worker_same_role", email="worker_same_role@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    disconnected: list[int] = []

    async def fake_disconnect_user(user_id: int, code: int = 4403) -> None:
        disconnected.append(user_id)

    monkeypatch.setattr(connection_manager, "disconnect_user", fake_disconnect_user)
    await _login(client, admin.login)
    response = await client.patch(f"/users/{worker.id}", json={"role_code": "WORKER"})
    assert response.status_code == 200
    assert disconnected == []

    deactivated = await client.patch(f"/users/{worker.id}", json={"is_active": False})
    assert deactivated.status_code == 200
    assert disconnected == [worker.id]


async def test_admin_role_cannot_be_assigned(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db, login="admin_single", email="admin_single@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    worker = await create_user(
        db, login="worker_single", email="worker_single@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )

    await _login(client, admin.login)
    response = await client.patch(f"/users/{worker.id}", json={"role_code": "ADMIN"})

    assert response.status_code == 409
    worker_response = await client.get(f"/users/{worker.id}")
    assert worker_response.json()["role"]["code"] == "WORKER"


async def test_database_rejects_second_admin(db: AsyncSession) -> None:
    await create_user(
        db, login="admin_first_db", email="admin_first_db@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )

    with pytest.raises(IntegrityError):
        await create_user(
            db, login="admin_second_db", email="admin_second_db@example.com",
            password="password123", role_code=RoleCode.ADMIN,
        )


async def test_database_rejects_promoting_to_admin(db: AsyncSession) -> None:
    await create_user(
        db, login="admin_promote_db", email="admin_promote_db@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    worker = await create_user(
        db, login="worker_promote_db", email="worker_promote_db@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    admin_role_id = (
        await db.execute(select(Role.id).where(Role.code == RoleCode.ADMIN.value))
    ).scalar_one()

    with pytest.raises(IntegrityError):
        await db.execute(update(User).where(User.id == worker.id).values(role_id=admin_role_id))


async def test_registration_status_filter_and_decisions(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db, login="staff", email="staff@example.com", password="password123", role_code=RoleCode.ADMIN,
    )
    applicant = await create_user(
        db, login="pending", email="pending@example.com", password="password123",
        role_code=RoleCode.WORKER, status=UserStatusCode.PENDING,
    )
    await _login(client, admin.login)
    for code, action in [("PENDING", None), ("REJECTED", "reject"), ("APPROVED", "approve")]:
        if action:
            result = await client.post(f"/users/{applicant.id}/{action}")
            assert result.status_code == 200
            assert result.json()["status"] == code
        response = await client.get("/users", params={"status_filter": code})
        assert response.status_code == 200
        rows = response.json()
        assert applicant.id in {row["id"] for row in rows}
        assert all(row["status"] == code and "status_id" not in row for row in rows)

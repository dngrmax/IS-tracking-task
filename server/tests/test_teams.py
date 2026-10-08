import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import RoleCode
from app.models.user import UserStatus
from tests.conftest import create_team, create_user

pytestmark = pytest.mark.asyncio


async def _login(client: AsyncClient, login: str, password: str = "password123") -> None:
    response = await client.post("/auth/login", json={"login": login, "password": password})
    assert response.status_code == 200


async def test_only_admin_can_create_team(client: AsyncClient, db: AsyncSession) -> None:
    team_lead = await create_user(
        db,
        login="tl_no_create_team",
        email="tl_no_create_team@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )

    await _login(client, team_lead.login)
    response = await client.post(
        "/teams", json={"name": "Illegal team", "team_lead_id": team_lead.id}
    )

    assert response.status_code == 403


async def test_admin_creates_team_with_exactly_one_lead(
    client: AsyncClient, db: AsyncSession
) -> None:
    admin = await create_user(
        db, login="admin_teams", email="admin_teams@example.com", password="password123",
        role_code=RoleCode.ADMIN,
    )
    team_lead = await create_user(
        db, login="tl_for_team", email="tl_for_team@example.com", password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )

    await _login(client, admin.login)
    response = await client.post(
        "/teams", json={"name": "Backend team", "team_lead_id": team_lead.id}
    )

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Backend team"
    assert body["team_lead"]["id"] == team_lead.id
    # Тимлид автоматически входит в состав своей команды.
    assert [m["id"] for m in body["members"]] == [team_lead.id]


async def test_cannot_create_team_with_non_team_lead_as_lead(
    client: AsyncClient, db: AsyncSession
) -> None:
    admin = await create_user(
        db, login="admin_bad_lead", email="admin_bad_lead@example.com", password="password123",
        role_code=RoleCode.ADMIN,
    )
    worker = await create_user(
        db, login="worker_bad_lead", email="worker_bad_lead@example.com", password="password123",
        role_code=RoleCode.WORKER,
    )

    await _login(client, admin.login)
    response = await client.post(
        "/teams", json={"name": "Bad team", "team_lead_id": worker.id}
    )

    assert response.status_code == 400


async def test_only_admin_can_add_or_remove_members(client: AsyncClient, db: AsyncSession) -> None:
    team_lead = await create_user(
        db, login="tl_no_manage_members", email="tl_no_manage_members@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db, login="worker_no_manage", email="worker_no_manage@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    team = await create_team(db, name="Members Team", team_lead_id=team_lead.id)

    await _login(client, team_lead.login)
    response = await client.post(f"/teams/{team.id}/members", json={"user_id": worker.id})

    assert response.status_code == 403


async def test_admin_adds_and_removes_member(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db, login="admin_members", email="admin_members@example.com", password="password123",
        role_code=RoleCode.ADMIN,
    )
    team_lead = await create_user(
        db, login="tl_members", email="tl_members@example.com", password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db, login="worker_members", email="worker_members@example.com", password="password123",
        role_code=RoleCode.WORKER,
    )
    team = await create_team(db, name="Add Remove Team", team_lead_id=team_lead.id)

    await _login(client, admin.login)

    add_response = await client.post(f"/teams/{team.id}/members", json={"user_id": worker.id})
    assert add_response.status_code == 201
    assert [m["id"] for m in add_response.json()["members"]] == [team_lead.id, worker.id]

    duplicate_response = await client.post(f"/teams/{team.id}/members", json={"user_id": worker.id})
    assert duplicate_response.status_code == 409

    remove_response = await client.delete(f"/teams/{team.id}/members/{worker.id}")
    assert remove_response.status_code == 200
    assert [m["id"] for m in remove_response.json()["members"]] == [team_lead.id]


async def test_user_can_belong_to_multiple_teams(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db, login="admin_multi", email="admin_multi@example.com", password="password123",
        role_code=RoleCode.ADMIN,
    )
    lead_a = await create_user(
        db, login="lead_a", email="lead_a@example.com", password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    lead_b = await create_user(
        db, login="lead_b", email="lead_b@example.com", password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db, login="worker_multi", email="worker_multi@example.com", password="password123",
        role_code=RoleCode.WORKER,
    )
    team_a = await create_team(db, name="Team A", team_lead_id=lead_a.id)
    team_b = await create_team(db, name="Team B", team_lead_id=lead_b.id)

    await _login(client, admin.login)
    resp_a = await client.post(f"/teams/{team_a.id}/members", json={"user_id": worker.id})
    resp_b = await client.post(f"/teams/{team_b.id}/members", json={"user_id": worker.id})

    assert resp_a.status_code == 201
    assert resp_b.status_code == 201


async def test_team_lead_sees_only_own_teams(client: AsyncClient, db: AsyncSession) -> None:
    lead_a = await create_user(
        db, login="lead_scope_a", email="lead_scope_a@example.com", password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    lead_b = await create_user(
        db, login="lead_scope_b", email="lead_scope_b@example.com", password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    await create_team(db, name="Scope Team A", team_lead_id=lead_a.id)
    await create_team(db, name="Scope Team B", team_lead_id=lead_b.id)

    await _login(client, lead_a.login)
    response = await client.get("/teams")

    assert response.status_code == 200
    names = {team["name"] for team in response.json()}
    assert names == {"Scope Team A"}


async def test_worker_cannot_list_teams(client: AsyncClient, db: AsyncSession) -> None:
    worker = await create_user(
        db, login="worker_no_teams", email="worker_no_teams@example.com", password="password123",
        role_code=RoleCode.WORKER,
    )

    await _login(client, worker.login)
    response = await client.get("/teams")

    assert response.status_code == 403


async def test_get_teams_mine_returns_membership_teams(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db, login="admin_mine", email="admin_mine@example.com", password="password123",
        role_code=RoleCode.ADMIN,
    )
    lead_a = await create_user(
        db, login="lead_mine_a", email="lead_mine_a@example.com", password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    lead_b = await create_user(
        db, login="lead_mine_b", email="lead_mine_b@example.com", password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db, login="worker_mine", email="worker_mine@example.com", password="password123",
        role_code=RoleCode.WORKER,
    )
    team_a = await create_team(db, name="Mine Team A", team_lead_id=lead_a.id)
    team_b = await create_team(db, name="Mine Team B", team_lead_id=lead_b.id)

    await _login(client, admin.login)
    resp_a = await client.post(f"/teams/{team_a.id}/members", json={"user_id": worker.id})
    resp_b = await client.post(f"/teams/{team_b.id}/members", json={"user_id": worker.id})
    assert resp_a.status_code == 201
    assert resp_b.status_code == 201

    await client.post("/auth/logout")
    await _login(client, worker.login)
    response = await client.get("/teams/mine")

    assert response.status_code == 200
    names = {team["name"] for team in response.json()}
    assert names == {"Mine Team A", "Mine Team B"}


async def test_get_teams_mine_empty_for_user_with_no_membership(
    client: AsyncClient, db: AsyncSession
) -> None:
    worker = await create_user(
        db, login="worker_mine_empty", email="worker_mine_empty@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )

    await _login(client, worker.login)
    response = await client.get("/teams/mine")

    assert response.status_code == 200
    assert response.json() == []


async def test_add_member_rejects_inactive_user(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db, login="admin_add_inactive", email="admin_add_inactive@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    team_lead = await create_user(
        db, login="tl_add_inactive", email="tl_add_inactive@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    inactive_worker = await create_user(
        db, login="worker_add_inactive", email="worker_add_inactive@example.com",
        password="password123", role_code=RoleCode.WORKER, is_active=False,
    )
    team = await create_team(db, name="Add Inactive Team", team_lead_id=team_lead.id)

    await _login(client, admin.login)
    response = await client.post(f"/teams/{team.id}/members", json={"user_id": inactive_worker.id})

    assert response.status_code == 400


async def test_add_member_rejects_rejected_user(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db, login="admin_add_rejected", email="admin_add_rejected@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    team_lead = await create_user(
        db, login="tl_add_rejected", email="tl_add_rejected@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    rejected_worker = await create_user(
        db, login="worker_add_rejected", email="worker_add_rejected@example.com",
        password="password123", role_code=RoleCode.WORKER, status=UserStatus.REJECTED,
    )
    team = await create_team(db, name="Add Rejected Team", team_lead_id=team_lead.id)

    await _login(client, admin.login)
    response = await client.post(f"/teams/{team.id}/members", json={"user_id": rejected_worker.id})

    assert response.status_code == 400


async def test_create_team_rejects_inactive_team_lead(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db, login="admin_inactive_lead", email="admin_inactive_lead@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    inactive_lead = await create_user(
        db, login="tl_inactive_for_team", email="tl_inactive_for_team@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD, is_active=False,
    )

    await _login(client, admin.login)
    response = await client.post(
        "/teams", json={"name": "Inactive Lead Team", "team_lead_id": inactive_lead.id}
    )

    assert response.status_code == 400


async def test_lead_is_member_and_cannot_be_added_or_removed(
    client: AsyncClient, db: AsyncSession
) -> None:
    admin = await create_user(
        db, login="admin_lead_member", email="admin_lead_member@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    team_lead = await create_user(
        db, login="tl_lead_member", email="tl_lead_member@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    team = await create_team(db, name="Lead Member Team", team_lead_id=team_lead.id)

    await _login(client, admin.login)
    add_response = await client.post(f"/teams/{team.id}/members", json={"user_id": team_lead.id})
    assert add_response.status_code == 409

    remove_response = await client.delete(f"/teams/{team.id}/members/{team_lead.id}")
    assert remove_response.status_code == 400

    await _login(client, team_lead.login)
    mine_response = await client.get("/teams/mine")
    assert [t["id"] for t in mine_response.json()] == [team.id]


async def test_add_member_rejects_pending_user(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db, login="admin_add_pending", email="admin_add_pending@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    team_lead = await create_user(
        db, login="tl_add_pending", email="tl_add_pending@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    pending_worker = await create_user(
        db, login="pending_for_team", email="pending_for_team@example.com",
        password="password123", role_code=RoleCode.WORKER, status=UserStatus.PENDING,
    )
    team = await create_team(db, name="Add Pending Team", team_lead_id=team_lead.id)

    await _login(client, admin.login)
    response = await client.post(f"/teams/{team.id}/members", json={"user_id": pending_worker.id})

    assert response.status_code == 400


@pytest.mark.parametrize("name", ["", "   ", "x" * 101])
async def test_team_name_is_validated(client: AsyncClient, db: AsyncSession, name: str) -> None:
    admin = await create_user(
        db, login="admin_team_name", email="admin_team_name@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    team_lead = await create_user(
        db, login="tl_team_name", email="tl_team_name@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    team = await create_team(db, name="Valid Name Team", team_lead_id=team_lead.id)

    await _login(client, admin.login)
    create_response = await client.post("/teams", json={"name": name, "team_lead_id": team_lead.id})
    rename_response = await client.patch(f"/teams/{team.id}", json={"name": name})

    assert create_response.status_code == 422
    assert rename_response.status_code == 422


async def test_delete_team_keeps_its_tasks_without_team(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db, login="admin_delete_team", email="admin_delete_team@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    team_lead = await create_user(
        db, login="tl_delete_team", email="tl_delete_team@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    team = await create_team(db, name="Deleted Team", team_lead_id=team_lead.id)

    await _login(client, admin.login)
    task_response = await client.post(
        "/tasks", json={"title": "Задача команды", "assignee_id": team_lead.id, "team_id": team.id}
    )
    assert task_response.status_code == 201
    task_id = task_response.json()["id"]

    delete_response = await client.delete(f"/teams/{team.id}")
    assert delete_response.status_code == 204

    task_after = await client.get(f"/tasks/{task_id}")
    assert task_after.status_code == 200
    assert task_after.json()["team"] is None

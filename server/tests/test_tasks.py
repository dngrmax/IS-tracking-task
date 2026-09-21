import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import RoleCode
from tests.conftest import create_team, create_user

pytestmark = pytest.mark.asyncio


async def _login(client: AsyncClient, login: str, password: str = "password123") -> None:
    response = await client.post("/auth/login", json={"login": login, "password": password})
    assert response.status_code == 200


async def test_team_lead_can_create_task_for_team_member(
    client: AsyncClient, db: AsyncSession
) -> None:
    team_lead = await create_user(
        db,
        login="tl_create",
        email="tl_create@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db,
        login="worker_create",
        email="worker_create@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
    )
    await create_team(db, name="Team Create", team_lead_id=team_lead.id, member_ids=(worker.id,))

    await _login(client, team_lead.login)
    response = await client.post(
        "/tasks",
        json={"title": "Подготовить отчёт", "assignee_id": worker.id},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"]["code"] == "NEW"
    assert body["assignee"]["id"] == worker.id


async def test_team_lead_cannot_assign_task_to_worker_outside_team(
    client: AsyncClient, db: AsyncSession
) -> None:
    team_lead = await create_user(
        db,
        login="tl_forbidden",
        email="tl_forbidden@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    stranger = await create_user(
        db,
        login="stranger_worker",
        email="stranger_worker@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
    )

    await _login(client, team_lead.login)
    response = await client.post(
        "/tasks", json={"title": "Чужая задача", "assignee_id": stranger.id}
    )

    assert response.status_code == 403


async def test_worker_cannot_create_task(client: AsyncClient, db: AsyncSession) -> None:
    worker = await create_user(
        db,
        login="worker_no_create",
        email="worker_no_create@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
    )

    await _login(client, worker.login)
    response = await client.post(
        "/tasks", json={"title": "Задача", "assignee_id": worker.id}
    )

    assert response.status_code == 403


async def test_worker_sees_only_own_tasks(client: AsyncClient, db: AsyncSession) -> None:
    team_lead = await create_user(
        db,
        login="tl_visibility",
        email="tl_visibility@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    worker_a = await create_user(
        db,
        login="worker_a",
        email="worker_a@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
    )
    worker_b = await create_user(
        db,
        login="worker_b",
        email="worker_b@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
    )
    await create_team(
        db, name="Team Visibility", team_lead_id=team_lead.id, member_ids=(worker_a.id, worker_b.id)
    )

    await _login(client, team_lead.login)
    resp_a = await client.post("/tasks", json={"title": "Задача A", "assignee_id": worker_a.id})
    resp_b = await client.post("/tasks", json={"title": "Задача B", "assignee_id": worker_b.id})
    assert resp_a.status_code == 201
    assert resp_b.status_code == 201

    await client.post("/auth/logout")
    await _login(client, worker_a.login)
    response = await client.get("/tasks")

    assert response.status_code == 200
    titles = {task["title"] for task in response.json()}
    assert titles == {"Задача A"}


async def test_worker_status_transition_workflow(client: AsyncClient, db: AsyncSession) -> None:
    team_lead = await create_user(
        db,
        login="tl_workflow",
        email="tl_workflow@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db,
        login="worker_workflow",
        email="worker_workflow@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
    )
    await create_team(db, name="Team Workflow", team_lead_id=team_lead.id, member_ids=(worker.id,))

    await _login(client, team_lead.login)
    create_response = await client.post(
        "/tasks", json={"title": "Workflow", "assignee_id": worker.id}
    )
    task_id = create_response.json()["id"]

    await client.post("/auth/logout")
    await _login(client, worker.login)

    invalid_jump = await client.patch(f"/tasks/{task_id}", json={"status_code": "DONE"})
    assert invalid_jump.status_code == 400

    forbidden_field = await client.patch(f"/tasks/{task_id}", json={"title": "Новое название"})
    assert forbidden_field.status_code == 403

    to_in_progress = await client.patch(
        f"/tasks/{task_id}", json={"status_code": "IN_PROGRESS"}
    )
    assert to_in_progress.status_code == 200
    assert to_in_progress.json()["status"]["code"] == "IN_PROGRESS"

    to_done = await client.patch(f"/tasks/{task_id}", json={"status_code": "DONE"})
    assert to_done.status_code == 200
    body = to_done.json()
    assert body["status"]["code"] == "DONE"
    assert body["completed_at"] is not None


async def test_admin_can_delete_any_task(client: AsyncClient, db: AsyncSession) -> None:
    team_lead = await create_user(
        db,
        login="tl_delete",
        email="tl_delete@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db,
        login="worker_delete",
        email="worker_delete@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
    )
    await create_team(db, name="Team Delete", team_lead_id=team_lead.id, member_ids=(worker.id,))
    admin = await create_user(
        db,
        login="admin_delete",
        email="admin_delete@example.com",
        password="password123",
        role_code=RoleCode.ADMIN,
    )

    await _login(client, team_lead.login)
    create_response = await client.post(
        "/tasks", json={"title": "К удалению", "assignee_id": worker.id}
    )
    task_id = create_response.json()["id"]

    await client.post("/auth/logout")
    await _login(client, admin.login)
    delete_response = await client.delete(f"/tasks/{task_id}")

    assert delete_response.status_code == 204

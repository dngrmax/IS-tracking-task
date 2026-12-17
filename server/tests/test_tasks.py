import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import RoleCode, UserStatusCode
from app.websocket.manager import connection_manager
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


async def test_task_dates_require_timezone_and_accept_iso_offsets(
    client: AsyncClient, db: AsyncSession
) -> None:
    team_lead = await create_user(
        db, login="tl_task_timezone", email="tl_task_timezone@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db, login="worker_task_timezone", email="worker_task_timezone@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    await create_team(db, name="Task Timezone Team", team_lead_id=team_lead.id, member_ids=(worker.id,))
    await _login(client, team_lead.login)

    base = {"title": "Проверка даты", "assignee_id": worker.id}
    naive = await client.post("/tasks", json={**base, "due_date": "2026-12-11T12:00:00"})
    assert naive.status_code == 422
    assert "часовой пояс" in naive.json()["detail"][0]["msg"]

    created = await client.post("/tasks", json={**base, "due_date": "2026-12-11T12:00:00Z"})
    assert created.status_code == 201
    task_id = created.json()["id"]
    offset_update = await client.patch(
        f"/tasks/{task_id}", json={"due_date": "2026-12-12T12:00:00+03:00"}
    )
    assert offset_update.status_code == 200
    cleared = await client.patch(f"/tasks/{task_id}", json={"due_date": None})
    assert cleared.status_code == 200

    naive_update = await client.patch(
        f"/tasks/{task_id}", json={"due_date": "2026-12-12T12:00:00"}
    )
    assert naive_update.status_code == 422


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

    non_standard_jump = await client.patch(f"/tasks/{task_id}", json={"status_code": "DONE"})
    assert non_standard_jump.status_code == 200
    assert non_standard_jump.json()["status"]["code"] == "DONE"

    forbidden_field = await client.patch(f"/tasks/{task_id}", json={"title": "Новое название"})
    assert forbidden_field.status_code == 403

    allowed_description = await client.patch(
        f"/tasks/{task_id}", json={"description": "Уточнение от исполнителя"}
    )
    assert allowed_description.status_code == 200
    assert allowed_description.json()["description"] == "Уточнение от исполнителя"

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


async def test_create_task_with_team_id_sets_team(client: AsyncClient, db: AsyncSession) -> None:
    team_lead = await create_user(
        db,
        login="tl_team_tag",
        email="tl_team_tag@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db,
        login="worker_team_tag",
        email="worker_team_tag@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
    )
    team = await create_team(db, name="Team Tag", team_lead_id=team_lead.id, member_ids=(worker.id,))

    await _login(client, team_lead.login)
    response = await client.post(
        "/tasks",
        json={"title": "Задача с командой", "assignee_id": worker.id, "team_id": team.id},
    )

    assert response.status_code == 201
    assert response.json()["team"]["id"] == team.id


async def test_team_lead_cannot_tag_task_with_team_they_dont_lead(
    client: AsyncClient, db: AsyncSession
) -> None:
    team_lead = await create_user(
        db,
        login="tl_own_team",
        email="tl_own_team@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    other_lead = await create_user(
        db,
        login="tl_other_team",
        email="tl_other_team@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db,
        login="worker_own_team",
        email="worker_own_team@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
    )
    await create_team(db, name="Own Team", team_lead_id=team_lead.id, member_ids=(worker.id,))
    other_team = await create_team(db, name="Other Team", team_lead_id=other_lead.id)

    await _login(client, team_lead.login)
    response = await client.post(
        "/tasks",
        json={"title": "Чужая команда", "assignee_id": worker.id, "team_id": other_team.id},
    )

    assert response.status_code == 403


async def test_admin_can_tag_task_with_any_team(client: AsyncClient, db: AsyncSession) -> None:
    team_lead = await create_user(
        db,
        login="tl_admin_tag",
        email="tl_admin_tag@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db,
        login="worker_admin_tag",
        email="worker_admin_tag@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
    )
    team = await create_team(db, name="Admin Tag Team", team_lead_id=team_lead.id, member_ids=(worker.id,))
    admin = await create_user(
        db,
        login="admin_tag",
        email="admin_tag@example.com",
        password="password123",
        role_code=RoleCode.ADMIN,
    )

    await _login(client, admin.login)
    response = await client.post(
        "/tasks",
        json={"title": "Задача админа", "assignee_id": worker.id, "team_id": team.id},
    )

    assert response.status_code == 201
    assert response.json()["team"]["id"] == team.id


async def test_task_without_team_has_null_team_field(client: AsyncClient, db: AsyncSession) -> None:
    team_lead = await create_user(
        db,
        login="tl_no_team",
        email="tl_no_team@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db,
        login="worker_no_team",
        email="worker_no_team@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
    )
    await create_team(db, name="No Team Tag", team_lead_id=team_lead.id, member_ids=(worker.id,))

    await _login(client, team_lead.login)
    response = await client.post(
        "/tasks", json={"title": "Без команды", "assignee_id": worker.id}
    )

    assert response.status_code == 201
    assert response.json()["team"] is None


async def test_update_task_clears_team_id(client: AsyncClient, db: AsyncSession) -> None:
    team_lead = await create_user(
        db,
        login="tl_clear_team",
        email="tl_clear_team@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db,
        login="worker_clear_team",
        email="worker_clear_team@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
    )
    team = await create_team(db, name="Clear Team", team_lead_id=team_lead.id, member_ids=(worker.id,))

    await _login(client, team_lead.login)
    create_response = await client.post(
        "/tasks",
        json={"title": "Очистить команду", "assignee_id": worker.id, "team_id": team.id},
    )
    task_id = create_response.json()["id"]
    assert create_response.json()["team"]["id"] == team.id

    clear_response = await client.patch(f"/tasks/{task_id}", json={"team_id": None})

    assert clear_response.status_code == 200
    assert clear_response.json()["team"] is None


async def test_list_tasks_filters_by_team_id(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db,
        login="admin_team_filter",
        email="admin_team_filter@example.com",
        password="password123",
        role_code=RoleCode.ADMIN,
    )
    lead_a = await create_user(
        db,
        login="tl_filter_a",
        email="tl_filter_a@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    lead_b = await create_user(
        db,
        login="tl_filter_b",
        email="tl_filter_b@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    worker_a = await create_user(
        db,
        login="worker_filter_a",
        email="worker_filter_a@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
    )
    worker_b = await create_user(
        db,
        login="worker_filter_b",
        email="worker_filter_b@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
    )
    team_a = await create_team(db, name="Filter Team A", team_lead_id=lead_a.id, member_ids=(worker_a.id,))
    team_b = await create_team(db, name="Filter Team B", team_lead_id=lead_b.id, member_ids=(worker_b.id,))

    await _login(client, admin.login)
    resp_a = await client.post(
        "/tasks", json={"title": "Задача команды A", "assignee_id": worker_a.id, "team_id": team_a.id}
    )
    resp_b = await client.post(
        "/tasks", json={"title": "Задача команды B", "assignee_id": worker_b.id, "team_id": team_b.id}
    )
    assert resp_a.status_code == 201
    assert resp_b.status_code == 201

    admin_filtered = await client.get("/tasks", params={"team_id": team_a.id})
    assert admin_filtered.status_code == 200
    assert {t["title"] for t in admin_filtered.json()} == {"Задача команды A"}

    await client.post("/auth/logout")
    await _login(client, lead_a.login)
    lead_own_team = await client.get("/tasks", params={"team_id": team_a.id})
    lead_other_team = await client.get("/tasks", params={"team_id": team_b.id})
    assert {t["title"] for t in lead_own_team.json()} == {"Задача команды A"}
    assert lead_other_team.json() == []

    await client.post("/auth/logout")
    await _login(client, worker_a.login)
    worker_own_team = await client.get("/tasks", params={"team_id": team_a.id})
    worker_other_team = await client.get("/tasks", params={"team_id": team_b.id})
    assert {t["title"] for t in worker_own_team.json()} == {"Задача команды A"}
    assert worker_other_team.json() == []


async def test_create_task_rejects_inactive_assignee(client: AsyncClient, db: AsyncSession) -> None:
    team_lead = await create_user(
        db,
        login="tl_inactive_assignee",
        email="tl_inactive_assignee@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db,
        login="worker_inactive",
        email="worker_inactive@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
        is_active=False,
    )
    await create_team(db, name="Inactive Assignee Team", team_lead_id=team_lead.id, member_ids=(worker.id,))

    await _login(client, team_lead.login)
    response = await client.post(
        "/tasks", json={"title": "Деактивированному", "assignee_id": worker.id}
    )

    assert response.status_code == 400


async def test_create_task_rejects_rejected_assignee(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db,
        login="admin_rejected_assignee",
        email="admin_rejected_assignee@example.com",
        password="password123",
        role_code=RoleCode.ADMIN,
    )
    worker = await create_user(
        db,
        login="worker_rejected",
        email="worker_rejected@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
        status=UserStatusCode.REJECTED,
    )

    await _login(client, admin.login)
    response = await client.post(
        "/tasks", json={"title": "Отклонённому", "assignee_id": worker.id}
    )

    assert response.status_code == 400


async def test_update_task_rejects_reassign_to_inactive_worker(
    client: AsyncClient, db: AsyncSession
) -> None:
    team_lead = await create_user(
        db,
        login="tl_reassign_inactive",
        email="tl_reassign_inactive@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db,
        login="worker_reassign_from",
        email="worker_reassign_from@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
    )
    inactive_worker = await create_user(
        db,
        login="worker_reassign_to_inactive",
        email="worker_reassign_to_inactive@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
        is_active=False,
    )
    await create_team(
        db,
        name="Reassign Team",
        team_lead_id=team_lead.id,
        member_ids=(worker.id, inactive_worker.id),
    )

    await _login(client, team_lead.login)
    create_response = await client.post(
        "/tasks", json={"title": "Переназначить", "assignee_id": worker.id}
    )
    task_id = create_response.json()["id"]

    response = await client.patch(
        f"/tasks/{task_id}", json={"assignee_id": inactive_worker.id}
    )

    assert response.status_code == 400


async def test_update_task_unrelated_field_still_works_when_assignee_became_inactive(
    client: AsyncClient, db: AsyncSession
) -> None:
    """Регрессия: клиент всегда пересылает assignee_id при сохранении —

    если бы проверка is_active срабатывала даже без реального изменения
    исполнителя, редактор не смог бы поменять даже заголовок задачи после
    того, как её текущий исполнитель был деактивирован.
    """
    team_lead = await create_user(
        db,
        login="tl_unrelated_update",
        email="tl_unrelated_update@example.com",
        password="password123",
        role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db,
        login="worker_unrelated_update",
        email="worker_unrelated_update@example.com",
        password="password123",
        role_code=RoleCode.WORKER,
    )
    await create_team(
        db, name="Unrelated Update Team", team_lead_id=team_lead.id, member_ids=(worker.id,)
    )

    await _login(client, team_lead.login)
    create_response = await client.post(
        "/tasks", json={"title": "Старое название", "assignee_id": worker.id}
    )
    task_id = create_response.json()["id"]

    worker.is_active = False
    await db.commit()

    response = await client.patch(
        f"/tasks/{task_id}",
        json={"title": "Новое название", "assignee_id": worker.id},
    )

    assert response.status_code == 200
    assert response.json()["title"] == "Новое название"


async def test_team_lead_works_on_task_assigned_to_them_as_assignee(
    client: AsyncClient, db: AsyncSession
) -> None:
    admin = await create_user(
        db, login="admin_tl_assignee", email="admin_tl_assignee@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    team_lead = await create_user(
        db, login="tl_assignee", email="tl_assignee@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )

    await _login(client, admin.login)
    created = await client.post("/tasks", json={"title": "Задача тимлиду", "assignee_id": team_lead.id})
    assert created.status_code == 201
    task_id = created.json()["id"]

    await _login(client, team_lead.login)
    listed = await client.get("/tasks")
    assert task_id in [t["id"] for t in listed.json()]
    assert (await client.get(f"/tasks/{task_id}")).status_code == 200

    status_response = await client.patch(f"/tasks/{task_id}", json={"status_code": "IN_PROGRESS"})
    assert status_response.status_code == 200
    assert status_response.json()["status"]["code"] == "IN_PROGRESS"

    # Задача не из его команды и создана не им — менять её как руководитель он не может.
    title_response = await client.patch(f"/tasks/{task_id}", json={"title": "Другое"})
    assert title_response.status_code == 403
    assert (await client.delete(f"/tasks/{task_id}")).status_code == 403


async def test_team_lead_cannot_manage_other_teams_task_of_shared_member(
    client: AsyncClient, db: AsyncSession
) -> None:
    lead_a = await create_user(
        db, login="tl_shared_a", email="tl_shared_a@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    lead_b = await create_user(
        db, login="tl_shared_b", email="tl_shared_b@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db, login="worker_shared", email="worker_shared@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    await create_team(db, name="Shared Team A", team_lead_id=lead_a.id, member_ids=(worker.id,))
    team_b = await create_team(db, name="Shared Team B", team_lead_id=lead_b.id, member_ids=(worker.id,))

    await _login(client, lead_b.login)
    created = await client.post(
        "/tasks", json={"title": "Задача команды B", "assignee_id": worker.id, "team_id": team_b.id}
    )
    assert created.status_code == 201
    task_id = created.json()["id"]

    await _login(client, lead_a.login)
    assert task_id not in [t["id"] for t in (await client.get("/tasks")).json()]
    assert (await client.get(f"/tasks/{task_id}")).status_code == 403
    assert (await client.patch(f"/tasks/{task_id}", json={"title": "Чужая"})).status_code == 403
    assert (await client.delete(f"/tasks/{task_id}")).status_code == 403


async def test_assignee_must_belong_to_selected_team(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db, login="admin_team_member_check", email="admin_team_member_check@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    team_lead = await create_user(
        db, login="tl_team_member_check", email="tl_team_member_check@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    outsider = await create_user(
        db, login="outsider_member_check", email="outsider_member_check@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    team = await create_team(db, name="Member Check Team", team_lead_id=team_lead.id)

    await _login(client, admin.login)
    rejected = await client.post(
        "/tasks", json={"title": "Не из команды", "assignee_id": outsider.id, "team_id": team.id}
    )
    assert rejected.status_code == 400

    created = await client.post("/tasks", json={"title": "Без команды", "assignee_id": outsider.id})
    assert created.status_code == 201
    task_id = created.json()["id"]
    retag = await client.patch(f"/tasks/{task_id}", json={"team_id": team.id})
    assert retag.status_code == 400


async def test_team_lead_can_assign_task_to_self(client: AsyncClient, db: AsyncSession) -> None:
    team_lead = await create_user(
        db, login="tl_self_assign", email="tl_self_assign@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    team = await create_team(db, name="Self Assign Team", team_lead_id=team_lead.id)

    await _login(client, team_lead.login)
    response = await client.post(
        "/tasks", json={"title": "Себе", "assignee_id": team_lead.id, "team_id": team.id}
    )

    assert response.status_code == 201


async def test_create_task_rejects_pending_assignee(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db, login="admin_pending_assignee", email="admin_pending_assignee@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    pending = await create_user(
        db, login="pending_assignee", email="pending_assignee@example.com",
        password="password123", role_code=RoleCode.WORKER, status=UserStatusCode.PENDING,
    )

    await _login(client, admin.login)
    response = await client.post("/tasks", json={"title": "Задача", "assignee_id": pending.id})

    assert response.status_code == 400


@pytest.mark.parametrize("title", ["", "   ", "x" * 201])
async def test_update_task_rejects_invalid_title(
    client: AsyncClient, db: AsyncSession, title: str
) -> None:
    admin = await create_user(
        db, login="admin_bad_title", email="admin_bad_title@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    worker = await create_user(
        db, login="worker_bad_title", email="worker_bad_title@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )

    await _login(client, admin.login)
    created = await client.post("/tasks", json={"title": "Нормальное", "assignee_id": worker.id})
    task_id = created.json()["id"]
    response = await client.patch(f"/tasks/{task_id}", json={"title": title})

    assert response.status_code == 422


async def test_task_events_reach_admins_team_lead_and_previous_assignee(
    client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await create_user(
        db, login="admin_ws_recipients", email="admin_ws_recipients@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    team_lead = await create_user(
        db, login="tl_ws_recipients", email="tl_ws_recipients@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    first = await create_user(
        db, login="first_ws_recipients", email="first_ws_recipients@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    second = await create_user(
        db, login="second_ws_recipients", email="second_ws_recipients@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    team = await create_team(
        db, name="WS Recipients Team", team_lead_id=team_lead.id, member_ids=(first.id, second.id)
    )

    sent: list[tuple[str, set[int]]] = []

    async def fake_send_to_users(user_ids: list[int], message: dict) -> None:
        sent.append((message["event"], set(user_ids)))

    monkeypatch.setattr(connection_manager, "send_to_users", fake_send_to_users)

    await _login(client, admin.login)
    created = await client.post(
        "/tasks", json={"title": "Событие", "assignee_id": first.id, "team_id": team.id}
    )
    assert created.status_code == 201
    event, recipients = sent[-1]
    assert event == "task.created"
    assert {admin.id, team_lead.id, first.id} <= recipients

    task_id = created.json()["id"]
    reassigned = await client.patch(f"/tasks/{task_id}", json={"assignee_id": second.id})
    assert reassigned.status_code == 200
    event, recipients = sent[-1]
    assert event == "task.updated"
    assert {first.id, second.id, team_lead.id, admin.id} <= recipients

    sent.clear()
    edited = await client.patch(
        f"/tasks/{task_id}", json={"description": "Правка описания", "status_code": "NEW"}
    )
    assert edited.status_code == 200
    assert [event for event, _ in sent] == ["task.updated"]

    sent.clear()
    changed = await client.patch(f"/tasks/{task_id}", json={"status_code": "CANCELLED"})
    assert changed.status_code == 200
    assert [event for event, _ in sent] == ["task.updated", "task.status_changed"]

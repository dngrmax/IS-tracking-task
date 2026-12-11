from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import RoleCode
from app.models.task import Task
from app.schemas.statistics import PeriodFilter, PeriodQuery
from app.services.statistics_service import StatisticsService
from tests.conftest import create_team, create_user

pytestmark = pytest.mark.asyncio


async def _login(client: AsyncClient, login: str, password: str = "password123") -> None:
    response = await client.post("/auth/login", json={"login": login, "password": password})
    assert response.status_code == 200


async def _set_created_at(db: AsyncSession, task_id: int, created_at: datetime) -> None:
    task = (await db.execute(select(Task).where(Task.id == task_id))).scalar_one()
    task.created_at = created_at
    await db.commit()


async def test_worker_sees_only_own_statistics(client: AsyncClient, db: AsyncSession) -> None:
    team_lead = await create_user(
        db, login="tl_stats_visibility", email="tl_stats_visibility@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    worker_a = await create_user(
        db, login="worker_stats_a", email="worker_stats_a@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    worker_b = await create_user(
        db, login="worker_stats_b", email="worker_stats_b@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    await create_team(
        db, name="Stats Visibility Team", team_lead_id=team_lead.id,
        member_ids=(worker_a.id, worker_b.id),
    )

    await _login(client, team_lead.login)
    await client.post("/tasks", json={"title": "Задача A1", "assignee_id": worker_a.id})
    await client.post("/tasks", json={"title": "Задача A2", "assignee_id": worker_a.id})
    await client.post("/tasks", json={"title": "Задача B1", "assignee_id": worker_b.id})

    await client.post("/auth/logout")
    await _login(client, worker_a.login)
    response = await client.get("/statistics/me")

    assert response.status_code == 200
    body = response.json()
    assert body["total_tasks"] == 2
    assert body["new_tasks"] == 2
    assert body["completed_tasks"] == 0


async def test_worker_cannot_access_team_or_admin_statistics(
    client: AsyncClient, db: AsyncSession
) -> None:
    admin = await create_user(
        db, login="admin_for_worker_403", email="admin_for_worker_403@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    worker = await create_user(
        db, login="worker_forbidden_stats", email="worker_forbidden_stats@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )

    await _login(client, worker.login)
    assert (await client.get("/statistics/team")).status_code == 403
    assert (await client.get("/statistics/team/users")).status_code == 403
    assert (await client.get("/statistics/team/teams")).status_code == 403
    assert (await client.get("/statistics/admin")).status_code == 403
    assert (await client.get("/statistics/admin/teams")).status_code == 403
    assert (await client.get("/statistics/admin/users")).status_code == 403
    assert (await client.get(f"/statistics/admin/users/{admin.id}")).status_code == 403


async def test_admin_forbidden_team_lead_statistics(client: AsyncClient, db: AsyncSession) -> None:
    admin = await create_user(
        db, login="admin_forbidden_team_stats", email="admin_forbidden_team_stats@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )

    await _login(client, admin.login)
    assert (await client.get("/statistics/team")).status_code == 403
    assert (await client.get("/statistics/team/users")).status_code == 403
    assert (await client.get("/statistics/team/teams")).status_code == 403


async def test_team_lead_sees_only_own_team_statistics(
    client: AsyncClient, db: AsyncSession
) -> None:
    lead_a = await create_user(
        db, login="tl_stats_a", email="tl_stats_a@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    lead_b = await create_user(
        db, login="tl_stats_b", email="tl_stats_b@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    worker_a = await create_user(
        db, login="worker_team_a", email="worker_team_a@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    worker_b = await create_user(
        db, login="worker_team_b", email="worker_team_b@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    team_a = await create_team(db, name="Stats Team A", team_lead_id=lead_a.id, member_ids=(worker_a.id,))
    team_b = await create_team(db, name="Stats Team B", team_lead_id=lead_b.id, member_ids=(worker_b.id,))

    await _login(client, lead_a.login)
    await client.post(
        "/tasks", json={"title": "Team A task", "assignee_id": worker_a.id, "team_id": team_a.id}
    )

    await client.post("/auth/logout")
    await _login(client, lead_b.login)
    for title in ("Team B task 1", "Team B task 2"):
        await client.post(
            "/tasks", json={"title": title, "assignee_id": worker_b.id, "team_id": team_b.id}
        )

    await client.post("/auth/logout")
    await _login(client, lead_a.login)

    team_summary = await client.get("/statistics/team")
    assert team_summary.status_code == 200
    assert team_summary.json()["total_tasks"] == 1

    team_users = await client.get("/statistics/team/users")
    assert team_users.status_code == 200
    logins = {row["login"] for row in team_users.json()}
    # Тимлид — участник своей команды, поэтому тоже есть в таблице.
    assert logins == {worker_a.login, lead_a.login}


async def test_team_lead_forbidden_admin_statistics(client: AsyncClient, db: AsyncSession) -> None:
    team_lead = await create_user(
        db, login="tl_forbidden_admin_stats", email="tl_forbidden_admin_stats@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )

    await _login(client, team_lead.login)
    assert (await client.get("/statistics/admin")).status_code == 403
    assert (await client.get("/statistics/admin/teams")).status_code == 403
    assert (await client.get("/statistics/admin/users")).status_code == 403


async def test_team_lead_teams_statistics_split_by_team(
    client: AsyncClient, db: AsyncSession
) -> None:
    lead = await create_user(
        db, login="tl_multi_team", email="tl_multi_team@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    worker_a = await create_user(
        db, login="worker_multi_team_a", email="worker_multi_team_a@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    worker_b = await create_user(
        db, login="worker_multi_team_b", email="worker_multi_team_b@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    team_1 = await create_team(db, name="Multi Team 1", team_lead_id=lead.id, member_ids=(worker_a.id,))
    team_2 = await create_team(db, name="Multi Team 2", team_lead_id=lead.id, member_ids=(worker_b.id,))

    await _login(client, lead.login)
    await client.post(
        "/tasks", json={"title": "T1 task", "assignee_id": worker_a.id, "team_id": team_1.id}
    )
    await client.post(
        "/tasks", json={"title": "T2 task 1", "assignee_id": worker_b.id, "team_id": team_2.id}
    )
    t2_task_2 = await client.post(
        "/tasks", json={"title": "T2 task 2", "assignee_id": worker_b.id, "team_id": team_2.id}
    )
    done_response = await client.patch(
        f"/tasks/{t2_task_2.json()['id']}", json={"status_code": "DONE"}
    )
    assert done_response.status_code == 200

    combined = await client.get("/statistics/team")
    assert combined.status_code == 200
    assert combined.json()["total_tasks"] == 3

    by_team = await client.get("/statistics/team/teams")
    assert by_team.status_code == 200
    rows = {row["team_id"]: row for row in by_team.json()}
    assert set(rows) == {team_1.id, team_2.id}
    assert rows[team_1.id]["total_tasks"] == 1
    assert rows[team_1.id]["completed_tasks"] == 0
    assert rows[team_2.id]["total_tasks"] == 2
    assert rows[team_2.id]["completed_tasks"] == 1


async def test_worker_teams_statistics_split_by_tagged_team(
    client: AsyncClient, db: AsyncSession
) -> None:
    lead = await create_user(
        db, login="tl_worker_multi_team", email="tl_worker_multi_team@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db, login="worker_in_two_teams", email="worker_in_two_teams@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    team_1 = await create_team(db, name="Worker Team 1", team_lead_id=lead.id, member_ids=(worker.id,))
    team_2 = await create_team(db, name="Worker Team 2", team_lead_id=lead.id, member_ids=(worker.id,))
    team_3 = await create_team(db, name="Worker Team 3", team_lead_id=lead.id, member_ids=(worker.id,))

    await _login(client, lead.login)
    await client.post(
        "/tasks", json={"title": "Team 1 task", "assignee_id": worker.id, "team_id": team_1.id}
    )
    await client.post(
        "/tasks", json={"title": "Team 2 task", "assignee_id": worker.id, "team_id": team_2.id}
    )
    await client.post("/tasks", json={"title": "Untagged task", "assignee_id": worker.id})

    await client.post("/auth/logout")
    await _login(client, worker.login)

    overall = await client.get("/statistics/me")
    assert overall.status_code == 200
    assert overall.json()["total_tasks"] == 3

    by_team = await client.get("/statistics/me/teams")
    assert by_team.status_code == 200
    rows = {row["team_id"]: row for row in by_team.json()}
    assert set(rows) == {team_1.id, team_2.id, team_3.id}
    assert rows[team_1.id]["total_tasks"] == 1
    assert rows[team_2.id]["total_tasks"] == 1
    assert rows[team_3.id]["total_tasks"] == 0


async def test_admin_gets_global_team_and_user_statistics(
    client: AsyncClient, db: AsyncSession
) -> None:
    admin = await create_user(
        db, login="admin_stats_full", email="admin_stats_full@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    team_lead = await create_user(
        db, login="tl_admin_stats", email="tl_admin_stats@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db, login="worker_admin_stats", email="worker_admin_stats@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    team = await create_team(
        db, name="Admin Stats Team", team_lead_id=team_lead.id, member_ids=(worker.id,)
    )

    await _login(client, team_lead.login)
    create_response = await client.post(
        "/tasks", json={"title": "Admin stats task", "assignee_id": worker.id, "team_id": team.id}
    )
    task_id = create_response.json()["id"]
    done_response = await client.patch(f"/tasks/{task_id}", json={"status_code": "DONE"})
    assert done_response.status_code == 200

    await client.post("/auth/logout")
    await _login(client, admin.login)

    global_stats = await client.get("/statistics/admin")
    assert global_stats.status_code == 200
    assert global_stats.json()["total_tasks"] >= 1
    assert global_stats.json()["completed_tasks"] >= 1

    teams_stats = await client.get("/statistics/admin/teams")
    assert teams_stats.status_code == 200
    team_row = next(row for row in teams_stats.json() if row["team_id"] == team.id)
    assert team_row["total_tasks"] == 1
    assert team_row["completed_tasks"] == 1
    assert team_row["completion_rate"] == 100.0
    assert team_row["avg_completion_hours"] is not None
    assert team_row["on_time_completion_rate"] is None  # у задачи не было due_date

    users_stats = await client.get("/statistics/admin/users")
    assert users_stats.status_code == 200
    worker_row = next(row for row in users_stats.json() if row["user_id"] == worker.id)
    assert worker_row["total_tasks"] == 1
    assert worker_row["completed_tasks"] == 1
    assert team.name in worker_row["teams"]
    assert worker_row["avg_completion_hours"] is not None
    assert worker_row["on_time_completion_rate"] is None  # у задачи не было due_date

    single_user_stats = await client.get(f"/statistics/admin/users/{worker.id}")
    assert single_user_stats.status_code == 200
    assert single_user_stats.json()["total_tasks"] == 1
    assert single_user_stats.json()["avg_completion_hours"] is not None


async def test_overdue_and_completion_rate_calculation(
    client: AsyncClient, db: AsyncSession
) -> None:
    team_lead = await create_user(
        db, login="tl_rate_calc", email="tl_rate_calc@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db, login="worker_rate_calc", email="worker_rate_calc@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    await create_team(db, name="Rate Calc Team", team_lead_id=team_lead.id, member_ids=(worker.id,))

    await _login(client, team_lead.login)
    past_due = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()

    overdue_task = await client.post(
        "/tasks",
        json={"title": "Просроченная", "assignee_id": worker.id, "due_date": past_due},
    )
    done_task = await client.post(
        "/tasks", json={"title": "Выполненная", "assignee_id": worker.id}
    )
    new_task = await client.post("/tasks", json={"title": "Новая", "assignee_id": worker.id})

    assert overdue_task.status_code == 201
    done_task_id = done_task.json()["id"]
    assert new_task.status_code == 201

    patch_response = await client.patch(f"/tasks/{done_task_id}", json={"status_code": "DONE"})
    assert patch_response.status_code == 200

    await client.post("/auth/logout")
    await _login(client, worker.login)
    response = await client.get("/statistics/me")

    assert response.status_code == 200
    body = response.json()
    assert body["total_tasks"] == 3
    assert body["completed_tasks"] == 1
    assert body["overdue_tasks"] == 1
    assert body["new_tasks"] == 2
    assert body["completion_rate"] == pytest.approx(33.3)
    assert body["overdue_rate"] == pytest.approx(33.3)
    assert body["status_breakdown"]["NEW"] == 2
    assert body["status_breakdown"]["DONE"] == 1
    assert body["cancelled_tasks"] == 0
    assert body["avg_completion_hours"] is not None
    assert body["avg_completion_hours"] >= 0
    assert body["on_time_completion_rate"] is None  # у выполненной задачи не было due_date


async def test_cancelled_and_on_time_completion_metrics(
    client: AsyncClient, db: AsyncSession
) -> None:
    admin = await create_user(
        db, login="admin_new_metrics", email="admin_new_metrics@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    team_lead = await create_user(
        db, login="tl_new_metrics", email="tl_new_metrics@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db, login="worker_new_metrics", email="worker_new_metrics@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    team = await create_team(
        db, name="New Metrics Team", team_lead_id=team_lead.id, member_ids=(worker.id,)
    )

    await _login(client, team_lead.login)
    future_due = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    on_time_task = await client.post(
        "/tasks",
        json={"title": "В срок", "assignee_id": worker.id, "due_date": future_due, "team_id": team.id},
    )
    cancelled_task = await client.post(
        "/tasks", json={"title": "Отменённая", "assignee_id": worker.id, "team_id": team.id}
    )
    assert on_time_task.status_code == 201 and cancelled_task.status_code == 201

    await client.post("/auth/logout")
    await _login(client, worker.login)
    done_response = await client.patch(
        f"/tasks/{on_time_task.json()['id']}", json={"status_code": "DONE"}
    )
    assert done_response.status_code == 200
    cancel_response = await client.patch(
        f"/tasks/{cancelled_task.json()['id']}", json={"status_code": "CANCELLED"}
    )
    assert cancel_response.status_code == 200

    response = await client.get("/statistics/me")
    assert response.status_code == 200
    body = response.json()
    assert body["cancelled_tasks"] == 1
    assert body["on_time_completion_rate"] == pytest.approx(100.0)

    await client.post("/auth/logout")
    await _login(client, admin.login)
    teams_stats = await client.get("/statistics/admin/teams")
    assert teams_stats.status_code == 200
    team_row = next(row for row in teams_stats.json() if row["team_id"] == team.id)
    assert team_row["on_time_completion_rate"] == pytest.approx(100.0)
    assert team_row["avg_completion_hours"] is not None

    users_stats = await client.get("/statistics/admin/users")
    assert users_stats.status_code == 200
    worker_row = next(row for row in users_stats.json() if row["user_id"] == worker.id)
    assert worker_row["on_time_completion_rate"] == pytest.approx(100.0)
    assert worker_row["avg_completion_hours"] is not None


async def test_period_filter_excludes_older_tasks(client: AsyncClient, db: AsyncSession) -> None:
    team_lead = await create_user(
        db, login="tl_period_filter", email="tl_period_filter@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db, login="worker_period_filter", email="worker_period_filter@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    await create_team(
        db, name="Period Filter Team", team_lead_id=team_lead.id, member_ids=(worker.id,)
    )

    await _login(client, team_lead.login)
    recent = await client.post("/tasks", json={"title": "Свежая", "assignee_id": worker.id})
    old = await client.post("/tasks", json={"title": "Старая", "assignee_id": worker.id})
    assert recent.status_code == 201 and old.status_code == 201

    await _set_created_at(db, old.json()["id"], datetime.now(timezone.utc) - timedelta(days=60))

    await client.post("/auth/logout")
    await _login(client, worker.login)

    all_time = await client.get("/statistics/me", params={"period": "ALL_TIME"})
    assert all_time.json()["total_tasks"] == 2

    this_month = await client.get("/statistics/me", params={"period": "MONTH"})
    assert this_month.json()["total_tasks"] == 1

    custom_range = await client.get(
        "/statistics/me",
        params={
            "period": "CUSTOM",
            "date_from": (datetime.now(timezone.utc) - timedelta(days=90)).isoformat(),
            "date_to": (datetime.now(timezone.utc) - timedelta(days=30)).isoformat(),
        },
    )
    assert custom_range.json()["total_tasks"] == 1

    missing_date_from = await client.get("/statistics/me", params={"period": "CUSTOM"})
    assert missing_date_from.status_code == 400

    date_to_before_date_from = await client.get(
        "/statistics/me",
        params={
            "period": "CUSTOM",
            "date_from": datetime.now(timezone.utc).isoformat(),
            "date_to": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
        },
    )
    assert date_to_before_date_from.status_code == 400

    date_from_in_future = await client.get(
        "/statistics/me",
        params={
            "period": "CUSTOM",
            "date_from": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        },
    )
    assert date_from_in_future.status_code == 400


async def test_team_statistics_count_tasks_by_team_field(
    client: AsyncClient, db: AsyncSession
) -> None:
    admin = await create_user(
        db, login="admin_team_field_stats", email="admin_team_field_stats@example.com",
        password="password123", role_code=RoleCode.ADMIN,
    )
    lead = await create_user(
        db, login="tl_team_field_stats", email="tl_team_field_stats@example.com",
        password="password123", role_code=RoleCode.TEAM_LEAD,
    )
    worker = await create_user(
        db, login="worker_team_field_stats", email="worker_team_field_stats@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    team_1 = await create_team(db, name="Field Stats 1", team_lead_id=lead.id, member_ids=(worker.id,))
    team_2 = await create_team(db, name="Field Stats 2", team_lead_id=lead.id, member_ids=(worker.id,))

    await _login(client, admin.login)
    await client.post("/tasks", json={"title": "Команда 1", "assignee_id": worker.id, "team_id": team_1.id})
    await client.post("/tasks", json={"title": "Без команды", "assignee_id": worker.id})

    rows = {row["team_id"]: row for row in (await client.get("/statistics/admin/teams")).json()}
    # Участник двух команд не учитывается дважды, задача без команды — ни в одной.
    assert rows[team_1.id]["total_tasks"] == 1
    assert rows[team_2.id]["total_tasks"] == 0

    await client.post("/auth/logout")
    await _login(client, lead.login)
    assert (await client.get("/statistics/team")).json()["total_tasks"] == 1


def test_week_boundary_uses_client_utc_offset() -> None:
    service = StatisticsService(None, None, None)  # type: ignore[arg-type]
    start, end = service._resolve_period(PeriodQuery(period=PeriodFilter.WEEK, utc_offset_minutes=180))

    assert end is None
    local_start = start.astimezone(timezone(timedelta(minutes=180)))
    assert local_start.weekday() == 0
    assert (local_start.hour, local_start.minute) == (0, 0)


async def test_utc_offset_is_validated(client: AsyncClient, db: AsyncSession) -> None:
    worker = await create_user(
        db, login="worker_bad_offset", email="worker_bad_offset@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )

    await _login(client, worker.login)
    response = await client.get("/statistics/me", params={"period": "WEEK", "utc_offset_minutes": 10000})

    assert response.status_code == 422


async def test_custom_statistics_dates_require_timezone(client: AsyncClient, db: AsyncSession) -> None:
    worker = await create_user(
        db, login="worker_stats_timezone", email="worker_stats_timezone@example.com",
        password="password123", role_code=RoleCode.WORKER,
    )
    await _login(client, worker.login)

    naive_from = await client.get(
        "/statistics/me", params={"period": "CUSTOM", "date_from": "2026-12-01T00:00:00"}
    )
    assert naive_from.status_code == 422
    assert "часовой пояс" in naive_from.json()["detail"][0]["msg"]
    assert naive_from.json()["detail"][0]["loc"] == ["query", "date_from"]

    naive_to = await client.get(
        "/statistics/me",
        params={
            "period": "CUSTOM",
            "date_from": "2026-12-01T00:00:00Z",
            "date_to": "2026-12-11T00:00:00",
        },
    )
    assert naive_to.status_code == 422

    valid = await client.get(
        "/statistics/me",
        params={
            "period": "CUSTOM",
            "date_from": "2026-12-01T00:00:00+03:00",
            "date_to": "2026-12-11T00:00:00Z",
        },
    )
    assert valid.status_code == 200

from app.models.dto import (
    RoleCode,
    StatisticsSummaryDto,
    TaskDto,
    TaskStatusCode,
    TeamDto,
    TeamStatisticsDto,
    UserDto,
    UserStatisticsDto,
    UserStatus,
)

USER_JSON = {
    "id": 2,
    "email": "worker1@example.com",
    "login": "worker1",
    "role": {"id": 1, "code": "WORKER", "name": "Сотрудник"},
    "status": "APPROVED",
    "is_active": True,
    "created_at": "2026-09-21T19:27:00.260781Z",
}

TASK_JSON = {
    "id": 1,
    "title": "Написать отчёт",
    "description": "Квартальный отчёт",
    "creator": {"id": 3, "login": "lead1", "email": "lead1@example.com", "is_active": True, "status": "APPROVED"},
    "assignee": {"id": 2, "login": "worker1", "email": "worker1@example.com", "is_active": True, "status": "APPROVED"},
    "status": {"id": 1, "code": "NEW", "name": "Новая", "is_final": False},
    "created_at": "2026-09-21T19:27:18.342484Z",
    "due_date": None,
    "completed_at": None,
    "team": None,
}

TEAM_JSON = {
    "id": 1,
    "name": "Backend team",
    "team_lead": {"id": 3, "login": "lead1", "email": "lead1@example.com", "is_active": True, "status": "APPROVED"},
    "members": [
        {"id": 2, "login": "worker1", "email": "worker1@example.com", "is_active": True, "status": "APPROVED"},
        {"id": 4, "login": "worker2", "email": "worker2@example.com", "is_active": False, "status": "APPROVED"},
    ],
}


def test_user_dto_from_dict_parses_nested_role() -> None:
    user = UserDto.from_dict(USER_JSON)

    assert user.id == 2
    assert user.login == "worker1"
    assert user.role.code == RoleCode.WORKER
    assert user.status == UserStatus.APPROVED
    assert user.is_active is True
    assert user.created_at.year == 2026


def test_user_brief_dto_carries_is_active_and_status() -> None:
    team = TeamDto.from_dict(TEAM_JSON)

    assert team.members[0].is_active is True
    assert team.members[0].status == UserStatus.APPROVED
    assert team.members[1].is_active is False


def test_task_dto_from_dict_parses_nested_entities() -> None:
    task = TaskDto.from_dict(TASK_JSON)

    assert task.id == 1
    assert task.title == "Написать отчёт"
    assert task.creator.login == "lead1"
    assert task.assignee.login == "worker1"
    assert task.status.code == TaskStatusCode.NEW
    assert task.status.is_final is False
    assert task.due_date is None
    assert task.completed_at is None


def test_task_dto_team_is_none_when_absent() -> None:
    task = TaskDto.from_dict(TASK_JSON)

    assert task.team is None


def test_task_dto_parses_team_when_present() -> None:
    data = dict(TASK_JSON, team={"id": 5, "name": "Backend team"})
    task = TaskDto.from_dict(data)

    assert task.team is not None
    assert task.team.id == 5


STATISTICS_SUMMARY_JSON = {
    "total_tasks": 10,
    "new_tasks": 3,
    "in_progress_tasks": 4,
    "completed_tasks": 2,
    "overdue_tasks": 1,
    "cancelled_tasks": 1,
    "completion_rate": 20.0,
    "overdue_rate": 10.0,
    "avg_completion_hours": 5.5,
    "on_time_completion_rate": 50.0,
    "status_breakdown": {"NEW": 3, "IN_PROGRESS": 4, "DONE": 2, "CANCELLED": 1},
}

USER_STATISTICS_JSON = {
    "user_id": 2,
    "login": "worker1",
    "email": "worker1@example.com",
    "teams": ["Backend team"],
    "total_tasks": 5,
    "new_tasks": 1,
    "in_progress_tasks": 2,
    "completed_tasks": 2,
    "overdue_tasks": 0,
    "completion_rate": 40.0,
    "avg_completion_hours": 8.5,
    "on_time_completion_rate": 100.0,
}

TEAM_STATISTICS_JSON = {
    "team_id": 1,
    "team_name": "Backend team",
    "total_tasks": 8,
    "new_tasks": 2,
    "in_progress_tasks": 3,
    "completed_tasks": 3,
    "overdue_tasks": 0,
    "completion_rate": 37.5,
    "overdue_rate": 0.0,
    "avg_completion_hours": 12.0,
    "on_time_completion_rate": 66.7,
    "status_breakdown": {"NEW": 2, "IN_PROGRESS": 3, "DONE": 3, "CANCELLED": 0},
}


def test_statistics_summary_dto_parses_status_breakdown() -> None:
    summary = StatisticsSummaryDto.from_dict(STATISTICS_SUMMARY_JSON)

    assert summary.total_tasks == 10
    assert summary.completion_rate == 20.0
    assert summary.status_breakdown["DONE"] == 2
    assert summary.cancelled_tasks == 1
    assert summary.avg_completion_hours == 5.5
    assert summary.on_time_completion_rate == 50.0


def test_statistics_summary_dto_handles_none_optional_metrics() -> None:
    data = dict(STATISTICS_SUMMARY_JSON, avg_completion_hours=None, on_time_completion_rate=None)
    summary = StatisticsSummaryDto.from_dict(data)

    assert summary.avg_completion_hours is None
    assert summary.on_time_completion_rate is None


def test_user_statistics_dto_parses_teams_list() -> None:
    stats = UserStatisticsDto.from_dict(USER_STATISTICS_JSON)

    assert stats.login == "worker1"
    assert stats.teams == ["Backend team"]
    assert stats.completion_rate == 40.0
    assert stats.avg_completion_hours == 8.5
    assert stats.on_time_completion_rate == 100.0


def test_team_statistics_dto_parses_status_breakdown() -> None:
    stats = TeamStatisticsDto.from_dict(TEAM_STATISTICS_JSON)

    assert stats.team_name == "Backend team"
    assert stats.status_breakdown["IN_PROGRESS"] == 3
    assert stats.avg_completion_hours == 12.0
    assert stats.on_time_completion_rate == 66.7


def test_task_dto_parses_optional_dates_when_present() -> None:
    data = dict(
        TASK_JSON,
        due_date="2026-10-01T12:00:00Z",
        completed_at="2026-09-25T08:30:00Z",
        status={"id": 3, "code": "DONE", "name": "Выполнена", "is_final": True},
    )
    task = TaskDto.from_dict(data)

    assert task.due_date is not None
    assert task.completed_at is not None
    assert task.status.is_final is True


def test_team_dto_from_dict_parses_lead_and_members() -> None:
    team = TeamDto.from_dict(TEAM_JSON)

    assert team.id == 1
    assert team.name == "Backend team"
    assert team.team_lead.login == "lead1"
    assert [m.login for m in team.members] == ["worker1", "worker2"]


def test_team_dto_handles_empty_members() -> None:
    data = dict(TEAM_JSON, members=[])
    team = TeamDto.from_dict(data)
    assert team.members == []

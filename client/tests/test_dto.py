from app.models.dto import RoleCode, TaskDto, TaskStatusCode, TeamDto, UserDto, UserStatus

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
    "creator": {"id": 3, "login": "lead1", "email": "lead1@example.com"},
    "assignee": {"id": 2, "login": "worker1", "email": "worker1@example.com"},
    "status": {"id": 1, "code": "NEW", "name": "Новая", "is_final": False},
    "created_at": "2026-09-21T19:27:18.342484Z",
    "due_date": None,
    "completed_at": None,
}

TEAM_JSON = {
    "id": 1,
    "name": "Backend team",
    "team_lead": {"id": 3, "login": "lead1", "email": "lead1@example.com"},
    "members": [
        {"id": 2, "login": "worker1", "email": "worker1@example.com"},
        {"id": 4, "login": "worker2", "email": "worker2@example.com"},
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

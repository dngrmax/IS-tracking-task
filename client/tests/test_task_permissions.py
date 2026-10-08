from app.models.dto import TaskDto, UserDto
from app.ui.tasks.task_form_dialog import _can_manage_task
from tests.test_ws_events import TASK_MESSAGE, USER_MESSAGE


def _user(user_id: int, role_code: str) -> UserDto:
    data = dict(USER_MESSAGE["data"]["user"])
    data["id"] = user_id
    data["role"] = {"id": 1, "code": role_code, "name": role_code}
    return UserDto.from_dict(data)


def _task(team_id: int | None) -> TaskDto:
    data = dict(TASK_MESSAGE["data"]["task"])  # создатель id=3, исполнитель id=2
    data["team"] = {"id": team_id, "name": "Команда"} if team_id is not None else None
    return TaskDto.from_dict(data)


def test_admin_manages_any_task() -> None:
    assert _can_manage_task(_user(9, "ADMIN"), _task(None), frozenset()) is True


def test_worker_never_manages_task() -> None:
    assert _can_manage_task(_user(2, "WORKER"), _task(None), frozenset()) is False


def test_team_lead_manages_tasks_of_led_team_and_own_tasks() -> None:
    lead = _user(7, "TEAM_LEAD")
    assert _can_manage_task(lead, None, frozenset()) is True  # создание новой задачи
    assert _can_manage_task(lead, _task(10), frozenset({10})) is True
    assert _can_manage_task(lead, _task(11), frozenset({10})) is False
    assert _can_manage_task(lead, _task(None), frozenset({10})) is False
    assert _can_manage_task(_user(3, "TEAM_LEAD"), _task(11), frozenset()) is True  # создатель

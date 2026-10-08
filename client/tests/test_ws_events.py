from app.websocket.events import TaskEvent, UserEvent, parse_event

TASK_MESSAGE = {
    "event": "task.status_changed",
    "data": {
        "task": {
            "id": 1,
            "title": "Написать отчёт",
            "description": None,
            "creator": {"id": 3, "login": "lead1", "email": "lead1@example.com", "is_active": True, "status": "APPROVED"},
            "assignee": {"id": 2, "login": "worker1", "email": "worker1@example.com", "is_active": True, "status": "APPROVED"},
            "status": {"id": 2, "code": "IN_PROGRESS", "name": "В работе", "is_final": False},
            "created_at": "2026-09-21T19:27:18.342484Z",
            "due_date": None,
            "completed_at": None,
            "team": None,
        }
    },
}

USER_MESSAGE = {
    "event": "user.registration_pending",
    "data": {
        "user": {
            "id": 5,
            "email": "new@example.com",
            "login": "newuser",
            "role": {"id": 1, "code": "WORKER", "name": "Сотрудник"},
            "status": "PENDING",
            "is_active": True,
            "created_at": "2026-09-21T19:27:18.342484Z",
        }
    },
}


def test_parse_event_recognizes_task_event() -> None:
    event = parse_event(TASK_MESSAGE)
    assert isinstance(event, TaskEvent)
    assert event.name == "task.status_changed"
    assert event.task.id == 1
    assert event.task.status.code == "IN_PROGRESS"


def test_parse_event_recognizes_user_event() -> None:
    event = parse_event(USER_MESSAGE)
    assert isinstance(event, UserEvent)
    assert event.name == "user.registration_pending"
    assert event.user.login == "newuser"


def test_parse_event_returns_none_for_unknown_event_name() -> None:
    assert parse_event({"event": "something.else", "data": {}}) is None


def test_parse_event_returns_none_for_malformed_message() -> None:
    assert parse_event({"event": "task.created"}) is None
    assert parse_event({}) is None


def test_parse_event_recognizes_user_updated_event() -> None:
    message = {"event": "user.updated", "data": USER_MESSAGE["data"]}
    event = parse_event(message)
    assert isinstance(event, UserEvent)
    assert event.name == "user.updated"

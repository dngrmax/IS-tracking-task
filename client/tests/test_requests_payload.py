from app.models.dto import RoleCode, TaskStatusCode
from app.models.requests import (
    RegisterRequest,
    TaskCreateRequest,
    build_task_update_payload,
    build_team_update_payload,
    build_user_update_payload,
)


def test_registration_payload_includes_explicit_consent() -> None:
    request = RegisterRequest(
        email="worker@example.com", login="worker", password="password123",
        password_confirmation="password123", personal_data_consent=True,
    )
    assert request.to_dict()["personal_data_consent"] is True


def test_task_update_payload_omits_unset_fields() -> None:
    payload = build_task_update_payload(status_code=TaskStatusCode.IN_PROGRESS)
    assert payload == {"status_code": "IN_PROGRESS"}


def test_task_update_payload_includes_explicit_none_description() -> None:
    payload = build_task_update_payload(description=None)
    assert payload == {"description": None}


def test_task_update_payload_includes_all_provided_fields() -> None:
    payload = build_task_update_payload(title="Новое название", assignee_id=5)
    assert payload == {"title": "Новое название", "assignee_id": 5}


def test_task_update_payload_includes_team_id_when_set() -> None:
    payload = build_task_update_payload(team_id=3)
    assert payload == {"team_id": 3}


def test_task_update_payload_includes_explicit_none_team_id() -> None:
    payload = build_task_update_payload(team_id=None)
    assert payload == {"team_id": None}


def test_task_create_request_includes_team_id() -> None:
    request = TaskCreateRequest(title="Задача", assignee_id=2, team_id=7)
    assert request.to_dict()["team_id"] == 7


def test_task_create_request_defaults_team_id_to_none() -> None:
    request = TaskCreateRequest(title="Задача", assignee_id=2)
    assert request.to_dict()["team_id"] is None


def test_user_update_payload_omits_unset_fields() -> None:
    payload = build_user_update_payload(role_code=RoleCode.TEAM_LEAD)
    assert payload == {"role_code": "TEAM_LEAD"}


def test_user_update_payload_empty_when_nothing_set() -> None:
    assert build_user_update_payload() == {}


def test_team_update_payload_omits_unset_fields() -> None:
    payload = build_team_update_payload(name="Новое имя")
    assert payload == {"name": "Новое имя"}


def test_team_update_payload_includes_all_provided_fields() -> None:
    payload = build_team_update_payload(name="Backend", team_lead_id=7)
    assert payload == {"name": "Backend", "team_lead_id": 7}


def test_team_update_payload_empty_when_nothing_set() -> None:
    assert build_team_update_payload() == {}

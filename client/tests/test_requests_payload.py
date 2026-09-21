from app.models.dto import RoleCode, TaskStatusCode
from app.models.requests import (
    build_task_update_payload,
    build_team_update_payload,
    build_user_update_payload,
)


def test_task_update_payload_omits_unset_fields() -> None:
    payload = build_task_update_payload(status_code=TaskStatusCode.IN_PROGRESS)
    assert payload == {"status_code": "IN_PROGRESS"}


def test_task_update_payload_includes_explicit_none_description() -> None:
    payload = build_task_update_payload(description=None)
    assert payload == {"description": None}


def test_task_update_payload_includes_all_provided_fields() -> None:
    payload = build_task_update_payload(title="Новое название", assignee_id=5)
    assert payload == {"title": "Новое название", "assignee_id": 5}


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

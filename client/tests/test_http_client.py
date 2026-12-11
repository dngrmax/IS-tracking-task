import json
from unittest.mock import MagicMock, patch

import pytest
import requests

from app.api.http_client import HttpClient
from app.core.config import Settings
from app.core.exceptions import ApiError, NetworkError

SETTINGS = Settings(api_base_url="http://api.test", ws_base_url="ws://api.test", http_timeout_seconds=5)


def _make_response(status_code: int, json_body: object = None, content: bytes = b"{}") -> MagicMock:
    response = MagicMock(spec=requests.Response)
    response.status_code = status_code
    response.content = content
    response.json.return_value = json_body
    response.text = "" if json_body is None else str(json_body)
    return response


def test_get_returns_parsed_json_on_success() -> None:
    client = HttpClient(SETTINGS)
    response = _make_response(200, {"id": 1}, content=b'{"id": 1}')

    with patch.object(client._session, "request", return_value=response) as mock_request:
        result = client.get("/tasks/1")

    assert result == {"id": 1}
    mock_request.assert_called_once()
    assert mock_request.call_args.args[1] == "http://api.test/tasks/1"


def test_delete_returns_none_on_204() -> None:
    client = HttpClient(SETTINGS)
    response = _make_response(204, content=b"")

    with patch.object(client._session, "request", return_value=response):
        result = client.delete("/tasks/1")

    assert result is None


def test_error_response_raises_api_error_with_detail() -> None:
    client = HttpClient(SETTINGS)
    response = _make_response(403, {"detail": "Недостаточно прав"}, content=b"{...}")

    with patch.object(client._session, "request", return_value=response):
        with pytest.raises(ApiError) as exc_info:
            client.get("/tasks")

    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "Недостаточно прав"


def test_validation_error_joins_pydantic_style_detail_list() -> None:
    client = HttpClient(SETTINGS)
    body = {"detail": [{"msg": "Пароли не совпадают"}, {"msg": "Логин слишком короткий"}]}
    response = _make_response(422, body, content=b"{...}")

    with patch.object(client._session, "request", return_value=response):
        with pytest.raises(ApiError) as exc_info:
            client.post("/auth/register", {})

    assert "Пароли не совпадают" in exc_info.value.detail
    assert "Логин слишком короткий" in exc_info.value.detail


def test_connection_failure_raises_network_error() -> None:
    client = HttpClient(SETTINGS)

    with patch.object(client._session, "request", side_effect=requests.exceptions.ConnectionError("refused")):
        with pytest.raises(NetworkError):
            client.get("/health")


def test_session_is_persisted_restored_and_cleared(tmp_path) -> None:
    session_file = tmp_path / "profile" / "session"
    settings = Settings(
        api_base_url="http://api.test", ws_base_url="ws://api.test",
        http_timeout_seconds=5, session_file=session_file,
    )
    client = HttpClient(settings)
    client._session.cookies.set("access_token", "jwt-value", domain="api.test", path="/")

    client.persist_session("access_token")
    saved = json.loads(session_file.read_text(encoding="utf-8"))
    assert saved["version"] == 2
    assert saved["name"] == "access_token"
    assert saved["value"] == "jwt-value"

    restored = HttpClient(settings)
    assert restored.restore_session() is True
    assert restored.cookie_value("access_token") == "jwt-value"

    restored.clear_session()
    assert not session_file.exists()
    assert HttpClient(settings).restore_session() is False


def test_restore_session_without_file_is_noop(tmp_path) -> None:
    settings = Settings(
        api_base_url="http://api.test", ws_base_url="ws://api.test",
        http_timeout_seconds=5, session_file=tmp_path / "missing",
    )

    assert HttpClient(settings).restore_session() is False

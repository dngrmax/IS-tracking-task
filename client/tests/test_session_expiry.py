import json
import time
from dataclasses import replace
from unittest.mock import MagicMock, patch

import pytest
import requests
from PySide6.QtNetwork import QAbstractSocket

from app import main
from app.api.http_client import HttpClient
from app.core.config import Settings
from app.core.exceptions import ApiError
from app.websocket.client import WebSocketClient


SETTINGS = Settings(api_base_url="http://api.test", ws_base_url="ws://api.test", http_timeout_seconds=5)


def _response(status: int) -> MagicMock:
    response = MagicMock(spec=requests.Response)
    response.status_code = status
    response.content = b'{"detail":"error"}'
    response.json.return_value = {"detail": "error"}
    response.text = "error"
    return response


@pytest.mark.parametrize("path", ["/tasks", "/auth/me"])
def test_protected_401_notifies_with_cookie_and_generation(path: str) -> None:
    events: list[tuple[str, str, int]] = []
    client = HttpClient(SETTINGS, on_unauthorized=lambda p, c, g: events.append((p, c, g)))
    client._session.cookies.set("access_token", "jwt", domain="api.test", path="/")
    generation = client.generation
    with patch.object(client._session, "request", return_value=_response(401)):
        with pytest.raises(ApiError):
            client.get(path)
    assert events == [(path, "jwt", generation)]


def test_login_401_and_permission_403_do_not_end_session() -> None:
    events: list[tuple[str, str, int]] = []
    client = HttpClient(SETTINGS, on_unauthorized=lambda p, c, g: events.append((p, c, g)))
    client._session.cookies.set("access_token", "jwt", domain="api.test", path="/")
    with patch.object(client._session, "request", return_value=_response(401)):
        with pytest.raises(ApiError):
            client.post("/auth/login", {})
    with patch.object(client._session, "request", return_value=_response(403)):
        with pytest.raises(ApiError):
            client.get("/tasks")
    assert events == []


def test_me_403_notifies_but_late_old_generation_is_ignored() -> None:
    events: list[tuple[str, str, int]] = []
    client = HttpClient(SETTINGS, on_unauthorized=lambda p, c, g: events.append((p, c, g)))
    client._session.cookies.set("access_token", "same-jwt", domain="api.test", path="/")
    old_generation = client.generation
    client.clear_session()
    client._session.cookies.set("access_token", "same-jwt", domain="api.test", path="/")
    new_generation = client.generation
    with patch.object(client._session, "request", return_value=_response(403)):
        with pytest.raises(ApiError):
            client.get("/auth/me")
    assert events[-1][2] == new_generation
    assert new_generation != old_generation


@pytest.mark.parametrize(
    "payload",
    [
        {"version": 1, "name": "access_token", "value": "x", "expires": None},
        {"version": 2, "name": "other", "value": "x", "expires": None},
        {"version": 2, "name": "access_token", "value": "x", "expires": float("nan")},
    ],
)
def test_invalid_json_session_file_is_removed(tmp_path, payload: dict[str, object]) -> None:
    path = tmp_path / "session"
    path.write_text(json.dumps(payload, allow_nan=True), encoding="utf-8")
    client = HttpClient(replace(SETTINGS, session_file=path))
    assert client.restore_session() is False
    assert not path.exists()


def test_expired_json_session_file_is_removed(tmp_path) -> None:
    path = tmp_path / "session"
    path.write_text(json.dumps({"version": 2, "name": "access_token", "value": "x", "expires": time.time() - 1}), encoding="utf-8")
    client = HttpClient(replace(SETTINGS, session_file=path))
    assert client.restore_session() is False
    assert not path.exists()


def test_legacy_session_file_is_restored(tmp_path) -> None:
    path = tmp_path / "session"
    path.write_text("access_token=legacy", encoding="utf-8")
    client = HttpClient(replace(SETTINGS, session_file=path))
    assert client.restore_session() is True
    assert client.cookie_value("access_token") == "legacy"


def test_controller_ignores_stale_unauthorized_generation(startup=None) -> None:
    settings = SETTINGS
    controller = main.AppController(settings)
    context = MagicMock()
    context.session.is_authenticated = True
    context.http_client.cookie_value.return_value = "same-jwt"
    context.http_client.generation = 9
    controller._context = context
    controller._expire_session = MagicMock()
    controller._on_unauthorized(context.session, "/tasks", "same-jwt", 8)
    controller._expire_session.assert_not_called()


def test_controller_expires_when_server_clears_cookie_on_401() -> None:
    controller = main.AppController(SETTINGS)
    context = MagicMock()
    context.session.is_authenticated = True
    context.http_client.cookie_value.return_value = None
    context.http_client.generation = 9
    controller._context = context
    controller._expire_session = MagicMock()

    controller._on_unauthorized(context.session, "/tasks", "old-jwt", 9)

    controller._expire_session.assert_called_once()


@pytest.mark.parametrize("close_code", [4401, 4403])
def test_websocket_terminal_codes_stop_reconnect(close_code: int) -> None:
    client = WebSocketClient(SETTINGS)
    client.start("jwt")
    client._socket.closeCode = MagicMock(return_value=close_code)
    expired: list[int] = []
    client.session_expired.connect(expired.append)
    client._on_disconnected()
    assert expired == [close_code]
    assert client._should_run is False


def test_controller_expires_once_and_clears_local_session(monkeypatch) -> None:
    controller = main.AppController(SETTINGS)
    context = MagicMock()
    context.session.is_authenticated = True
    controller._context = context
    controller._show_login = MagicMock()
    monkeypatch.setattr(main.QMessageBox, "information", lambda *_args: None)

    controller._expire_session()
    controller._expire_session()

    context.ws_client.stop.assert_called_once()
    context.http_client.clear_session.assert_called_once()
    context.session.clear.assert_called_once()
    controller._show_login.assert_called_once()


def test_offline_cookie_timer_expires_authenticated_session() -> None:
    controller = main.AppController(SETTINGS)
    context = MagicMock()
    context.session.is_authenticated = True
    context.http_client.cookie_expiry.return_value = time.time() - 1
    controller._context = context
    controller._expire_session = MagicMock()

    controller._on_expiry_timer()

    controller._expire_session.assert_called_once()


def test_websocket_generic_handshake_emits_single_probe() -> None:
    client = WebSocketClient(SETTINGS)
    client.start("jwt")
    client._socket.errorString = MagicMock(return_value="Invalid WebSocket handshake")
    probes: list[bool] = []
    client.authentication_required.connect(lambda: probes.append(True))
    error = QAbstractSocket.SocketError.RemoteHostClosedError
    client._on_error(error)
    client._on_error(error)
    assert probes == [True]
    assert client._should_run is False
    client.resume_after_authentication_probe("jwt")
    assert client._reconnect_timer.isActive()
    client._reconnect_timer.stop()
    client._on_error(error)
    assert probes == [True, True]

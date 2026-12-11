from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from app.core.config import Settings
from app.core.exceptions import NetworkError
from app.models.dto import RoleCode, RoleDto, UserDto, UserStatus
from app.ui import main_window, registration_window, server_connection_dialog
from app.websocket.events import UserEvent
from app.websocket.client import WebSocketClient


def test_connection_buttons_are_disabled_until_request_finishes(monkeypatch):
    pending = []
    monkeypatch.setattr(server_connection_dialog, "run_async", lambda *args: pending.append(args))
    settings = Settings(api_base_url="http://api.test", ws_base_url="ws://api.test", http_timeout_seconds=5)
    dialog = server_connection_dialog.ServerConnectionDialog(settings, "http://api.test", MagicMock())
    try:
        for succeeds in (True, False):
            dialog._on_check()
            controls = (dialog._url_edit, dialog._check_button, dialog._connect_button, dialog._cancel_button)
            assert all(not control.isEnabled() for control in controls)
            if succeeds:
                pending[-1][2]({"status": "ok"})
            else:
                pending[-1][3](NetworkError("offline"))
            assert all(control.isEnabled() for control in controls)
    finally:
        dialog.close()


def test_registration_requires_checkbox_and_sends_its_value(monkeypatch):
    context = MagicMock()
    pending = []
    monkeypatch.setattr(registration_window, "run_async", lambda *args: pending.append(args))
    window = registration_window.RegistrationWindow(context)
    try:
        window._email_edit.setText("worker@example.com")
        window._login_edit.setText("worker")
        window._password_edit.setText("password123")
        window._password_confirm_edit.setText("password123")
        window._on_submit()
        assert pending == []
        window._consent_checkbox.setChecked(True)
        window._on_submit()
        pending[0][1]()
        request = context.auth_api.register.call_args.args[0]
        assert request.to_dict()["personal_data_consent"] is True
        pending[0][2]("Регистрация отправлена")
        assert not window._consent_checkbox.isChecked()
    finally:
        window.close()


@pytest.mark.parametrize("deactivated", [False, True])
def test_account_change_stops_reconnect_before_notification(monkeypatch, deactivated):
    user = UserDto(
        id=1, email="worker@example.com", login="worker",
        role=RoleDto(id=1, code=RoleCode.WORKER, name="Сотрудник"),
        status=UserStatus.APPROVED, is_active=True, created_at=datetime.now(timezone.utc),
    )
    changed = replace(user, is_active=False) if deactivated else replace(
        user, role=RoleDto(id=2, code=RoleCode.TEAM_LEAD, name="Тимлид")
    )
    window = MagicMock()
    window._users_widget = None
    window._user = user
    settings = Settings(api_base_url="http://api.test", ws_base_url="ws://api.test", http_timeout_seconds=5)
    ws = WebSocketClient(settings)
    window._context.ws_client = ws
    ws._should_run = True
    ws._schedule_reconnect()
    assert ws._reconnect_timer.isActive()

    main_window.MainWindow._on_user_event(window, UserEvent(name="user.updated", user=changed))
    assert not ws._reconnect_timer.isActive()
    assert not ws._should_run
    window.session_invalidated.emit.assert_called_once()


def test_websocket_generic_handshake_error_emits_single_auth_probe(monkeypatch):
    settings = Settings(api_base_url="http://api.test", ws_base_url="ws://api.test", http_timeout_seconds=5)
    ws = WebSocketClient(settings)
    ws._should_run = True
    ws._socket.errorString = lambda: "Remote host closed"
    emitted = []
    ws.authentication_required.connect(lambda: emitted.append(True))
    ws._on_error(type("Error", (), {"name": "RemoteHostClosedError"})())
    ws._on_error(type("Error", (), {"name": "RemoteHostClosedError"})())
    assert emitted == [True]
    assert not ws._should_run

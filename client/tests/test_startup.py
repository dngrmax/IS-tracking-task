from unittest.mock import MagicMock

import pytest

from app import main
from app.core.config import Settings
from app.core.exceptions import ApiError, NetworkError
from app.models.dto import UserDto


@pytest.fixture
def startup(monkeypatch, tmp_path):
    settings = Settings(
        api_base_url="http://api.test", ws_base_url="ws://api.test", http_timeout_seconds=5,
        session_file=tmp_path / "session", connection_file=tmp_path / "connection.json",
    )
    context = MagicMock()
    context.settings = settings
    monkeypatch.setattr(main, "load_server_url", lambda _path: settings.api_base_url)
    monkeypatch.setattr(main.AppContext, "create", lambda _settings: context)
    controller = main.AppController(settings)
    controller._show_login = MagicMock()
    controller._show_main = MagicMock()
    return controller, context


def test_start_without_cookie_opens_login_without_request(startup, monkeypatch):
    controller, context = startup
    context.http_client.restore_session.return_value = False
    network = MagicMock()
    monkeypatch.setattr(main, "run_async", network)

    assert controller.start() is True

    controller._show_login.assert_called_once()
    network.assert_not_called()


def test_start_with_cookie_checks_session_and_opens_main(startup, monkeypatch):
    controller, context = startup
    context.http_client.restore_session.return_value = True
    user = MagicMock(spec=UserDto)

    def run(_pool, request, success, _error):
        context.http_client.restore_session.assert_called_once()
        assert request == context.auth_api.me
        success(user)

    monkeypatch.setattr(main, "run_async", run)

    assert controller.start() is True

    context.session.set_user.assert_called_once_with(user)
    controller._show_main.assert_called_once_with(user)
    controller._show_login.assert_not_called()


@pytest.mark.parametrize("status", [401, 403])
def test_invalid_session_is_removed_before_login(startup, monkeypatch, status):
    controller, context = startup
    context.http_client.restore_session.return_value = True
    monkeypatch.setattr(
        main, "run_async", lambda _pool, _request, _success, error: error(ApiError(status, "Ошибка"))
    )

    controller.start()

    context.http_client.clear_session.assert_called_once()
    controller._show_login.assert_called_once()


def test_network_failure_preserves_saved_session(startup, monkeypatch):
    controller, context = startup
    context.http_client.restore_session.return_value = True
    monkeypatch.setattr(
        main, "run_async", lambda _pool, _request, _success, error: error(NetworkError("offline"))
    )

    controller.start()

    context.http_client.clear_session.assert_not_called()
    controller._show_login.assert_called_once()

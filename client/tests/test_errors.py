from app.core.exceptions import ApiError, NetworkError
from app.utils.errors import humanize_error


def test_network_error_message() -> None:
    assert "соединения" in humanize_error(NetworkError("boom")).lower()


def test_unauthorized_maps_to_session_expired() -> None:
    assert "сессия" in humanize_error(ApiError(401, "Недействительный токен")).lower()


def test_forbidden_maps_to_permissions_message() -> None:
    assert "прав" in humanize_error(ApiError(403, "Недостаточно прав")).lower()


def test_server_error_maps_to_generic_message_regardless_of_detail() -> None:
    message = humanize_error(ApiError(500, "Internal traceback stuff"))
    assert "ошибка сервера" in message.lower()
    assert "traceback" not in message.lower()


def test_unmapped_status_falls_back_to_server_detail() -> None:
    assert humanize_error(ApiError(409, "Логин уже занят")) == "Логин уже занят"

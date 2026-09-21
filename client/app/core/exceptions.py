"""Исключения клиента для ошибок сети и API.

Это не бизнес-исключения предметной области (та логика — на сервере),
а технические типы ошибок, которые UI-слой превращает в понятные сообщения.
"""


class ApiError(Exception):
    """Сервер ответил кодом ошибки (4xx/5xx) с телом {"detail": ...}."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class NetworkError(Exception):
    """Не удалось выполнить запрос: нет соединения, таймаут и т.п."""


class SessionExpiredError(Exception):
    """Сервер сообщил, что текущая сессия недействительна (401)."""

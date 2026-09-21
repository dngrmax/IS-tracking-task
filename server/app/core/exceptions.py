"""Доменные исключения, не зависящие от FastAPI/HTTP.

Сервисы поднимают эти исключения, а глобальные обработчики в app.main
превращают их в соответствующие HTTP-ответы. Это позволяет сервисному
слою оставаться независимым от Request/Response FastAPI.
"""


class AppError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class BadRequestError(AppError):
    """400 — некорректные данные запроса на уровне бизнес-логики."""


class UnauthorizedError(AppError):
    """401 — пользователь не аутентифицирован."""


class ForbiddenError(AppError):
    """403 — пользователь аутентифицирован, но не имеет прав."""


class NotFoundError(AppError):
    """404 — сущность не найдена."""


class ConflictError(AppError):
    """409 — конфликт состояния (например, дублирующийся email/login)."""

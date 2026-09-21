"""Превращает технические исключения в понятные пользователю сообщения.

Полные traceback уходят только в лог (см. main.py), пользователь видит
короткий, дружелюбный текст.
"""

from app.core.exceptions import ApiError, NetworkError

# Для этих статусов показываем фиксированный дружелюбный текст вместо
# технической формулировки сервера (например, вместо текста ошибки
# декодирования JWT — просто "сессия истекла").
_FORCED_MESSAGES: dict[int, str] = {
    401: "Сессия истекла. Пожалуйста, войдите снова.",
    403: "Недостаточно прав для выполнения этого действия.",
    404: "Запрошенные данные не найдены.",
}


def humanize_error(exc: Exception) -> str:
    if isinstance(exc, ApiError):
        return _humanize_api_error(exc)
    if isinstance(exc, NetworkError):
        return "Нет соединения с сервером. Проверьте подключение и повторите попытку."
    return "Непредвиденная ошибка. Попробуйте повторить действие позже."


def _humanize_api_error(exc: ApiError) -> str:
    if exc.status_code >= 500:
        return "Ошибка сервера. Попробуйте повторить действие позже."
    forced_message = _FORCED_MESSAGES.get(exc.status_code)
    if forced_message is not None:
        return forced_message
    # Для остальных статусов (409 конфликт, 422 валидация и т.д.) детальное
    # сообщение сервера обычно полезнее общей фразы (например, какой именно
    # логин/email уже занят).
    return exc.detail or "Ошибка запроса."

"""Централизованный HTTP-клиент.

Отвечает за base URL, cookies (JWT-сессия хранится сервером в HttpOnly
cookie — клиент только переносит её между запросами через requests.Session,
не разбирает сам токен; чтобы сессия переживала перезапуск приложения, значение
cookie сохраняется в файл в профиле пользователя — см. persist_session), таймауты, JSON и единообразную
обработку ошибок. Все API-сервисы (AuthApi, TasksApi, UsersApi) работают
только через этот класс — ни один UI-файл не создаёт свой HTTP-клиент.
"""

from __future__ import annotations

from urllib.parse import urlparse

import requests

from app.core.config import Settings
from app.core.exceptions import ApiError, NetworkError
from app.utils.files import restrict_to_owner

JsonValue = object


class HttpClient:
    def __init__(self, settings: Settings) -> None:
        self._base_url = settings.api_base_url
        self._timeout = settings.http_timeout_seconds
        self._session = requests.Session()
        self._session_file = settings.session_file

    def get(self, path: str, params: dict[str, str] | None = None) -> JsonValue:
        return self._request("GET", path, params=params)

    def post(self, path: str, json_body: dict[str, object] | None = None) -> JsonValue:
        return self._request("POST", path, json_body=json_body)

    def patch(self, path: str, json_body: dict[str, object] | None = None) -> JsonValue:
        return self._request("PATCH", path, json_body=json_body)

    def delete(self, path: str) -> JsonValue:
        return self._request("DELETE", path)

    def cookie_value(self, name: str) -> str | None:
        """Значение cookie из текущей сессии (нужно только чтобы передать его

        WebSocket-клиенту вручную — QWebSocket не разделяет cookie jar с
        requests.Session).
        """
        return self._session.cookies.get(name)

    def clear_session(self) -> None:
        self._session.cookies.clear()
        if self._session_file is not None:
            self._session_file.unlink(missing_ok=True)

    def persist_session(self, cookie_name: str) -> None:
        """Сохраняет cookie сессии в файл, доступный только текущему пользователю ОС."""
        value = self._session.cookies.get(cookie_name)
        if self._session_file is None or value is None:
            return
        self._session_file.parent.mkdir(parents=True, exist_ok=True)
        self._session_file.write_text(f"{cookie_name}={value}", encoding="utf-8")
        restrict_to_owner(self._session_file)

    def restore_session(self) -> bool:
        """Подставляет сохранённую cookie в сессию. True — если она была."""
        if self._session_file is None or not self._session_file.is_file():
            return False
        name, _, value = self._session_file.read_text(encoding="utf-8").strip().partition("=")
        if not name or not value:
            return False
        # Тот же домен, что у cookie из Set-Cookie, — иначе после повторного входа
        # в jar окажутся две cookie с одним именем.
        self._session.cookies.set(name, value, domain=urlparse(self._base_url).hostname or "", path="/")
        return True

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> JsonValue:
        url = f"{self._base_url}{path}"
        try:
            response = self._session.request(
                method, url, params=params, json=json_body, timeout=self._timeout
            )
        except requests.exceptions.RequestException as exc:
            raise NetworkError(f"Не удалось подключиться к серверу: {exc}") from exc

        if response.status_code >= 400:
            raise ApiError(response.status_code, _extract_detail(response))

        if response.status_code == 204 or not response.content:
            return None
        return response.json()


def _extract_detail(response: requests.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text or f"Ошибка сервера ({response.status_code})"

    detail = body.get("detail") if isinstance(body, dict) else None
    if detail is None:
        return f"Ошибка сервера ({response.status_code})"
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        messages = [
            str(item.get("msg", item)) for item in detail if isinstance(item, dict)
        ]
        return "; ".join(messages) if messages else str(detail)
    return str(detail)

"""Централизованный HTTP-клиент.

Отвечает за base URL, cookies (JWT-сессия хранится сервером в HttpOnly
cookie — клиент только переносит её между запросами через requests.Session,
не разбирает сам токен; чтобы сессия переживала перезапуск приложения, значение
cookie сохраняется в файл в профиле пользователя — см. persist_session), таймауты, JSON и единообразную
обработку ошибок. Все API-сервисы (AuthApi, TasksApi, UsersApi) работают
только через этот класс — ни один UI-файл не создаёт свой HTTP-клиент.
"""

from __future__ import annotations

import json
import math
import time
from collections.abc import Callable
from urllib.parse import urlparse

import requests

from app.core.config import Settings
from app.core.exceptions import ApiError, NetworkError
from app.utils.files import restrict_to_owner

JsonValue = object


class HttpClient:
    def __init__(
        self,
        settings: Settings,
        on_unauthorized: Callable[[str, str, int], None] | None = None,
    ) -> None:
        self._base_url = settings.api_base_url
        self._timeout = settings.http_timeout_seconds
        self._session = requests.Session()
        self._session_file = settings.session_file
        self._on_unauthorized = on_unauthorized
        self._generation = 0

    @property
    def generation(self) -> int:
        return self._generation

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

    def cookie_expiry(self, name: str = "access_token") -> float | None:
        """Возвращает Unix-время истечения cookie, если сервер его прислал."""
        for cookie in self._session.cookies:
            if cookie.name == name:
                return float(cookie.expires) if cookie.expires is not None else None
        return None

    def clear_session(self) -> None:
        self._generation += 1
        self._session.cookies.clear()
        if self._session_file is not None:
            self._session_file.unlink(missing_ok=True)

    def persist_session(self, cookie_name: str) -> None:
        """Сохраняет cookie сессии в файл, доступный только текущему пользователю ОС."""
        value = self._session.cookies.get(cookie_name)
        if self._session_file is None or value is None:
            return
        self._generation += 1
        self._session_file.parent.mkdir(parents=True, exist_ok=True)
        cookie = next((c for c in self._session.cookies if c.name == cookie_name), None)
        payload = {"version": 2, "name": cookie_name, "value": value,
                   "expires": cookie.expires if cookie is not None else None}
        self._session_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        restrict_to_owner(self._session_file)

    def restore_session(self) -> bool:
        """Подставляет сохранённую cookie в сессию. True — если она была."""
        if self._session_file is None or not self._session_file.is_file():
            return False
        raw = self._session_file.read_text(encoding="utf-8").strip()
        expires = None
        if raw.startswith("{"):
            try:
                payload = json.loads(raw)
                if not isinstance(payload, dict) or type(payload.get("version")) is not int or payload["version"] != 2:
                    raise ValueError("unsupported session format")
                name, value = payload.get("name"), payload.get("value")
                if name != "access_token" or not isinstance(value, str) or not value:
                    raise ValueError("invalid session cookie")
                expires = payload.get("expires")
                if isinstance(expires, bool) or (expires is not None and not isinstance(expires, (int, float))):
                    raise ValueError("invalid expiry")
                if expires is not None and not math.isfinite(expires):
                    raise ValueError("invalid expiry")
            except (ValueError, KeyError, TypeError):
                self._session_file.unlink(missing_ok=True)
                return False
        else:
            name, _, value = raw.partition("=")
        if expires is not None:
            try:
                if float(expires) <= time.time():
                    self._session_file.unlink(missing_ok=True)
                    return False
            except (TypeError, ValueError):
                self._session_file.unlink(missing_ok=True)
                return False
        if name != "access_token" or not value:
            self._session_file.unlink(missing_ok=True)
            return False
        # Тот же домен, что у cookie из Set-Cookie, — иначе после повторного входа
        # в jar окажутся две cookie с одним именем.
        self._session.cookies.set(name, value, domain=urlparse(self._base_url).hostname or "", path="/", expires=expires)
        self._generation += 1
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
        request_cookie = self._session.cookies.get("access_token") or ""
        request_generation = self._generation
        try:
            response = self._session.request(
                method, url, params=params, json=json_body, timeout=self._timeout
            )
        except requests.exceptions.RequestException as exc:
            raise NetworkError(f"Не удалось подключиться к серверу: {exc}") from exc

        if response.status_code >= 400:
            if self._on_unauthorized is not None and (
                response.status_code == 401 and path != "/auth/login"
                or response.status_code == 403 and path == "/auth/me"
            ):
                self._on_unauthorized(path, request_cookie, request_generation)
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

from __future__ import annotations

from typing import cast

from app.api.http_client import HttpClient
from app.models.dto import JsonObject, UserDto
from app.models.requests import LoginRequest, RegisterRequest

SESSION_COOKIE_NAME = "access_token"


class AuthApi:
    """Регистрация, вход, выход, текущий пользователь.

    JWT не разбирается клиентом — он приходит и уходит через HttpOnly
    cookie, которой управляет requests.Session внутри HttpClient. После
    входа значение cookie сохраняется в файл, чтобы восстановить сессию
    при следующем запуске; выход удаляет этот файл.
    """

    def __init__(self, http_client: HttpClient) -> None:
        self._http = http_client

    def register(self, request: RegisterRequest) -> str:
        body = cast(JsonObject, self._http.post("/auth/register", request.to_dict()))
        return str(body["message"])

    def login(self, request: LoginRequest) -> UserDto:
        body = cast(JsonObject, self._http.post("/auth/login", request.to_dict()))
        self._http.persist_session(SESSION_COOKIE_NAME)
        return UserDto.from_dict(body)

    def logout(self) -> None:
        try:
            self._http.post("/auth/logout")
        finally:
            # Даже если сервер недоступен, локальная сессия должна быть забыта.
            self._http.clear_session()

    def me(self) -> UserDto:
        body = cast(JsonObject, self._http.get("/auth/me"))
        return UserDto.from_dict(body)

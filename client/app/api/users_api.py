from __future__ import annotations

from typing import cast

from app.api.http_client import HttpClient
from app.models.dto import JsonObject, RoleCode, UserDto, UserStatus
from app.models.requests import UNSET, Unset, build_user_update_payload


class UsersApi:
    """Административные операции над пользователями (только ADMIN)."""

    def __init__(self, http_client: HttpClient) -> None:
        self._http = http_client

    def list_users(self, status: UserStatus | None = None) -> list[UserDto]:
        params = {"status_filter": status.value} if status is not None else None
        body = cast(list[object], self._http.get("/users", params=params))
        return [UserDto.from_dict(cast(JsonObject, item)) for item in body]

    def list_pending(self) -> list[UserDto]:
        body = cast(list[object], self._http.get("/users/pending"))
        return [UserDto.from_dict(cast(JsonObject, item)) for item in body]

    def get_user(self, user_id: int) -> UserDto:
        body = cast(JsonObject, self._http.get(f"/users/{user_id}"))
        return UserDto.from_dict(body)

    def update_user(
        self,
        user_id: int,
        *,
        role_code: RoleCode | Unset = UNSET,
        is_active: bool | Unset = UNSET,
    ) -> UserDto:
        payload = build_user_update_payload(role_code=role_code, is_active=is_active)
        body = cast(JsonObject, self._http.patch(f"/users/{user_id}", payload))
        return UserDto.from_dict(body)

    def approve(self, user_id: int) -> UserDto:
        body = cast(JsonObject, self._http.post(f"/users/{user_id}/approve"))
        return UserDto.from_dict(body)

    def reject(self, user_id: int) -> UserDto:
        body = cast(JsonObject, self._http.post(f"/users/{user_id}/reject"))
        return UserDto.from_dict(body)

    def deactivate(self, user_id: int) -> UserDto:
        body = cast(JsonObject, self._http.delete(f"/users/{user_id}"))
        return UserDto.from_dict(body)

    def reactivate(self, user_id: int) -> UserDto:
        body = cast(JsonObject, self._http.post(f"/users/{user_id}/reactivate"))
        return UserDto.from_dict(body)

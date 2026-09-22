from __future__ import annotations

from typing import cast

from app.api.http_client import HttpClient
from app.models.dto import JsonObject, TeamDto
from app.models.requests import UNSET, TeamCreateRequest, Unset, build_team_update_payload


class TeamsApi:
    """Команды: создание, назначение тимлида, состав участников.

    GET /teams доступен и ADMIN (видит все команды), и TEAM_LEAD (видит
    только команды, которыми руководит сам) — сервер сам решает видимость.
    GET /teams/mine доступен любой роли, включая WORKER, и возвращает команды,
    в которых текущий пользователь состоит участником.
    Остальные операции сервер ограничивает ADMIN.
    """

    def __init__(self, http_client: HttpClient) -> None:
        self._http = http_client

    def list_teams(self) -> list[TeamDto]:
        body = cast(list[object], self._http.get("/teams"))
        return [TeamDto.from_dict(cast(JsonObject, item)) for item in body]

    def list_my_teams(self) -> list[TeamDto]:
        body = cast(list[object], self._http.get("/teams/mine"))
        return [TeamDto.from_dict(cast(JsonObject, item)) for item in body]

    def get_team(self, team_id: int) -> TeamDto:
        body = cast(JsonObject, self._http.get(f"/teams/{team_id}"))
        return TeamDto.from_dict(body)

    def create_team(self, request: TeamCreateRequest) -> TeamDto:
        body = cast(JsonObject, self._http.post("/teams", request.to_dict()))
        return TeamDto.from_dict(body)

    def update_team(
        self,
        team_id: int,
        *,
        name: str | Unset = UNSET,
        team_lead_id: int | Unset = UNSET,
    ) -> TeamDto:
        payload = build_team_update_payload(name=name, team_lead_id=team_lead_id)
        body = cast(JsonObject, self._http.patch(f"/teams/{team_id}", payload))
        return TeamDto.from_dict(body)

    def delete_team(self, team_id: int) -> None:
        self._http.delete(f"/teams/{team_id}")

    def add_member(self, team_id: int, user_id: int) -> TeamDto:
        body = cast(JsonObject, self._http.post(f"/teams/{team_id}/members", {"user_id": user_id}))
        return TeamDto.from_dict(body)

    def remove_member(self, team_id: int, user_id: int) -> TeamDto:
        body = cast(JsonObject, self._http.delete(f"/teams/{team_id}/members/{user_id}"))
        return TeamDto.from_dict(body)

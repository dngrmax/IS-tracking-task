from __future__ import annotations

from datetime import datetime
from typing import cast

from app.api.http_client import HttpClient
from app.models.dto import JsonObject, TaskDto, TaskStatusCode
from app.models.requests import UNSET, TaskCreateRequest, Unset, build_task_update_payload


class TasksApi:
    def __init__(self, http_client: HttpClient) -> None:
        self._http = http_client

    def list_tasks(
        self, status_code: TaskStatusCode | None = None, team_id: int | None = None
    ) -> list[TaskDto]:
        params: dict[str, str] = {}
        if status_code is not None:
            params["status_filter"] = status_code.value
        if team_id is not None:
            params["team_id"] = str(team_id)
        body = cast(list[object], self._http.get("/tasks", params=params or None))
        return [TaskDto.from_dict(cast(JsonObject, item)) for item in body]

    def get_task(self, task_id: int) -> TaskDto:
        body = cast(JsonObject, self._http.get(f"/tasks/{task_id}"))
        return TaskDto.from_dict(body)

    def create_task(self, request: TaskCreateRequest) -> TaskDto:
        body = cast(JsonObject, self._http.post("/tasks", request.to_dict()))
        return TaskDto.from_dict(body)

    def update_task(
        self,
        task_id: int,
        *,
        title: str | Unset = UNSET,
        description: str | None | Unset = UNSET,
        assignee_id: int | Unset = UNSET,
        due_date: datetime | None | Unset = UNSET,
        status_code: TaskStatusCode | Unset = UNSET,
        team_id: int | None | Unset = UNSET,
    ) -> TaskDto:
        payload = build_task_update_payload(
            title=title,
            description=description,
            assignee_id=assignee_id,
            due_date=due_date,
            status_code=status_code,
            team_id=team_id,
        )
        body = cast(JsonObject, self._http.patch(f"/tasks/{task_id}", payload))
        return TaskDto.from_dict(body)

    def delete_task(self, task_id: int) -> None:
        self._http.delete(f"/tasks/{task_id}")

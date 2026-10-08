"""Разбор сообщений WebSocket-канала сервера в типизированные события.

Формат сообщения сервера: {"event": "task.status_changed", "data": {"task": {...}}}
или {"event": "user.registration_approved", "data": {"user": {...}}} — см. SERVER.md
раздел 7. Имена событий здесь — не выдумка клиента, а буквальное отражение
контракта backend.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from app.models.dto import JsonObject, TaskDto, UserDto

TASK_EVENT_NAMES = frozenset({"task.created", "task.updated", "task.status_changed", "task.deleted"})
USER_EVENT_NAMES = frozenset(
    {
        "user.registration_pending",
        "user.registration_approved",
        "user.registration_rejected",
        "user.updated",
    }
)


@dataclass(frozen=True)
class TaskEvent:
    name: str
    task: TaskDto


@dataclass(frozen=True)
class UserEvent:
    name: str
    user: UserDto


def parse_event(raw: JsonObject) -> TaskEvent | UserEvent | None:
    """Возвращает None для неизвестного/непонятного события — клиент его просто игнорирует."""
    name = raw.get("event")
    data = raw.get("data")
    if not isinstance(name, str) or not isinstance(data, dict):
        return None
    data_obj = cast(JsonObject, data)

    if name in TASK_EVENT_NAMES and isinstance(data_obj.get("task"), dict):
        return TaskEvent(name=name, task=TaskDto.from_dict(cast(JsonObject, data_obj["task"])))
    if name in USER_EVENT_NAMES and isinstance(data_obj.get("user"), dict):
        return UserEvent(name=name, user=UserDto.from_dict(cast(JsonObject, data_obj["user"])))
    return None

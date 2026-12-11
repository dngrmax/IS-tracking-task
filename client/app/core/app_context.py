"""Композиционный корень: один объект с готовыми зависимостями для UI-слоя.

Не глобальное состояние — это обычный объект, который main.py создаёт один
раз и передаёт в конструкторы окон (явная передача зависимостей вместо
модульных синглтонов, разбросанных по всему UI).
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QThreadPool

from app.api.auth_api import AuthApi
from app.api.http_client import HttpClient
from app.api.statistics_api import StatisticsApi
from app.api.tasks_api import TasksApi
from app.api.teams_api import TeamsApi
from app.api.users_api import UsersApi
from app.core.config import Settings
from app.core.session import Session
from app.websocket.client import WebSocketClient


@dataclass
class AppContext:
    settings: Settings
    http_client: HttpClient
    auth_api: AuthApi
    tasks_api: TasksApi
    users_api: UsersApi
    teams_api: TeamsApi
    statistics_api: StatisticsApi
    session: Session
    ws_client: WebSocketClient
    thread_pool: QThreadPool

    @staticmethod
    def create(settings: Settings) -> "AppContext":
        session = Session()
        http_client = HttpClient(settings, on_unauthorized=session.notify_unauthorized)
        return AppContext(
            settings=settings,
            http_client=http_client,
            auth_api=AuthApi(http_client),
            tasks_api=TasksApi(http_client),
            users_api=UsersApi(http_client),
            teams_api=TeamsApi(http_client),
            statistics_api=StatisticsApi(http_client),
            session=session,
            ws_client=WebSocketClient(settings),
            thread_pool=QThreadPool.globalInstance(),
        )

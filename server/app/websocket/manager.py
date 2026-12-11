import asyncio
from typing import Any

from fastapi import WebSocket

from app.core.logging import get_logger

logger = get_logger(__name__)


class ConnectionManager:
    """Реестр активных WebSocket-соединений.

    Знает только про сами соединения (какой пользователь к каким сокетам
    подключён) и умеет отправлять произвольные JSON-сообщения одному
    пользователю, списку пользователей или всем подключённым клиентам.
    Не содержит бизнес-логики о том, кому какое событие должно быть отправлено —
    это решает сервисный слой.
    """

    def __init__(self) -> None:
        self._connections: dict[int, set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def connect(self, user_id: int, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections.setdefault(user_id, set()).add(websocket)
        logger.info("WebSocket подключён: user_id=%s", user_id)

    async def disconnect(self, user_id: int, websocket: WebSocket) -> None:
        async with self._lock:
            sockets = self._connections.get(user_id)
            if sockets is not None:
                sockets.discard(websocket)
                if not sockets:
                    self._connections.pop(user_id, None)
        logger.info("WebSocket отключён: user_id=%s", user_id)

    async def disconnect_user(
        self, user_id: int, code: int = 4403, reason: str = "Сеанс пользователя завершён"
    ) -> None:
        """Принудительно закрыть все соединения пользователя."""
        async with self._lock:
            sockets = self._connections.pop(user_id, set())
        for websocket in sockets:
            try:
                await websocket.close(code=code, reason=reason)
            except Exception:
                logger.debug("Соединение user_id=%s уже закрыто", user_id)
        if sockets:
            logger.info("WebSocket принудительно отключён: user_id=%s", user_id)

    async def send_to_user(self, user_id: int, message: dict[str, Any]) -> None:
        await self.send_to_users([user_id], message)

    async def send_to_users(self, user_ids: list[int], message: dict[str, Any]) -> None:
        async with self._lock:
            targets = [ws for uid in user_ids for ws in self._connections.get(uid, set())]
        await self._send_to_sockets(targets, message)

    async def broadcast(self, message: dict[str, Any]) -> None:
        async with self._lock:
            targets = [ws for sockets in self._connections.values() for ws in sockets]
        await self._send_to_sockets(targets, message)

    async def _send_to_sockets(self, sockets: list[WebSocket], message: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for websocket in sockets:
            try:
                await websocket.send_json(message)
            except Exception:
                dead.append(websocket)

        if not dead:
            return

        async with self._lock:
            for sockets_for_user in self._connections.values():
                sockets_for_user.difference_update(dead)
            empty_users = [uid for uid, s in self._connections.items() if not s]
            for uid in empty_users:
                self._connections.pop(uid, None)


connection_manager = ConnectionManager()

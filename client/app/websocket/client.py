"""WebSocket-клиент реального времени (/ws), независимый от конкретных QWidget.

Использует QtWebSockets (QWebSocket), поэтому работает в основном цикле
событий Qt и не блокирует UI без отдельного потока. Авторизация — той же
cookie с JWT, что и HTTP API (передаётся вручную заголовком Cookie, так
как QWebSocket не разделяет cookie jar с requests.Session из HttpClient).
При разрыве соединения используется переподключение с экспоненциальным
backoff, без агрессивного цикла попыток.
"""

from __future__ import annotations

import json

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QAbstractSocket, QNetworkRequest
from PySide6.QtWebSockets import QWebSocket

from app.api.auth_api import SESSION_COOKIE_NAME
from app.core.config import Settings
from app.websocket.events import TaskEvent, UserEvent, parse_event

_MIN_RECONNECT_DELAY_MS = 1000
_MAX_RECONNECT_DELAY_MS = 30000


class WebSocketClient(QObject):
    connected = Signal()
    disconnected = Signal()
    connection_error = Signal(str)
    task_event = Signal(object)  # TaskEvent
    user_event = Signal(object)  # UserEvent

    def __init__(self, settings: Settings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._ws_url = f"{settings.ws_base_url}/ws"
        self._session_cookie: str | None = None
        self._should_run = False
        self._reconnect_delay_ms = _MIN_RECONNECT_DELAY_MS

        self._socket = QWebSocket()
        self._socket.connected.connect(self._on_connected)
        self._socket.disconnected.connect(self._on_disconnected)
        self._socket.errorOccurred.connect(self._on_error)
        self._socket.textMessageReceived.connect(self._on_message)

        self._reconnect_timer = QTimer(self)
        self._reconnect_timer.setSingleShot(True)
        self._reconnect_timer.timeout.connect(self._connect_now)

    def start(self, session_cookie: str) -> None:
        """Начинает поддерживать соединение с указанным значением cookie сессии."""
        self._session_cookie = session_cookie
        self._should_run = True
        self._reconnect_delay_ms = _MIN_RECONNECT_DELAY_MS
        self._connect_now()

    def stop(self) -> None:
        """Полностью останавливает клиент (logout, закрытие приложения)."""
        self._should_run = False
        self._reconnect_timer.stop()
        self._session_cookie = None
        self._socket.close()

    def _connect_now(self) -> None:
        if not self._should_run or self._session_cookie is None:
            return
        request = QNetworkRequest(QUrl(self._ws_url))
        cookie_header = f"{SESSION_COOKIE_NAME}={self._session_cookie}"
        request.setRawHeader(b"Cookie", cookie_header.encode("utf-8"))
        self._socket.open(request)

    def _on_connected(self) -> None:
        self._reconnect_delay_ms = _MIN_RECONNECT_DELAY_MS
        self.connected.emit()

    def _on_disconnected(self) -> None:
        self.disconnected.emit()
        self._schedule_reconnect()

    def _on_error(self, _error: QAbstractSocket.SocketError) -> None:
        self.connection_error.emit(self._socket.errorString())

    def _schedule_reconnect(self) -> None:
        if not self._should_run:
            return
        self._reconnect_timer.start(self._reconnect_delay_ms)
        self._reconnect_delay_ms = min(self._reconnect_delay_ms * 2, _MAX_RECONNECT_DELAY_MS)

    def _on_message(self, message: str) -> None:
        try:
            raw = json.loads(message)
        except json.JSONDecodeError:
            return
        if not isinstance(raw, dict):
            return

        event = parse_event(raw)
        if isinstance(event, TaskEvent):
            self.task_event.emit(event)
        elif isinstance(event, UserEvent):
            self.user_event.emit(event)

"""Модальное окно «Подключение к серверу».

Открывается при первом запуске (адрес ещё не сохранён) до окна входа и по
кнопке «Изменить…» в окне входа. Окно только проверяет адрес — формат и
ответ GET /health — и возвращает его через server_url(); сохраняет адрес и
пересоздаёт зависимости AppController.
"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.api.http_client import HttpClient
from app.core.config import Settings
from app.core.connection_store import normalize_api_url
from app.core.exceptions import ApiError, NetworkError
from app.ui.theme import set_tone
from app.workers.network_worker import run_async


class ServerConnectionDialog(QDialog):
    def __init__(
        self,
        settings: Settings,
        initial_url: str,
        thread_pool: QThreadPool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._thread_pool = thread_pool
        self._server_url: str | None = None
        self._busy = False
        self._closed = False
        self.setWindowTitle("Подключение к серверу — учёт задач")
        self.setModal(True)
        self.setMinimumWidth(400)
        self._build_ui(initial_url)

    def server_url(self) -> str | None:
        """Проверенный нормализованный адрес; None, если окно закрыто без подключения."""
        return self._server_url

    def done(self, result: int) -> None:
        # Окно можно закрыть, не дожидаясь ответа сервера: поздний колбэк
        # проверки не должен обращаться к уже закрытому окну.
        self._closed = True
        super().done(result)

    def _build_ui(self, initial_url: str) -> None:
        self._url_edit = QLineEdit(initial_url)
        self._url_edit.setPlaceholderText("http://127.0.0.1:8000")
        self._url_edit.returnPressed.connect(self._on_connect)
        self._url_edit.textEdited.connect(lambda _text: self._status_label.hide())

        form = QFormLayout()
        form.addRow("Адрес сервера:", self._url_edit)

        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        self._status_label.hide()

        self._check_button = QPushButton("Проверить")
        self._check_button.clicked.connect(self._on_check)

        self._cancel_button = QPushButton("Отмена")
        self._cancel_button.clicked.connect(self.reject)

        self._connect_button = QPushButton("Подключиться")
        self._connect_button.setDefault(True)
        self._connect_button.setProperty("cta", True)
        self._connect_button.clicked.connect(self._on_connect)

        buttons_row = QHBoxLayout()
        buttons_row.addWidget(self._check_button)
        buttons_row.addStretch()
        buttons_row.addWidget(self._connect_button)
        buttons_row.addWidget(self._cancel_button)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("<h2>Подключение к серверу</h2>"))
        layout.addLayout(form)
        layout.addWidget(self._status_label)
        layout.addLayout(buttons_row)

    def _on_check(self) -> None:
        self._run_check(accept_on_success=False)

    def _on_connect(self) -> None:
        self._run_check(accept_on_success=True)

    def _run_check(self, *, accept_on_success: bool) -> None:
        if self._busy:
            return
        try:
            url = normalize_api_url(self._url_edit.text())
        except ValueError as exc:
            self._show_status(str(exc), "error")
            return

        self._url_edit.setText(url)
        self._set_busy(True)
        # Временный клиент без файла сессии: проверка адреса не должна ни
        # отправлять, ни сохранять cookie текущей сессии.
        probe = HttpClient(replace(self._settings, api_base_url=url, session_file=None))
        run_async(
            self._thread_pool,
            lambda: probe.get("/health"),
            lambda result: self._on_check_success(url, result, accept_on_success),
            self._on_check_error,
        )

    def _on_check_success(self, url: str, result: object, accept_on_success: bool) -> None:
        if self._closed:
            return
        self._set_busy(False)
        if not (isinstance(result, dict) and result.get("status") == "ok"):
            self._show_status("По этому адресу отвечает не сервер системы учёта задач.", "error")
            return
        self._show_status("Сервер доступен.", "success")
        if accept_on_success:
            self._server_url = url
            self.accept()

    def _on_check_error(self, exc: Exception) -> None:
        if self._closed:
            return
        self._set_busy(False)
        if isinstance(exc, NetworkError):
            message = "Сервер не отвечает. Проверьте адрес и что сервер запущен."
        elif isinstance(exc, ApiError):
            message = "По этому адресу отвечает не сервер системы учёта задач."
        else:
            message = "Не удалось проверить подключение к серверу."
        self._show_status(message, "error")

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self._url_edit.setEnabled(not busy)
        self._check_button.setEnabled(not busy)
        self._connect_button.setEnabled(not busy)
        self._cancel_button.setEnabled(not busy)
        self._connect_button.setText("Проверка..." if busy else "Подключиться")

    def _show_status(self, message: str, tone: str) -> None:
        self._status_label.setText(message)
        set_tone(self._status_label, tone)
        self._status_label.show()

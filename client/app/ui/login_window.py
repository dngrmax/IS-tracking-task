"""Экран входа. Единственная точка, где пользователь вводит пароль —

пароль уходит в теле POST /auth/login и никогда не сохраняется клиентом:
сервер отвечает установкой HttpOnly cookie с JWT, клиент лишь переносит
эту cookie в следующих запросах через HttpClient.

Внизу окна показан адрес сервера, к которому выполняется вход; кнопка
«Изменить…» открывает окно «Подключение к серверу» (через AppController).
"""

from __future__ import annotations

from urllib.parse import urlsplit

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.app_context import AppContext
from app.core.exceptions import ApiError, NetworkError
from app.models.dto import UserDto
from app.models.requests import LoginRequest
from app.ui.theme import set_tone
from app.utils.errors import humanize_error
from app.workers.network_worker import run_async


class LoginWindow(QWidget):
    login_succeeded = Signal(object)  # UserDto
    register_requested = Signal()
    server_change_requested = Signal()

    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self.setWindowTitle("Вход — учёт задач")
        self.setMinimumWidth(360)
        self._build_ui()

    def _build_ui(self) -> None:
        self._login_edit = QLineEdit()
        self._login_edit.setPlaceholderText("Логин")

        self._password_edit = QLineEdit()
        self._password_edit.setPlaceholderText("Пароль")
        self._password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._password_edit.returnPressed.connect(self._on_submit)

        form = QFormLayout()
        form.addRow("Логин:", self._login_edit)
        form.addRow("Пароль:", self._password_edit)

        self._error_label = QLabel("")
        self._error_label.setObjectName("errorLabel")
        self._error_label.setWordWrap(True)
        self._error_label.hide()

        self._login_button = QPushButton("Войти")
        self._login_button.setDefault(True)
        self._login_button.setProperty("cta", True)
        self._login_button.clicked.connect(self._on_submit)

        self._register_button = QPushButton("Регистрация")
        self._register_button.clicked.connect(self.register_requested.emit)

        buttons_row = QHBoxLayout()
        buttons_row.addWidget(self._register_button)
        buttons_row.addStretch()
        buttons_row.addWidget(self._login_button)

        server_url = self._context.settings.api_base_url
        self._server_label = QLabel(f"Сервер: {_server_display(server_url)}")
        self._server_label.setToolTip(server_url)
        set_tone(self._server_label, "muted")

        self._change_server_button = QPushButton("Изменить…")
        self._change_server_button.clicked.connect(self.server_change_requested.emit)

        server_row = QHBoxLayout()
        server_row.addWidget(self._server_label)
        server_row.addStretch()
        server_row.addWidget(self._change_server_button)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("<h2>Учёт выполнения задач</h2>"))
        layout.addLayout(form)
        layout.addWidget(self._error_label)
        layout.addLayout(buttons_row)
        layout.addLayout(server_row)

    def _on_submit(self) -> None:
        login = self._login_edit.text().strip()
        password = self._password_edit.text()
        if not login or not password:
            self._show_error("Введите логин и пароль.")
            return

        self._set_busy(True)
        request = LoginRequest(login=login, password=password)
        run_async(
            self._context.thread_pool,
            lambda: self._context.auth_api.login(request),
            self._on_login_success,
            self._on_login_error,
        )

    def _on_login_success(self, result: object) -> None:
        self._set_busy(False)
        self._password_edit.clear()
        user = result if isinstance(result, UserDto) else None
        if user is not None:
            self.login_succeeded.emit(user)

    def _on_login_error(self, exc: Exception) -> None:
        self._set_busy(False)
        if isinstance(exc, ApiError) and exc.status_code == 403:
            self._show_error(exc.detail)
        elif isinstance(exc, NetworkError):
            self._show_error(
                "Нет соединения с сервером. Проверьте, что сервер запущен и адрес указан "
                "верно (кнопка «Изменить…»)."
            )
        else:
            self._show_error(humanize_error(exc))

    def _set_busy(self, busy: bool) -> None:
        self._login_button.setEnabled(not busy)
        self._register_button.setEnabled(not busy)
        self._change_server_button.setEnabled(not busy)
        self._login_button.setText("Выполняется вход..." if busy else "Войти")

    def _show_error(self, message: str) -> None:
        self._error_label.setText(message)
        self._error_label.show()


def _server_display(api_url: str) -> str:
    """host:port для строки «Сервер:»; https явно помечается схемой."""
    parts = urlsplit(api_url)
    return api_url if parts.scheme == "https" else parts.netloc

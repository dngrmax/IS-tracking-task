"""Экран входа. Единственная точка, где пользователь вводит пароль —

пароль уходит в теле POST /auth/login и никогда не сохраняется клиентом:
сервер отвечает установкой HttpOnly cookie с JWT, клиент лишь переносит
эту cookie в следующих запросах через HttpClient.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from app.core.app_context import AppContext
from app.core.exceptions import ApiError
from app.models.dto import UserDto
from app.models.requests import LoginRequest
from app.ui import icons
from app.ui.components import Badge, Button, heading
from app.ui.theme import COLORS, style
from app.utils.errors import humanize_error
from app.workers.network_worker import run_async


class LoginWindow(QWidget):
    login_succeeded = Signal(object)  # UserDto
    register_requested = Signal()

    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self.setWindowTitle("Вход")
        self.resize(1440, 900)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_brand_panel())
        root.addWidget(self._build_form_panel(), stretch=1)

    def _build_brand_panel(self) -> QWidget:
        panel = QFrame()
        panel.setFixedWidth(640)
        style(panel, f"background-color: {COLORS['sidebar']};")

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(72, 72, 72, 72)
        layout.addStretch(1)

        # tagline = QLabel(
        #     "Единая система учёта выполнения задач для команд и руководителей. "
        #     "Все действия и статусы подтверждает сервер."
        # )
        # tagline.setWordWrap(True)
        # tagline.setMaximumWidth(380)
        # style(tagline, f"font-size: 16px; line-height: 1.6; color: {COLORS['sidebar_text']}; margin-top: 16px;")
        # layout.addWidget(tagline)

        # badges_row = QHBoxLayout()
        # badges_row.setSpacing(10)
        # badges_row.addWidget(Badge("Новая", "rgba(233,234,242,0.14)", "#C7CBE8", "#8B92D6"))
        # badges_row.addWidget(Badge("В работе", "rgba(251,238,218,0.14)", "#F0CE9C", "#E0A94A"))
        # badges_row.addWidget(Badge("Выполнена", "rgba(225,240,229,0.14)", "#A9E0BB", "#5CC17F"))
        # badges_row.addStretch(1)
        # badges_container = QVBoxLayout()
        # badges_container.setContentsMargins(0, 40, 0, 0)
        # badges_container.addLayout(badges_row)
        # layout.addLayout(badges_container)

        layout.addStretch(2)
        return panel

    def _build_form_panel(self) -> QWidget:
        panel = QFrame()
        style(panel, f"background-color: {COLORS['bg_surface']};")
        outer = QHBoxLayout(panel)
        outer.addStretch(1)

        card = QWidget()
        card.setFixedWidth(360)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        card_layout.addWidget(heading("Вход в систему", "h1"))

        subtitle = QLabel("Введите логин и пароль, выданные администратором после подтверждения регистрации.")
        subtitle.setWordWrap(True)
        style(subtitle, f"font-size: 13px; color: {COLORS['text_secondary']}; margin-top: 8px;")
        card_layout.addWidget(subtitle)
        card_layout.addSpacing(28)

        card_layout.addWidget(self._field_label("Логин"))
        self._login_edit = QLineEdit()
        self._login_edit.setPlaceholderText("a.ivanova")
        self._login_edit.setFixedHeight(44)
        card_layout.addWidget(self._login_edit)
        card_layout.addSpacing(18)

        card_layout.addWidget(self._field_label("Пароль"))
        self._password_edit = QLineEdit()
        self._password_edit.setPlaceholderText("••••••••")
        self._password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._password_edit.setFixedHeight(44)
        self._password_edit.returnPressed.connect(self._on_submit)
        card_layout.addWidget(self._password_edit)

        self._error_box = self._build_error_box()
        self._error_box.hide()
        card_layout.addWidget(self._error_box)

        card_layout.addSpacing(20)
        self._login_button = Button("Войти", variant="primary")
        self._login_button.setFixedWidth(360)
        self._login_button.setDefault(True)
        self._login_button.clicked.connect(self._on_submit)
        card_layout.addWidget(self._login_button)

        card_layout.addSpacing(24)
        footer = QHBoxLayout()
        footer.addStretch(1)
        footer_text = QLabel("Нет аккаунта?")
        style(footer_text, f"font-size: 13px; color: {COLORS['text_secondary']};")
        self._register_button = Button("Зарегистрироваться", variant="link")
        self._register_button.clicked.connect(self.register_requested.emit)
        footer.addWidget(footer_text)
        footer.addWidget(self._register_button)
        footer.addStretch(1)
        card_layout.addLayout(footer)

        centered = QVBoxLayout()
        centered.addStretch(1)
        centered.addWidget(card)
        centered.addStretch(1)
        outer.addLayout(centered)
        outer.addStretch(1)
        return panel

    def _field_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setProperty("role", "label")
        style(label, "margin-bottom: 6px;")
        return label

    def _build_error_box(self) -> QWidget:
        box = QFrame()
        style(box, f"background-color: {COLORS['danger_tint']}; border-radius: 8px;")
        layout = QHBoxLayout(box)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        icon_label = QLabel()
        icon_label.setPixmap(icons.pixmap("warning", color=COLORS["danger"], size=15))
        icon_label.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addWidget(icon_label)
        self._error_text = QLabel("")
        self._error_text.setWordWrap(True)
        style(self._error_text, f"color: {COLORS['danger']}; font-size: 12.5px;")
        layout.addWidget(self._error_text, stretch=1)
        wrapper = QVBoxLayout()
        wrapper.setContentsMargins(0, 14, 0, 0)
        wrapper.addWidget(box)
        holder = QWidget()
        holder.setLayout(wrapper)
        self._error_holder = holder
        return holder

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
        else:
            self._show_error(humanize_error(exc))

    def _set_busy(self, busy: bool) -> None:
        self._login_button.setEnabled(not busy)
        self._register_button.setEnabled(not busy)
        self._login_button.setText("Выполняется вход..." if busy else "Войти")

    def _show_error(self, message: str) -> None:
        self._error_text.setText(message)
        self._error_holder.show()

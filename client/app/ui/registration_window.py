"""Экран регистрации: форма → «Заявка отправлена» (см. Registration.dc.html)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.app_context import AppContext
from app.models.requests import RegisterRequest
from app.ui import icons
from app.ui.components import Button, heading
from app.ui.theme import COLORS, set_tone, style
from app.utils.errors import humanize_error
from app.workers.network_worker import run_async


class RegistrationWindow(QWidget):
    back_to_login_requested = Signal()

    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self.setWindowTitle("Регистрация")
        self.resize(1440, 900)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_brand_panel())

        right = QFrame()
        style(right, f"background-color: {COLORS['bg_surface']};")
        right_layout = QHBoxLayout(right)
        right_layout.addStretch(1)

        self._stack = QStackedWidget()
        self._stack.setFixedWidth(380)
        self._stack.addWidget(self._build_form_page())
        self._stack.addWidget(self._build_success_page())

        centered = QVBoxLayout()
        centered.addStretch(1)
        centered.addWidget(self._stack)
        centered.addStretch(1)
        right_layout.addLayout(centered)
        right_layout.addStretch(1)

        root.addWidget(right, stretch=1)

    def _build_brand_panel(self) -> QWidget:
        panel = QFrame()
        panel.setFixedWidth(640)
        style(panel, f"background-color: {COLORS['sidebar']};")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(72, 72, 72, 72)
        layout.addStretch(1)


        tagline = QLabel(
            "Регистрация проходит модерацию: новый сотрудник получает доступ "
            "только после подтверждения администратором."
        )
        tagline.setWordWrap(True)
        tagline.setMaximumWidth(380)
        style(tagline, f"font-size: 16px; line-height: 1.6; color: {COLORS['sidebar_text']}; margin-top: 16px;")
        layout.addWidget(tagline)
        layout.addStretch(2)
        return panel

    def _field_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setProperty("role", "label")
        style(label, "margin-bottom: 6px;")
        return label

    def _build_form_page(self) -> QWidget:
        page = QWidget()
        page.setFixedWidth(360)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)

        layout.addWidget(heading("Регистрация", "h1"))
        subtitle = QLabel("Заявка будет отправлена администратору на подтверждение.")
        subtitle.setWordWrap(True)
        style(subtitle, f"font-size: 13px; color: {COLORS['text_secondary']}; margin-top: 8px;")
        layout.addWidget(subtitle)
        layout.addSpacing(26)

        layout.addWidget(self._field_label("Email"))
        self._email_edit = QLineEdit()
        self._email_edit.setPlaceholderText("name@company.ru")
        self._email_edit.setFixedHeight(44)
        layout.addWidget(self._email_edit)
        layout.addSpacing(16)

        layout.addWidget(self._field_label("Логин"))
        self._login_edit = QLineEdit()
        self._login_edit.setPlaceholderText("a.ivanova")
        self._login_edit.setFixedHeight(44)
        layout.addWidget(self._login_edit)
        layout.addSpacing(16)

        layout.addWidget(self._field_label("Пароль"))
        self._password_edit = QLineEdit()
        self._password_edit.setPlaceholderText("••••••••")
        self._password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._password_edit.setFixedHeight(44)
        layout.addWidget(self._password_edit)
        layout.addSpacing(16)

        layout.addWidget(self._field_label("Подтверждение пароля"))
        self._password_confirm_edit = QLineEdit()
        self._password_confirm_edit.setPlaceholderText("••••••••")
        self._password_confirm_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._password_confirm_edit.setFixedHeight(44)
        self._password_confirm_edit.returnPressed.connect(self._on_submit)
        layout.addWidget(self._password_confirm_edit)

        self._message_label = QLabel("")
        self._message_label.setWordWrap(True)
        style(self._message_label, "margin-top: 10px;")
        self._message_label.hide()
        layout.addWidget(self._message_label)

        layout.addSpacing(24)
        self._submit_button = Button("Зарегистрироваться", variant="primary")
        self._submit_button.setFixedWidth(360)
        self._submit_button.clicked.connect(self._on_submit)
        layout.addWidget(self._submit_button)

        layout.addSpacing(24)
        footer = QHBoxLayout()
        footer.addStretch(1)
        footer_text = QLabel("Уже есть аккаунт?")
        style(footer_text, f"font-size: 13px; color: {COLORS['text_secondary']};")
        back_button = Button("Войти", variant="link")
        back_button.clicked.connect(self.back_to_login_requested.emit)
        footer.addWidget(footer_text)
        footer.addWidget(back_button)
        footer.addStretch(1)
        layout.addLayout(footer)
        layout.addStretch(1)
        return page

    def _build_success_page(self) -> QWidget:
        page = QWidget()
        page.setFixedWidth(380)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)

        icon_circle = QFrame()
        icon_circle.setFixedSize(56, 56)
        style(icon_circle, "background-color: #E4EEEC; border-radius: 28px;")
        icon_layout = QVBoxLayout(icon_circle)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon_label = QLabel()
        icon_label.setPixmap(icons.pixmap("check", color="#235850", size=26, stroke_width=2))
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_layout.addWidget(icon_label)

        icon_row = QHBoxLayout()
        icon_row.addStretch(1)
        icon_row.addWidget(icon_circle)
        icon_row.addStretch(1)
        layout.addLayout(icon_row)
        layout.addSpacing(20)

        title = heading("Заявка отправлена", "h2")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        message = QLabel(
            "Регистрация отправлена на подтверждение администратора. Ожидайте подтверждения."
        )
        message.setWordWrap(True)
        message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        style(message, f"font-size: 14px; color: {COLORS['text_secondary']}; line-height: 1.6; margin: 14px 0;")
        layout.addWidget(message)
        layout.addSpacing(14)

        back_button = Button("Вернуться к входу", variant="ghost", height=44)
        back_button.clicked.connect(self.back_to_login_requested.emit)
        button_row = QHBoxLayout()
        button_row.addStretch(1)
        button_row.addWidget(back_button)
        button_row.addStretch(1)
        layout.addLayout(button_row)
        layout.addStretch(1)
        return page

    def _on_submit(self) -> None:
        email = self._email_edit.text().strip()
        login = self._login_edit.text().strip()
        password = self._password_edit.text()
        password_confirmation = self._password_confirm_edit.text()

        if not email or not login or not password:
            self._show_message("Заполните email, логин и пароль.", is_error=True)
            return
        if password != password_confirmation:
            self._show_message("Пароли не совпадают.", is_error=True)
            return

        self._set_busy(True)
        request = RegisterRequest(
            email=email, login=login, password=password, password_confirmation=password_confirmation
        )
        run_async(
            self._context.thread_pool,
            lambda: self._context.auth_api.register(request),
            self._on_register_success,
            self._on_register_error,
        )

    def _on_register_success(self, _result: object) -> None:
        self._set_busy(False)
        self._clear_form()
        self._stack.setCurrentIndex(1)

    def _on_register_error(self, exc: Exception) -> None:
        self._set_busy(False)
        self._show_message(humanize_error(exc), is_error=True)

    def _clear_form(self) -> None:
        self._email_edit.clear()
        self._login_edit.clear()
        self._password_edit.clear()
        self._password_confirm_edit.clear()
        self._message_label.hide()

    def _set_busy(self, busy: bool) -> None:
        self._submit_button.setEnabled(not busy)
        self._submit_button.setText("Отправка..." if busy else "Зарегистрироваться")

    def _show_message(self, message: str, *, is_error: bool) -> None:
        set_tone(self._message_label, "error" if is_error else "success")
        self._message_label.setText(message)
        self._message_label.show()

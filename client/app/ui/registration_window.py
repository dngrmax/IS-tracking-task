from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.app_context import AppContext
from app.models.requests import RegisterRequest
from app.ui.personal_data_policy_dialog import PersonalDataPolicyDialog
from app.ui.theme import set_tone
from app.utils.errors import humanize_error
from app.workers.network_worker import run_async


class RegistrationWindow(QWidget):
    back_to_login_requested = Signal()

    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self.setWindowTitle("Регистрация — учёт задач")
        self.setMinimumWidth(380)
        self._build_ui()

    def _build_ui(self) -> None:
        self._email_edit = QLineEdit()
        self._email_edit.setPlaceholderText("email@example.com")

        self._login_edit = QLineEdit()
        self._login_edit.setPlaceholderText("Логин")

        self._password_edit = QLineEdit()
        self._password_edit.setEchoMode(QLineEdit.EchoMode.Password)

        self._password_confirm_edit = QLineEdit()
        self._password_confirm_edit.setEchoMode(QLineEdit.EchoMode.Password)

        form = QFormLayout()
        form.addRow("Email:", self._email_edit)
        form.addRow("Логин:", self._login_edit)
        form.addRow("Пароль:", self._password_edit)
        form.addRow("Повтор пароля:", self._password_confirm_edit)

        # QCheckBox не умеет показывать ссылки, поэтому кликабельная часть фразы —
        # отдельный QLabel рядом с флажком.
        self._consent_checkbox = QCheckBox("Я согласен(на) на")
        consent_link = QLabel('<a href="#">обработку персональных данных</a>')
        consent_link.setCursor(Qt.CursorShape.PointingHandCursor)
        consent_link.linkActivated.connect(self._show_policy)

        consent_row = QHBoxLayout()
        consent_row.setSpacing(4)
        consent_row.addWidget(self._consent_checkbox)
        consent_row.addWidget(consent_link)
        consent_row.addStretch()

        self._message_label = QLabel("")
        self._message_label.setWordWrap(True)
        self._message_label.hide()

        self._submit_button = QPushButton("Зарегистрироваться")
        self._submit_button.setProperty("cta", True)
        self._submit_button.clicked.connect(self._on_submit)

        self._back_button = QPushButton("Назад ко входу")
        self._back_button.clicked.connect(self.back_to_login_requested.emit)

        buttons_row = QHBoxLayout()
        buttons_row.addWidget(self._back_button)
        buttons_row.addStretch()
        buttons_row.addWidget(self._submit_button)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("<h2>Регистрация нового сотрудника</h2>"))
        layout.addLayout(form)
        layout.addLayout(consent_row)
        layout.addWidget(self._message_label)
        layout.addLayout(buttons_row)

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
        if not self._consent_checkbox.isChecked():
            self._show_message(
                "Необходимо дать согласие на обработку персональных данных.", is_error=True
            )
            return

        self._set_busy(True)
        request = RegisterRequest(
            email=email, login=login, password=password, password_confirmation=password_confirmation,
            personal_data_consent=self._consent_checkbox.isChecked(),
        )
        run_async(
            self._context.thread_pool,
            lambda: self._context.auth_api.register(request),
            self._on_register_success,
            self._on_register_error,
        )

    def _show_policy(self) -> None:
        PersonalDataPolicyDialog(self).exec()

    def _on_register_success(self, result: object) -> None:
        self._set_busy(False)
        message = str(result) if result else (
            "Регистрация отправлена на подтверждение администратора. Ожидайте подтверждения."
        )
        self._show_message(message, is_error=False)
        self._clear_form()

    def _on_register_error(self, exc: Exception) -> None:
        self._set_busy(False)
        self._show_message(humanize_error(exc), is_error=True)

    def _clear_form(self) -> None:
        self._email_edit.clear()
        self._login_edit.clear()
        self._password_edit.clear()
        self._password_confirm_edit.clear()
        self._consent_checkbox.setChecked(False)

    def _set_busy(self, busy: bool) -> None:
        self._submit_button.setEnabled(not busy)
        self._submit_button.setText("Отправка..." if busy else "Зарегистрироваться")

    def _show_message(self, message: str, *, is_error: bool) -> None:
        set_tone(self._message_label, "error" if is_error else "success")
        self._message_label.setText(message)
        self._message_label.show()

"""Верхняя панель контентной области (64px, белая) — заголовок экрана,

индикатор WebSocket-соединения, аватар/логин/роль текущего пользователя,
кнопка выхода. См. Main.dc.html / SPEC.md §4.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.models.dto import RoleCode, UserDto
from app.ui.components import Button, avatar_for_role
from app.ui.theme import COLORS, ROLE_COLORS, TOPBAR_HEIGHT, style

_CONNECTION_STYLES = {
    "ok": ("#3C9A5C", "Подключено"),
    "warn": ("#C4841F", "Переподключение..."),
    "error": ("#B85142", "Ошибка соединения"),
}


class TopBar(QWidget):
    logout_requested = Signal()

    def __init__(self, user: UserDto, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._user = user
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(TOPBAR_HEIGHT)
        style(self, f"background-color: {COLORS['bg_surface']}; border-bottom: 1px solid {COLORS['border']};")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(32, 0, 32, 0)
        layout.setSpacing(14)

        self._title_label = QLabel("")
        self._title_label.setStyleSheet(
            "font-family: 'Space Grotesk'; font-size: 21px; font-weight: 600;"
        )
        layout.addWidget(self._title_label)
        layout.addStretch(1)

        self._dot = QFrame()
        self._dot.setFixedSize(6, 6)
        self._connection_text = QLabel("")
        style(self._connection_text, f"font-size: 12px; color: {COLORS['text_secondary']};")
        connection_box = QHBoxLayout()
        connection_box.setSpacing(6)
        connection_box.addWidget(self._dot)
        connection_box.addWidget(self._connection_text)
        layout.addLayout(connection_box)
        self.set_connection_state("warn")

        divider = QFrame()
        divider.setFixedSize(1, 28)
        style(divider, f"background-color: {COLORS['border']};")
        layout.addWidget(divider)

        _, role_fg = ROLE_COLORS.get(user.role.code.value, ROLE_COLORS["WORKER"])
        avatar = avatar_for_role(user.login, user.role.code, size=32)
        identity_box = QVBoxLayout()
        identity_box.setSpacing(0)
        login_label = QLabel(user.login)
        style(login_label, "font-size: 13px; font-weight: 600;")
        role_label = QLabel(user.role.name)
        style(role_label, f"font-size: 11px; font-weight: 600; color: {role_fg};")
        identity_box.addWidget(login_label)
        identity_box.addWidget(role_label)

        identity_row = QHBoxLayout()
        identity_row.setSpacing(10)
        identity_row.addWidget(avatar)
        identity_row.addLayout(identity_box)
        layout.addLayout(identity_row)

        logout_button = Button("Выход", variant="ghost", icon_name="logout")
        logout_button.clicked.connect(self.logout_requested.emit)
        layout.addWidget(logout_button)

    def set_title(self, title: str) -> None:
        self._title_label.setText(title)

    def set_connection_state(self, state: str) -> None:
        color, text = _CONNECTION_STYLES.get(state, _CONNECTION_STYLES["warn"])
        style(self._dot, f"background-color: {color}; border-radius: 3px;")
        self._connection_text.setText(text)

    def set_connection_error(self, message: str) -> None:
        style(self._dot, "background-color: #B85142; border-radius: 3px;")
        self._connection_text.setText(f"Ошибка ({message})")

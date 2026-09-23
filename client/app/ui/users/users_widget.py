"""Экран управления пользователями (UsersAdmin.dc.html, доступен только ADMIN).

Все решения о том, что разрешено — на сервере: клиент просто вызывает
соответствующий endpoint и показывает ответ/ошибку.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.app_context import AppContext
from app.models.dto import RoleCode, UserDto, UserStatus
from app.ui import icons
from app.ui.components import Button, avatar_for_role, role_badge, user_status_badge
from app.ui.theme import COLORS, style
from app.utils.errors import humanize_error
from app.utils.labels import ROLE_LABELS
from app.websocket.events import UserEvent
from app.workers.network_worker import run_async

_COLUMN_WEIGHTS = [1.6, 1.05, 1.6, 0.6, 2.15]
_ROW_HEIGHT = 60


class UsersWidget(QWidget):
    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self._users: dict[int, UserDto] = {}
        self._show_pending_only = False
        self._search_text = ""
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(18)

        toolbar = QHBoxLayout()

        tabs_container = QFrame()
        style(tabs_container, "background-color: #EDEBE3; border-radius: 999px;")
        tabs_layout = QHBoxLayout(tabs_container)
        tabs_layout.setContentsMargins(4, 4, 4, 4)
        tabs_layout.setSpacing(8)
        self._tab_all = _TabButton("Все пользователи")
        self._tab_pending = _TabButton("Ожидают подтверждения", counter=True)
        self._tab_all.clicked.connect(lambda: self._set_pending_only(False))
        self._tab_pending.clicked.connect(lambda: self._set_pending_only(True))
        tabs_layout.addWidget(self._tab_all)
        tabs_layout.addWidget(self._tab_pending)
        toolbar.addWidget(tabs_container)
        toolbar.addStretch(1)

        search_box = QFrame()
        search_box.setFixedWidth(260)
        search_box.setFixedHeight(36)
        style(search_box, f"background-color: {COLORS['bg_surface']}; border: 1px solid {COLORS['border_input']}; border-radius: 8px;")
        search_layout = QHBoxLayout(search_box)
        search_layout.setContentsMargins(14, 0, 14, 0)
        search_layout.setSpacing(8)
        search_icon = QLabel()
        search_icon.setPixmap(icons.pixmap("search", color=COLORS["text_tertiary"], size=15))
        search_layout.addWidget(search_icon)
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Поиск по логину или email")
        style(self._search_edit, "border: none; background: transparent; padding: 0;")
        self._search_edit.textChanged.connect(self._on_search_changed)
        search_layout.addWidget(self._search_edit)
        toolbar.addWidget(search_box)
        layout.addLayout(toolbar)

        table_card = QFrame()
        style(table_card, f"background-color: {COLORS['bg_surface']}; border: 1px solid {COLORS['border']}; border-radius: 12px;")
        card_layout = QVBoxLayout(table_card)
        card_layout.setContentsMargins(0, 0, 0, 0)

        self._table = QTableWidget(0, len(_COLUMN_WEIGHTS))
        self._table.setHorizontalHeaderLabels(["ПОЛЬЗОВАТЕЛЬ", "РОЛЬ", "СТАТУС", "АКТИВЕН", "ДЕЙСТВИЯ"])
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self._table.setShowGrid(False)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(_ROW_HEIGHT)
        self._table.horizontalHeader().setFixedHeight(44)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, len(_COLUMN_WEIGHTS)):
            self._table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
        card_layout.addWidget(self._table)
        layout.addWidget(table_card, stretch=1)

        self._apply_column_widths()
        self._update_tabs()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._apply_column_widths()

    def _apply_column_widths(self) -> None:
        # См. комментарий в TasksWidget._apply_column_widths — viewport()
        # вложенной таблицы отстаёт от resizeEvent самого виджета.
        available = max(self.width() - 68, 400)
        total_weight = sum(_COLUMN_WEIGHTS)
        for column in range(1, len(_COLUMN_WEIGHTS)):
            width = int(available * _COLUMN_WEIGHTS[column] / total_weight)
            self._table.setColumnWidth(column, max(width, 60))

    def _set_pending_only(self, pending_only: bool) -> None:
        self._show_pending_only = pending_only
        self._update_tabs()
        self.refresh()

    def _update_tabs(self) -> None:
        self._tab_all.set_active(not self._show_pending_only)
        self._tab_pending.set_active(self._show_pending_only)
        pending_count = sum(1 for u in self._users.values() if u.status == UserStatus.PENDING)
        self._tab_pending.set_counter(pending_count)

    def _on_search_changed(self, text: str) -> None:
        self._search_text = text.strip().lower()
        self._render_rows(self._filtered_users())

    def refresh(self) -> None:
        status = UserStatus.PENDING if self._show_pending_only else None
        run_async(
            self._context.thread_pool,
            lambda: self._context.users_api.list_users(status),
            self._on_loaded,
            self._on_load_failed,
        )

    def _on_loaded(self, result: object) -> None:
        users = result if isinstance(result, list) else []
        self._users = {user.id: user for user in users}
        self._update_tabs()
        self._render_rows(self._filtered_users())

    def _on_load_failed(self, exc: Exception) -> None:
        QMessageBox.warning(self, "Не удалось загрузить пользователей", humanize_error(exc))

    def _filtered_users(self) -> list[UserDto]:
        users = sorted(self._users.values(), key=lambda u: u.id)
        if not self._search_text:
            return users
        return [
            u for u in users if self._search_text in u.login.lower() or self._search_text in u.email.lower()
        ]

    def _render_rows(self, users: list[UserDto]) -> None:
        self._table.setRowCount(0)
        for user in users:
            row = self._table.rowCount()
            self._table.insertRow(row)
            self._table.setRowHeight(row, _ROW_HEIGHT)
            self._set_row(row, user)

    def _set_row(self, row: int, user: UserDto) -> None:
        highlight = user.status == UserStatus.PENDING
        dim = not user.is_active

        identity_row = QHBoxLayout()
        identity_row.setSpacing(10)
        avatar = avatar_for_role(user.login, user.role.code, size=30, pending=highlight)
        identity_row.addWidget(avatar)
        text_box = QVBoxLayout()
        text_box.setSpacing(0)
        login_label = QLabel(user.login)
        style(login_label, "font-size: 13.5px; font-weight: 600;")
        email_label = QLabel(user.email)
        style(email_label, f"font-size: 12px; color: {COLORS['text_tertiary']};")
        text_box.addWidget(login_label)
        text_box.addWidget(email_label)
        identity_row.addLayout(text_box)
        identity_row.addStretch(1)
        identity_cell = self._cell(identity_row, highlight=highlight, dim=dim, id_value=user.id)
        self._table.setCellWidget(row, 0, identity_cell)

        role_row = QHBoxLayout()
        role_row.addWidget(role_badge(user.role.code))
        role_row.addStretch(1)
        self._table.setCellWidget(row, 1, self._cell(role_row, highlight=highlight, dim=dim))

        status_row = QHBoxLayout()
        status_row.addWidget(user_status_badge(user.status))
        status_row.addStretch(1)
        self._table.setCellWidget(row, 2, self._cell(status_row, highlight=highlight))

        active_label = QLabel("Да" if user.is_active else "Нет")
        active_label.setStyleSheet(
            f"font-size: 13px; color: {COLORS['text_primary'] if user.is_active else COLORS['text_tertiary']};"
        )
        active_row = QHBoxLayout()
        active_row.addWidget(active_label)
        self._table.setCellWidget(row, 3, self._cell(active_row, highlight=highlight))

        actions_row = QHBoxLayout()
        actions_row.setSpacing(8)
        for widget in self._action_widgets(user):
            actions_row.addWidget(widget)
        actions_row.addStretch(1)
        self._table.setCellWidget(row, 4, self._cell(actions_row, highlight=highlight))

    def _action_widgets(self, user: UserDto) -> list[QWidget]:
        if user.status == UserStatus.PENDING:
            approve = Button("Подтвердить", variant="primarySmall")
            approve.clicked.connect(lambda: self._on_approve(user.id))
            reject = Button("Отклонить", variant="ghostDanger", height=30)
            reject.clicked.connect(lambda: self._on_reject(user.id))
            return [approve, reject]
        if user.status == UserStatus.REJECTED:
            label = QLabel("—")
            style(label, f"color: {COLORS['text_tertiary']};")
            return [label]
        if not user.is_active:
            activate = Button("Активировать", variant="ghostSuccess", height=30)
            activate.clicked.connect(lambda: self._on_activate(user.id))
            return [activate]
        role_button = Button("Роль", variant="ghost", icon_name="edit", height=30)
        role_button.clicked.connect(lambda: self._on_change_role(user.id))
        deactivate = Button("Деактивировать", variant="ghostDanger", height=30)
        deactivate.clicked.connect(lambda: self._on_deactivate(user.id))
        return [role_button, deactivate]

    def _cell(self, layout, *, highlight: bool = False, dim: bool = False, id_value: int | None = None) -> QWidget:
        wrapper = QFrame()
        bg = "#FDFAF3" if highlight else "transparent"
        style(wrapper, f"background-color: {bg}; border-bottom: 1px solid {COLORS['border']};")
        outer = QHBoxLayout(wrapper)
        outer.setContentsMargins(14, 0, 14, 0)
        inner_holder = QWidget()
        inner_holder.setLayout(layout)
        outer.addWidget(inner_holder)
        if dim:
            effect = QGraphicsOpacityEffect(inner_holder)
            effect.setOpacity(0.55)
            inner_holder.setGraphicsEffect(effect)
        if id_value is not None:
            wrapper.setProperty("userId", id_value)
        return wrapper

    def _find_row(self, user_id: int) -> int | None:
        for row in range(self._table.rowCount()):
            widget = self._table.cellWidget(row, 0)
            if widget is not None and widget.property("userId") == user_id:
                return row
        return None

    def handle_user_event(self, event: UserEvent) -> None:
        self._users[event.user.id] = event.user
        self._update_tabs()
        if self._show_pending_only and event.user.status != UserStatus.PENDING:
            row = self._find_row(event.user.id)
            if row is not None:
                self._table.removeRow(row)
            return
        self._render_rows(self._filtered_users())

    def _on_approve(self, user_id: int) -> None:
        self._run(lambda: self._context.users_api.approve(user_id), "Не удалось подтвердить регистрацию")

    def _on_reject(self, user_id: int) -> None:
        self._run(lambda: self._context.users_api.reject(user_id), "Не удалось отклонить регистрацию")

    def _on_change_role(self, user_id: int) -> None:
        user = self._users.get(user_id)
        if user is None:
            return
        roles = list(RoleCode)
        labels = [ROLE_LABELS[r] for r in roles]
        current_index = roles.index(user.role.code) if user.role.code in roles else 0
        choice, ok = QInputDialog.getItem(
            self, "Изменить роль", f"Новая роль для {user.login}:", labels, current_index, False
        )
        if not ok:
            return
        new_role = roles[labels.index(choice)]
        self._run(
            lambda: self._context.users_api.update_user(user_id, role_code=new_role),
            "Не удалось изменить роль",
        )

    def _on_deactivate(self, user_id: int) -> None:
        user = self._users.get(user_id)
        if user is None:
            return
        confirm = QMessageBox.question(
            self,
            "Деактивация пользователя",
            f"Деактивировать пользователя {user.login}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        self._run(lambda: self._context.users_api.deactivate(user_id), "Не удалось деактивировать пользователя")

    def _on_activate(self, user_id: int) -> None:
        self._run(lambda: self._context.users_api.update_user(user_id, is_active=True), "Не удалось активировать пользователя")

    def _run(self, call: Callable[[], object], error_title: str) -> None:
        run_async(
            self._context.thread_pool,
            call,
            self._apply_user_update,
            lambda exc: QMessageBox.warning(self, error_title, humanize_error(exc)),
        )

    def _apply_user_update(self, result: object) -> None:
        if isinstance(result, UserDto):
            self._users[result.id] = result
            self._update_tabs()
            self._render_rows(self._filtered_users())


class _TabButton(QFrame):
    clicked = Signal()

    def __init__(self, text: str, *, counter: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(34)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 16, 0)
        layout.setSpacing(8)
        self._label = QLabel(text)
        layout.addWidget(self._label)
        self._counter_label: QLabel | None = None
        if counter:
            self._counter_label = QLabel("0")
            self._counter_label.setFixedHeight(18)
            layout.addWidget(self._counter_label)
        self.set_active(False)

    def set_counter(self, value: int) -> None:
        if self._counter_label is not None:
            self._counter_label.setText(str(value))
            self._counter_label.setVisible(value > 0)

    def set_active(self, active: bool) -> None:
        if active:
            style(self, "background-color: #1C1B18; border-radius: 999px;")
            style(self._label, "color: #FFFFFF; font-size: 13px; font-weight: 600; background: transparent;")
        else:
            style(self, "background-color: transparent; border-radius: 999px;")
            style(self._label, "color: #5B5947; font-size: 13px; font-weight: 600; background: transparent;")
        if self._counter_label is not None:
            style(
                self._counter_label,
                "background-color: #FBEEDA; color: #92600F; border-radius: 999px; padding: 1px 7px; font-size: 11px;",
            )

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().mousePressEvent(event)
        self.clicked.emit()

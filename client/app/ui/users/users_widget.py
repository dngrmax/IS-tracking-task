"""Экран управления пользователями (доступен только ADMIN).

Все решения о том, что разрешено — на сервере: клиент просто вызывает
соответствующий endpoint и показывает ответ/ошибку.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.app_context import AppContext
from app.models.dto import RoleCode, UserDto, UserStatus
from app.utils.errors import humanize_error
from app.utils.labels import ROLE_LABELS, USER_STATUS_LABELS
from app.utils.qt_helpers import SortableTableItem, combo_enum_data, sorting_paused
from app.websocket.events import UserEvent
from app.workers.network_worker import run_async

_COLUMNS = ["ID", "Email", "Логин", "Роль", "Статус", "Активен"]
_USER_ID_ROLE = Qt.ItemDataRole.UserRole
_STATUS_FILTERS: list[tuple[str, UserStatus | None]] = [
    ("Все", None),
    ("Ожидают подтверждения", UserStatus.PENDING),
    ("Подтверждены", UserStatus.APPROVED),
    ("Отклонены", UserStatus.REJECTED),
]


class UsersWidget(QWidget):
    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self._users: dict[int, UserDto] = {}
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        self._status_filter = QComboBox()
        for label, value in _STATUS_FILTERS:
            self._status_filter.addItem(label, value)
        self._status_filter.currentIndexChanged.connect(lambda _i: self.refresh())

        self._refresh_button = QPushButton("Обновить")
        self._refresh_button.clicked.connect(self.refresh)

        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel("Показать:"))
        toolbar.addWidget(self._status_filter)
        toolbar.addWidget(self._refresh_button)
        toolbar.addStretch()

        self._table = QTableWidget(0, len(_COLUMNS))
        self._table.setHorizontalHeaderLabels(_COLUMNS)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.verticalHeader().setVisible(False)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.setSortingEnabled(True)
        self._table.itemSelectionChanged.connect(self._update_action_buttons)

        self._approve_button = QPushButton("Подтвердить")
        self._approve_button.setProperty("cta", True)
        self._approve_button.clicked.connect(self._on_approve)
        self._reject_button = QPushButton("Отклонить")
        self._reject_button.setProperty("danger", True)
        self._reject_button.clicked.connect(self._on_reject)
        self._role_button = QPushButton("Изменить роль")
        self._role_button.clicked.connect(self._on_change_role)
        self._deactivate_button = QPushButton("Деактивировать")
        self._deactivate_button.setProperty("danger", True)
        self._deactivate_button.clicked.connect(self._on_deactivate)
        self._reactivate_button = QPushButton("Активировать")
        self._reactivate_button.setProperty("cta", True)
        self._reactivate_button.clicked.connect(self._on_reactivate)

        actions = QHBoxLayout()
        for button in (
            self._approve_button,
            self._reject_button,
            self._role_button,
            self._deactivate_button,
            self._reactivate_button,
        ):
            actions.addWidget(button)
        actions.addStretch()

        layout = QVBoxLayout(self)
        layout.addLayout(toolbar)
        layout.addWidget(self._table)
        layout.addLayout(actions)
        self._update_action_buttons()

    def refresh(self) -> None:
        status = combo_enum_data(self._status_filter, UserStatus)
        run_async(
            self._context.thread_pool,
            lambda: self._context.users_api.list_users(status),
            self._on_loaded,
            self._on_load_failed,
        )

    def _on_loaded(self, result: object) -> None:
        users = result if isinstance(result, list) else []
        self._users = {user.id: user for user in users}
        self._render_rows(sorted(self._users.values(), key=lambda u: u.id))

    def _on_load_failed(self, exc: Exception) -> None:
        QMessageBox.warning(self, "Не удалось загрузить пользователей", humanize_error(exc))

    def _render_rows(self, users: list[UserDto]) -> None:
        with sorting_paused(self._table):
            self._table.setRowCount(0)
            for user in users:
                row = self._table.rowCount()
                self._table.insertRow(row)
                self._set_row(row, user)
        self._update_action_buttons()

    def _set_row(self, row: int, user: UserDto) -> None:
        id_item = SortableTableItem(str(user.id), user.id)
        id_item.setData(_USER_ID_ROLE, user.id)
        values = [
            id_item,
            QTableWidgetItem(user.email),
            QTableWidgetItem(user.login),
            QTableWidgetItem(user.role.name),
            QTableWidgetItem(USER_STATUS_LABELS[user.status]),
            QTableWidgetItem("да" if user.is_active else "нет"),
        ]
        for column, item in enumerate(values):
            self._table.setItem(row, column, item)

    def handle_user_event(self, event: UserEvent) -> None:
        self._users[event.user.id] = event.user
        selected = combo_enum_data(self._status_filter, UserStatus)
        with sorting_paused(self._table):
            row = self._find_row(event.user.id)
            if selected not in (None, event.user.status):
                # Пользователь перестал подходить под фильтр (например, заявку подтвердили).
                if row is not None:
                    self._table.removeRow(row)
                return
            if row is not None:
                self._set_row(row, event.user)
            else:
                row = self._table.rowCount()
                self._table.insertRow(row)
                self._set_row(row, event.user)

    def _find_row(self, user_id: int) -> int | None:
        for row in range(self._table.rowCount()):
            item = self._table.item(row, 0)
            if item is not None and item.data(_USER_ID_ROLE) == user_id:
                return row
        return None

    def _selected_user(self) -> UserDto | None:
        row = self._table.currentRow()
        if row < 0:
            return None
        item = self._table.item(row, 0)
        if item is None:
            return None
        return self._users.get(item.data(_USER_ID_ROLE))

    def _update_action_buttons(self) -> None:
        user = self._selected_user()
        is_pending = user is not None and user.status == UserStatus.PENDING
        # Отклонённую заявку можно подтвердить повторно.
        is_rejected = user is not None and user.status == UserStatus.REJECTED
        self._approve_button.setEnabled(is_pending or is_rejected)
        self._reject_button.setEnabled(is_pending)
        # Администратор в системе один: его роль не меняется, а роль ADMIN не назначается.
        self._role_button.setEnabled(user is not None and user.role.code != RoleCode.ADMIN)
        self._deactivate_button.setEnabled(
            user is not None and user.is_active and user.role.code != RoleCode.ADMIN
        )
        self._reactivate_button.setEnabled(user is not None and not user.is_active)

    def _on_approve(self) -> None:
        user = self._selected_user()
        if user is None:
            return
        self._run(lambda: self._context.users_api.approve(user.id), "Не удалось подтвердить регистрацию")

    def _on_reject(self) -> None:
        user = self._selected_user()
        if user is None:
            return
        self._run(lambda: self._context.users_api.reject(user.id), "Не удалось отклонить регистрацию")

    def _on_change_role(self) -> None:
        user = self._selected_user()
        if user is None:
            return
        roles = [role for role in RoleCode if role != RoleCode.ADMIN]
        labels = [ROLE_LABELS[r] for r in roles]
        current_index = roles.index(user.role.code) if user.role.code in roles else 0
        choice, ok = QInputDialog.getItem(
            self, "Изменить роль", f"Новая роль для {user.login}:", labels, current_index, False
        )
        if not ok:
            return
        new_role = roles[labels.index(choice)]
        self._run(
            lambda: self._context.users_api.update_user(user.id, role_code=new_role),
            "Не удалось изменить роль",
        )

    def _on_deactivate(self) -> None:
        user = self._selected_user()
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
        self._run(lambda: self._context.users_api.deactivate(user.id), "Не удалось деактивировать пользователя")

    def _on_reactivate(self) -> None:
        user = self._selected_user()
        if user is None:
            return
        confirm = QMessageBox.question(
            self,
            "Активация пользователя",
            f"Активировать пользователя {user.login}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        self._run(lambda: self._context.users_api.reactivate(user.id), "Не удалось активировать пользователя")

    def _run(self, call: Callable[[], object], error_title: str) -> None:
        run_async(
            self._context.thread_pool,
            call,
            lambda result: self._apply_user_update(result),
            lambda exc: QMessageBox.warning(self, error_title, humanize_error(exc)),
        )

    def _apply_user_update(self, result: object) -> None:
        if isinstance(result, UserDto):
            self._users[result.id] = result
            with sorting_paused(self._table):
                row = self._find_row(result.id)
                if row is not None:
                    self._set_row(row, result)
        self._update_action_buttons()

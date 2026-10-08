"""Список задач: HTTP для первоначальной загрузки, WebSocket — для точечных

обновлений без перезапроса всего списка (см. handle_task_event).
"""

from __future__ import annotations

from datetime import datetime, timezone

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.app_context import AppContext
from app.models.dto import RoleCode, TaskDto, TaskStatusCode, UserDto
from app.ui.tasks.task_form_dialog import TaskFormDialog
from app.utils.errors import humanize_error
from app.utils.labels import TASK_STATUS_LABELS
from app.utils.qt_helpers import SortableTableItem, combo_enum_data, sorting_paused
from app.websocket.events import TaskEvent
from app.workers.network_worker import run_async

_COLUMNS = ["ID", "Название", "Исполнитель", "Статус", "Команда", "Срок"]
_TASK_ID_ROLE = Qt.ItemDataRole.UserRole
_CAN_MANAGE_ROLES = frozenset({RoleCode.TEAM_LEAD, RoleCode.ADMIN})
# Задачи без срока сортируются последними — сравнивать sort_key нужно всегда
# одним типом (datetime), а не подменять его на None у части строк.
_NO_DUE_DATE_SORT_KEY = datetime.max.replace(tzinfo=timezone.utc)


class TasksWidget(QWidget):
    def __init__(self, context: AppContext, current_user: UserDto, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self._current_user = current_user
        self._tasks: dict[int, TaskDto] = {}
        # Команды, которыми руководит текущий тимлид (None — ещё не загружены):
        # нужны, чтобы понять, видна ли ему задача из WS-события и может ли он
        # её редактировать.
        self._led_team_ids: frozenset[int] | None = None
        self._build_ui()
        self._load_team_options()
        self.refresh()

    def _build_ui(self) -> None:
        can_manage = self._current_user.role.code in _CAN_MANAGE_ROLES

        self._status_filter = QComboBox()
        self._status_filter.addItem("Все статусы", None)
        for status_code in TaskStatusCode:
            self._status_filter.addItem(TASK_STATUS_LABELS[status_code], status_code)
        self._status_filter.currentIndexChanged.connect(lambda _i: self.refresh())

        self._team_filter = QComboBox()
        self._team_filter.addItem("Все команды", None)
        self._team_filter.currentIndexChanged.connect(lambda _i: self.refresh())

        self._refresh_button = QPushButton("Обновить")
        self._refresh_button.clicked.connect(self.refresh)

        self._create_button = QPushButton("Создать задачу")
        self._create_button.setProperty("cta", True)
        self._create_button.setVisible(can_manage)
        self._create_button.clicked.connect(self._on_create)

        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel("Статус:"))
        toolbar.addWidget(self._status_filter)
        toolbar.addWidget(QLabel("Команда:"))
        toolbar.addWidget(self._team_filter)
        toolbar.addWidget(self._refresh_button)
        toolbar.addStretch()
        toolbar.addWidget(self._create_button)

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
        self._table.doubleClicked.connect(lambda _index: self._open_selected())

        layout = QVBoxLayout(self)
        layout.addLayout(toolbar)
        layout.addWidget(self._table)

    def _load_team_options(self) -> None:
        loader = (
            self._context.teams_api.list_teams
            if self._current_user.role.code == RoleCode.ADMIN
            else self._context.teams_api.list_my_teams
        )
        run_async(
            self._context.thread_pool, loader, self._on_team_options_loaded, self._on_team_options_load_failed
        )

    def _on_team_options_loaded(self, result: object) -> None:
        teams = result if isinstance(result, list) else []
        self._led_team_ids = frozenset(
            team.id for team in teams if team.team_lead.id == self._current_user.id
        )
        for team in teams:
            self._team_filter.addItem(team.name, team.id)

    def _on_team_options_load_failed(self, exc: Exception) -> None:
        QMessageBox.warning(self, "Не удалось загрузить список команд", humanize_error(exc))

    def refresh(self) -> None:
        status_code = combo_enum_data(self._status_filter, TaskStatusCode)
        team_id = self._team_filter.currentData()
        run_async(
            self._context.thread_pool,
            lambda: self._context.tasks_api.list_tasks(status_code, team_id),
            self._on_loaded,
            self._on_load_failed,
        )

    def _on_loaded(self, result: object) -> None:
        tasks = result if isinstance(result, list) else []
        self._tasks = {task.id: task for task in tasks}
        self._render_rows(sorted(self._tasks.values(), key=lambda t: t.id, reverse=True))

    def _on_load_failed(self, exc: Exception) -> None:
        QMessageBox.warning(self, "Не удалось загрузить задачи", humanize_error(exc))

    def _render_rows(self, tasks: list[TaskDto]) -> None:
        with sorting_paused(self._table):
            self._table.setRowCount(0)
            for task in tasks:
                self._append_row(task)

    def _append_row(self, task: TaskDto) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        self._set_row(row, task)

    def _set_row(self, row: int, task: TaskDto) -> None:
        due_text = task.due_date.astimezone().strftime("%d.%m.%Y %H:%M") if task.due_date else "—"
        due_sort_key = task.due_date if task.due_date is not None else _NO_DUE_DATE_SORT_KEY

        id_item = SortableTableItem(str(task.id), task.id)
        id_item.setData(_TASK_ID_ROLE, task.id)
        values = [
            id_item,
            QTableWidgetItem(task.title),
            QTableWidgetItem(task.assignee.login),
            QTableWidgetItem(task.status.name),
            QTableWidgetItem(task.team.name if task.team else "—"),
            SortableTableItem(due_text, due_sort_key),
        ]
        for column, item in enumerate(values):
            self._table.setItem(row, column, item)

    def _find_row(self, task_id: int) -> int | None:
        for row in range(self._table.rowCount()):
            item = self._table.item(row, 0)
            if item is not None and item.data(_TASK_ID_ROLE) == task_id:
                return row
        return None

    def _matches_filter(self, task: TaskDto) -> bool:
        status_selected = combo_enum_data(self._status_filter, TaskStatusCode)
        status_ok = status_selected is None or task.status.code == status_selected
        team_selected = self._team_filter.currentData()
        team_ok = team_selected is None or (task.team is not None and task.team.id == team_selected)
        return status_ok and team_ok

    def _is_visible(self, task: TaskDto) -> bool:
        """Повторяет правило сервера (TaskService.list_tasks): после
        переназначения или смены команды задача может перестать быть видна.
        """
        role = self._current_user.role.code
        user_id = self._current_user.id
        if role == RoleCode.ADMIN or task.assignee.id == user_id:
            return True
        if role != RoleCode.TEAM_LEAD:
            return False
        if task.creator.id == user_id or self._led_team_ids is None:
            return True
        return task.team is not None and task.team.id in self._led_team_ids

    def upsert_task(self, task: TaskDto) -> None:
        if not self._is_visible(task):
            self.remove_task(task.id)
            return
        self._tasks[task.id] = task
        with sorting_paused(self._table):
            row = self._find_row(task.id)
            if not self._matches_filter(task):
                if row is not None:
                    self._table.removeRow(row)
                return
            if row is not None:
                self._set_row(row, task)
            else:
                self._append_row(task)

    def remove_task(self, task_id: int) -> None:
        self._tasks.pop(task_id, None)
        row = self._find_row(task_id)
        if row is not None:
            self._table.removeRow(row)

    def handle_task_event(self, event: TaskEvent) -> None:
        if event.name == "task.deleted":
            self.remove_task(event.task.id)
        else:
            self.upsert_task(event.task)

    def _selected_task(self) -> TaskDto | None:
        row = self._table.currentRow()
        if row < 0:
            return None
        item = self._table.item(row, 0)
        if item is None:
            return None
        return self._tasks.get(item.data(_TASK_ID_ROLE))

    def _open_selected(self) -> None:
        task = self._selected_task()
        if task is None:
            return
        dialog = TaskFormDialog(
            self._context, self._current_user, task, self._led_team_ids or frozenset(), self
        )
        dialog.exec()
        if dialog.deleted_task_id is not None:
            self.remove_task(dialog.deleted_task_id)
        elif dialog.result_task is not None:
            self.upsert_task(dialog.result_task)

    def _on_create(self) -> None:
        dialog = TaskFormDialog(self._context, self._current_user, None, parent=self)
        dialog.exec()
        if dialog.result_task is not None:
            self.upsert_task(dialog.result_task)

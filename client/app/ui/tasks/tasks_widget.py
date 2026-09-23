"""Список задач (Main.dc.html): HTTP для первоначальной загрузки, WebSocket

— для точечных обновлений без перезапроса всего списка (см. handle_task_event).
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QMessageBox,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.app_context import AppContext
from app.models.dto import RoleCode, TaskDto, TaskStatusCode, UserDto
from app.ui import icons
from app.ui.components import Button, avatar_for_role, task_status_badge
from app.ui.tasks.task_details_panel import Overlay, TaskDetailsPanel
from app.ui.tasks.task_form_dialog import TaskFormDialog
from app.ui.theme import COLORS, style
from app.utils.errors import humanize_error
from app.utils.labels import TASK_STATUS_LABELS
from app.websocket.events import TaskEvent
from app.workers.network_worker import run_async

_TASK_ID_ROLE = Qt.ItemDataRole.UserRole
_CAN_MANAGE_ROLES = frozenset({RoleCode.TEAM_LEAD, RoleCode.ADMIN})
_COLUMN_WEIGHTS = [2.6, 1.15, 1.0, 1.15, 1.2, 0.7]
_ROW_HEIGHT = 64
_PANEL_WIDTH = 480


class TasksWidget(QWidget):
    def __init__(self, context: AppContext, current_user: UserDto, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self._current_user = current_user
        self._tasks: dict[int, TaskDto] = {}
        self._status_filter: TaskStatusCode | None = None
        self._team_filter: tuple[int, str] | None = None
        self._teams_cache: list[tuple[int, str]] = []
        self._build_ui()
        self._load_team_options()
        self.refresh()

    def _build_ui(self) -> None:
        can_manage = self._current_user.role.code in _CAN_MANAGE_ROLES

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(18)

        toolbar = QHBoxLayout()
        self._status_button = Button("Статус: Все", variant="ghost", icon_name="chevron_down")
        self._status_button.clicked.connect(self._show_status_menu)
        self._team_button = Button("Команда: Все", variant="ghost", icon_name="chevron_down")
        self._team_button.clicked.connect(self._show_team_menu)
        toolbar.addWidget(self._status_button)
        toolbar.addWidget(self._team_button)
        toolbar.addStretch(1)

        self._create_button = Button("Новая задача", variant="primary", icon_name="plus")
        self._create_button.setVisible(can_manage)
        self._create_button.clicked.connect(self._on_create)
        toolbar.addWidget(self._create_button)
        layout.addLayout(toolbar)

        table_card = QFrame()
        style(table_card, f"background-color: {COLORS['bg_surface']}; border: 1px solid {COLORS['border']}; border-radius: 12px;")
        card_layout = QVBoxLayout(table_card)
        card_layout.setContentsMargins(0, 0, 0, 0)

        self._table = QTableWidget(0, len(_COLUMN_WEIGHTS))
        self._table.setHorizontalHeaderLabels(["ЗАДАЧА", "ИСПОЛНИТЕЛЬ", "КОМАНДА", "СТАТУС", "СРОК", ""])
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._table.setShowGrid(False)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(_ROW_HEIGHT)
        self._table.horizontalHeader().setFixedHeight(44)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, len(_COLUMN_WEIGHTS)):
            self._table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
        card_layout.addWidget(self._table)
        layout.addWidget(table_card, stretch=1)

        self._overlay = Overlay(self)
        self._overlay.hide()
        self._overlay.clicked.connect(self._close_details)

        self._details_panel = TaskDetailsPanel(self._context, self._current_user, self)
        self._details_panel.hide()
        self._details_panel.closed.connect(self._close_details)
        self._details_panel.task_updated.connect(self.upsert_task)
        self._details_panel.task_deleted.connect(self._on_details_deleted)
        self._details_panel.edit_requested.connect(self._on_edit_from_details)

        self._apply_column_widths()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._apply_column_widths()
        self._position_overlay()

    def _apply_column_widths(self) -> None:
        # Считаем от self.width(), а не table.viewport().width(): во время
        # resizeEvent самого TasksWidget вложенный QTableWidget ещё не успел
        # переразложиться, и его viewport() на этот момент отдаёт старое,
        # более узкое значение — из-за этого колонки 1..5 "залипали" на
        # минимальной ширине первого показа, обрезая бейджи/аватары.
        available = max(self.width() - 68, 500)
        total_weight = sum(_COLUMN_WEIGHTS)
        for column in range(1, len(_COLUMN_WEIGHTS)):
            width = int(available * _COLUMN_WEIGHTS[column] / total_weight)
            self._table.setColumnWidth(column, max(width, 60))

    def _position_overlay(self) -> None:
        self._overlay.setGeometry(self.rect())
        self._details_panel.setGeometry(self.width() - _PANEL_WIDTH, 0, _PANEL_WIDTH, self.height())

    def _show_status_menu(self) -> None:
        menu = QMenu(self)
        all_action = menu.addAction("Все")
        all_action.triggered.connect(lambda: self._set_status_filter(None))
        for status_code in TaskStatusCode:
            action = menu.addAction(TASK_STATUS_LABELS[status_code])
            action.triggered.connect(lambda _checked=False, code=status_code: self._set_status_filter(code))
        menu.exec(self._status_button.mapToGlobal(self._status_button.rect().bottomLeft()))

    def _set_status_filter(self, status_code: TaskStatusCode | None) -> None:
        self._status_filter = status_code
        label = "Все" if status_code is None else TASK_STATUS_LABELS[status_code]
        self._status_button.setText(f"Статус: {label}")
        self.refresh()

    def _show_team_menu(self) -> None:
        menu = QMenu(self)
        all_action = menu.addAction("Все")
        all_action.triggered.connect(lambda: self._set_team_filter(None))
        for team_id, team_name in self._teams_cache:
            action = menu.addAction(team_name)
            action.triggered.connect(lambda _checked=False, tid=team_id, name=team_name: self._set_team_filter((tid, name)))
        menu.exec(self._team_button.mapToGlobal(self._team_button.rect().bottomLeft()))

    def _set_team_filter(self, team: tuple[int, str] | None) -> None:
        self._team_filter = team
        label = "Все" if team is None else team[1]
        self._team_button.setText(f"Команда: {label}")
        self.refresh()

    def _load_team_options(self) -> None:
        loader = (
            self._context.teams_api.list_my_teams
            if self._current_user.role.code == RoleCode.WORKER
            else self._context.teams_api.list_teams
        )
        run_async(
            self._context.thread_pool, loader, self._on_team_options_loaded, self._on_team_options_load_failed
        )

    def _on_team_options_loaded(self, result: object) -> None:
        teams = result if isinstance(result, list) else []
        self._teams_cache = [(team.id, team.name) for team in teams]

    def _on_team_options_load_failed(self, exc: Exception) -> None:
        QMessageBox.warning(self, "Не удалось загрузить список команд", humanize_error(exc))

    def refresh(self) -> None:
        team_id = self._team_filter[0] if self._team_filter else None
        run_async(
            self._context.thread_pool,
            lambda: self._context.tasks_api.list_tasks(self._status_filter, team_id),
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
        self._table.setRowCount(0)
        for task in tasks:
            self._append_row(task)

    def _append_row(self, task: TaskDto) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        self._table.setRowHeight(row, _ROW_HEIGHT)
        self._set_row(row, task)

    def _set_row(self, row: int, task: TaskDto) -> None:
        cancelled = task.status.code == TaskStatusCode.CANCELLED
        title_color = COLORS["text_tertiary"] if cancelled else COLORS["text_primary"]
        strike = "text-decoration: line-through;" if cancelled else ""

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title_label = QLabel(task.title)
        style(title_label, f"font-size: 14px; font-weight: 500; color: {title_color}; {strike}")
        title_box.addWidget(title_label)
        if task.description:
            desc_label = QLabel(task.description)
            style(desc_label, f"font-size: 12px; color: {COLORS['text_tertiary']};")
            title_box.addWidget(desc_label)
        self._table.setCellWidget(row, 0, self._cell(title_box, id_value=task.id))

        assignee_row = QHBoxLayout()
        assignee_row.setSpacing(8)
        assignee_row.addWidget(avatar_for_role(task.assignee.login, None, size=24))
        assignee_color = COLORS["text_tertiary"] if cancelled else COLORS["text_primary"]
        assignee_label = QLabel(task.assignee.login)
        style(assignee_label, f"font-size: 13px; color: {assignee_color};")
        assignee_row.addWidget(assignee_label)
        assignee_row.addStretch(1)
        self._table.setCellWidget(row, 1, self._cell(assignee_row))

        team_label = QLabel(task.team.name if task.team else "—")
        style(team_label, f"font-size: 13px; color: {COLORS['text_tertiary'] if cancelled else COLORS['text_secondary']};")
        team_box = QHBoxLayout()
        team_box.addWidget(team_label)
        self._table.setCellWidget(row, 2, self._cell(team_box))

        status_row = QHBoxLayout()
        status_row.addWidget(task_status_badge(task.status.code))
        status_row.addStretch(1)
        self._table.setCellWidget(row, 3, self._cell(status_row))

        overdue = task.due_date is not None and _is_overdue(task.due_date) and not task.status.is_final
        due_box = QHBoxLayout()
        due_box.setSpacing(5)
        if overdue:
            warn_icon = QLabel()
            warn_icon.setPixmap(icons.pixmap("warning", color=COLORS["danger"], size=13))
            due_box.addWidget(warn_icon)
            due_label = QLabel(_format_date(task.due_date))
            style(due_label, f"font-size: 13px; color: {COLORS['danger']}; font-weight: 600;")
        else:
            due_label = QLabel(_format_date(task.due_date))
            color = COLORS["text_tertiary"] if (cancelled or task.due_date is None) else COLORS["text_secondary"]
            style(due_label, f"font-size: 13px; color: {color};")
        due_box.addWidget(due_label)
        due_box.addStretch(1)
        self._table.setCellWidget(row, 4, self._cell(due_box))

        action_button = Button(variant="icon", icon_name="eye")
        action_button.clicked.connect(lambda _checked=False, task_id=task.id: self._open_details(task_id))
        action_box = QHBoxLayout()
        action_box.addWidget(action_button)
        action_box.addStretch(1)
        self._table.setCellWidget(row, 5, self._cell(action_box))

    def _cell(self, content, *, id_value: int | None = None) -> QWidget:
        wrapper = QFrame()
        style(wrapper, f"border-bottom: 1px solid {COLORS['border']}; background: transparent;")
        if isinstance(content, (QHBoxLayout, QVBoxLayout)):
            outer = QHBoxLayout(wrapper)
            outer.setContentsMargins(14, 0, 14, 0)
            inner_holder = QWidget()
            inner_holder.setLayout(content)
            outer.addWidget(inner_holder)
        if id_value is not None:
            wrapper.setProperty("taskId", id_value)
        return wrapper

    def _find_row(self, task_id: int) -> int | None:
        for row in range(self._table.rowCount()):
            widget = self._table.cellWidget(row, 0)
            if widget is not None and widget.property("taskId") == task_id:
                return row
        return None

    def _matches_filter(self, task: TaskDto) -> bool:
        status_ok = self._status_filter is None or task.status.code == self._status_filter
        team_ok = self._team_filter is None or (task.team is not None and task.team.id == self._team_filter[0])
        return status_ok and team_ok

    def upsert_task(self, task: TaskDto) -> None:
        self._tasks[task.id] = task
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

    def _open_details(self, task_id: int) -> None:
        task = self._tasks.get(task_id)
        if task is None:
            return
        self._position_overlay()
        self._details_panel.show_task(task)
        self._overlay.show()
        self._overlay.raise_()
        self._details_panel.raise_()

    def _close_details(self) -> None:
        self._overlay.hide()
        self._details_panel.hide()

    def _on_details_deleted(self, task_id: int) -> None:
        self.remove_task(task_id)

    def _on_edit_from_details(self, task: TaskDto) -> None:
        self._close_details()
        dialog = TaskFormDialog(self._context, self._current_user, task, self)
        dialog.exec()
        if dialog.result_task is not None:
            self.upsert_task(dialog.result_task)

    def _on_create(self) -> None:
        dialog = TaskFormDialog(self._context, self._current_user, None, self)
        dialog.exec()
        if dialog.result_task is not None:
            self.upsert_task(dialog.result_task)


def _is_overdue(due_date: datetime) -> bool:
    now = datetime.now(due_date.tzinfo) if due_date.tzinfo else datetime.now()
    return due_date < now


def _format_date(value: datetime | None) -> str:
    if value is None:
        return "—"
    months = [
        "янв", "фев", "мар", "апр", "май", "июн",
        "июл", "авг", "сен", "окт", "ноя", "дек",
    ]
    local = value.astimezone()
    return f"{local.day} {months[local.month - 1]} {local.year}"

"""Боковая панель деталей задачи (TaskDetails.dc.html).

Реализована как обычный дочерний QWidget поверх таблицы задач, а не
отдельное top-level окно: под Wayland (см. CLIENT.md §9) клиентское
приложение не может произвольно позиционировать top-level окна на
экране, а дочерний виджет позиционируется в системе координат родителя
без этого ограничения. `TasksWidget` держит эту панель и полупрозрачную
подложку как последние (верхние) дочерние виджеты и разворачивает их на
всю свою область в `resizeEvent`.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.core.app_context import AppContext
from app.core.exceptions import ApiError
from app.models.dto import RoleCode, TaskDto, TaskStatusCode, UserDto
from app.ui import icons
from app.ui.components import Button, avatar_for_role, meta_label, meta_value, task_status_badge
from app.ui.theme import COLORS, style
from app.utils.errors import humanize_error
from app.utils.labels import TASK_STATUS_LABELS
from app.workers.network_worker import run_async

_CAN_MANAGE_ROLES = frozenset({RoleCode.TEAM_LEAD, RoleCode.ADMIN})


class Overlay(QWidget):
    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        style(self, "background-color: rgba(28, 27, 24, 0.34);")

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().mousePressEvent(event)
        self.clicked.emit()


class TaskDetailsPanel(QWidget):
    edit_requested = Signal(object)  # TaskDto
    task_updated = Signal(object)  # TaskDto
    task_deleted = Signal(int)
    closed = Signal()

    def __init__(self, context: AppContext, current_user: UserDto, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self._current_user = current_user
        self._task: TaskDto | None = None
        self._can_manage = current_user.role.code in _CAN_MANAGE_ROLES
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        style(self, f"background-color: {COLORS['bg_surface']}; border-left: 1px solid {COLORS['border']};")
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(32, 32, 32, 24)
        outer.setSpacing(0)

        header = QHBoxLayout()
        self._id_label = QLabel("")
        self._id_label.setStyleSheet(
            f"font-size: 12px; font-weight: 600; color: {COLORS['text_tertiary']}; letter-spacing: 0.03em;"
        )
        header.addWidget(self._id_label)
        header.addStretch(1)
        close_button = Button(variant="iconPlain", icon_name="close")
        close_button.clicked.connect(self.closed.emit)
        header.addWidget(close_button)
        outer.addLayout(header)
        outer.addSpacing(16)

        self._title_label = QLabel("")
        self._title_label.setWordWrap(True)
        self._title_label.setStyleSheet(
            "font-family: 'Space Grotesk'; font-size: 21px; font-weight: 600; line-height: 1.3;"
        )
        outer.addWidget(self._title_label)
        outer.addSpacing(16)

        status_row = QHBoxLayout()
        status_row.setSpacing(10)
        self._status_badge_holder = QHBoxLayout()
        status_row.addLayout(self._status_badge_holder)
        self._status_button = Button("Изменить статус", variant="ghost", icon_name="chevron_down", height=32)
        self._status_button.clicked.connect(self._show_status_menu)
        status_row.addWidget(self._status_button)
        status_row.addStretch(1)
        outer.addLayout(status_row)
        outer.addSpacing(24)

        meta_frame = QFrame()
        style(meta_frame, f"border-bottom: 1px solid {COLORS['border']}; background: transparent;")
        self._meta_grid = QGridLayout(meta_frame)
        self._meta_grid.setContentsMargins(0, 0, 0, 22)
        self._meta_grid.setHorizontalSpacing(16)
        self._meta_grid.setVerticalSpacing(18)
        outer.addWidget(meta_frame)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 22, 0, 0)
        scroll_layout.addWidget(meta_label("Описание"))
        self._description_label = QLabel("")
        self._description_label.setWordWrap(True)
        style(self._description_label, f"font-size: 14px; line-height: 1.65; color: #454440; margin-top: 8px;")
        scroll_layout.addWidget(self._description_label)
        scroll_layout.addStretch(1)
        scroll.setWidget(scroll_content)
        outer.addWidget(scroll, stretch=1)

        footer = QFrame()
        style(footer, f"border-top: 1px solid {COLORS['border']}; background: transparent;")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(0, 20, 0, 0)
        footer_layout.setSpacing(10)
        self._edit_button = Button("Редактировать", variant="ghost", icon_name="edit", height=40)
        self._edit_button.clicked.connect(self._on_edit)
        footer_layout.addWidget(self._edit_button, stretch=1)
        self._delete_button = Button("Удалить", variant="ghostDanger", icon_name="trash", height=40)
        self._delete_button.clicked.connect(self._on_delete)
        footer_layout.addWidget(self._delete_button)
        outer.addWidget(footer)

    def show_task(self, task: TaskDto) -> None:
        self._task = task
        self._id_label.setText(f"ЗАДАЧА #{task.id}")
        self._title_label.setText(task.title)

        while self._status_badge_holder.count():
            item = self._status_badge_holder.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._status_badge_holder.addWidget(task_status_badge(task.status.code))

        while self._meta_grid.count():
            item = self._meta_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        assignee_row = QHBoxLayout()
        assignee_row.setSpacing(6)
        assignee_row.addWidget(avatar_for_role(task.assignee.login, None, size=18))
        assignee_row.addWidget(meta_value(task.assignee.login))
        assignee_row.addStretch(1)
        assignee_widget = QWidget()
        assignee_widget.setLayout(assignee_row)

        self._add_meta(0, 0, "Постановщик", meta_value(task.creator.login))
        self._add_meta(0, 1, "Исполнитель", assignee_widget)
        self._add_meta(1, 0, "Команда", meta_value(task.team.name if task.team else "—"))
        self._add_meta(1, 1, "Срок", meta_value(_format_dt(task.due_date)))
        self._add_meta(2, 0, "Создана", meta_value(_format_dt(task.created_at)))
        self._add_meta(2, 1, "Завершена", meta_value(_format_dt(task.completed_at)))

        self._description_label.setText(task.description or "Без описания.")

        can_delete = self._can_manage
        self._delete_button.setVisible(can_delete)

        self.show()
        self.raise_()

    def _add_meta(self, row: int, col: int, label: str, value_widget: QWidget) -> None:
        box = QVBoxLayout()
        box.setSpacing(4)
        box.addWidget(meta_label(label))
        box.addWidget(value_widget)
        self._meta_grid.addLayout(box, row, col)

    def _show_status_menu(self) -> None:
        if self._task is None:
            return
        menu = QMenu(self)
        for status_code in TaskStatusCode:
            action = menu.addAction(TASK_STATUS_LABELS[status_code])
            action.triggered.connect(lambda _checked=False, code=status_code: self._change_status(code))
        menu.exec(self._status_button.mapToGlobal(self._status_button.rect().bottomLeft()))

    def _change_status(self, status_code: TaskStatusCode) -> None:
        if self._task is None:
            return
        self._status_button.setEnabled(False)
        run_async(
            self._context.thread_pool,
            lambda: self._context.tasks_api.update_task(self._task.id, status_code=status_code),
            self._on_status_changed,
            self._on_action_failed,
        )

    def _on_status_changed(self, result: object) -> None:
        self._status_button.setEnabled(True)
        if isinstance(result, TaskDto):
            self.show_task(result)
            self.task_updated.emit(result)

    def _on_edit(self) -> None:
        if self._task is not None:
            self.edit_requested.emit(self._task)

    def _on_delete(self) -> None:
        if self._task is None:
            return
        confirm = QMessageBox.question(
            self,
            "Удаление задачи",
            f'Удалить задачу "{self._task.title}"?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        task_id = self._task.id
        self._delete_button.setEnabled(False)
        run_async(
            self._context.thread_pool,
            lambda: self._context.tasks_api.delete_task(task_id),
            lambda _result: self._on_deleted(task_id),
            self._on_action_failed,
        )

    def _on_deleted(self, task_id: int) -> None:
        self._delete_button.setEnabled(True)
        self.task_deleted.emit(task_id)
        self.closed.emit()

    def _on_action_failed(self, exc: Exception) -> None:
        self._status_button.setEnabled(True)
        self._delete_button.setEnabled(True)
        message = (
            "Задача не найдена — возможно, её уже удалили."
            if isinstance(exc, ApiError) and exc.status_code == 404
            else humanize_error(exc)
        )
        QMessageBox.warning(self, "Не удалось выполнить действие", message)


def _format_dt(value: datetime | None) -> str:
    if value is None:
        return "—"
    return value.astimezone().strftime("%d.%m.%Y %H:%M")

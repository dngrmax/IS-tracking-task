"""Модальное окно создания/редактирования задачи (TaskForm.dc.html).

Показывает только то, что позволяет роль пользователя: WORKER видит все
поля заблокированными, кроме статуса. Это исключительно удобство
интерфейса (см. SERVER.md/CLIENT.md — "клиент может скрывать недоступные
кнопки, но это не считается защитой") — реальная проверка прав всегда на
сервере, и любая попытка обойти ограничение просто вернёт 403 от API.
Кнопка удаления по дизайну живёт в TaskDetailsDialog, а не здесь.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QTextEdit,
    QVBoxLayout,
)

from app.core.app_context import AppContext
from app.core.exceptions import ApiError
from app.models.dto import RoleCode, TaskDto, TaskStatusCode, UserBriefDto, UserDto
from app.models.requests import TaskCreateRequest
from app.ui import icons
from app.ui.components import Button, heading, label_role
from app.ui.theme import COLORS, style
from app.utils.errors import humanize_error
from app.utils.labels import TASK_STATUS_LABELS
from app.utils.qt_helpers import combo_enum_data
from app.utils.user_filters import is_pickable_user
from app.workers.network_worker import run_async

_EDITOR_ROLES = frozenset({RoleCode.TEAM_LEAD, RoleCode.ADMIN})
_FIELD_HEIGHT = 42


class TaskFormDialog(QDialog):
    """Возвращает результат через `result_task` после exec()."""

    def __init__(self, context: AppContext, current_user: UserDto, task: TaskDto | None, parent=None) -> None:
        super().__init__(parent)
        self._context = context
        self._current_user = current_user
        self._task = task
        self._is_create = task is None
        self._can_edit_fields = current_user.role.code in _EDITOR_ROLES

        self.result_task: TaskDto | None = None

        self.setWindowTitle("Новая задача" if self._is_create else f"Задача №{task.id}")
        self.setFixedWidth(560)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        style(self, f"background-color: {COLORS['bg_surface']}; border-radius: 16px;")
        self._build_ui()
        if self._can_edit_fields:
            self._load_assignable_users()
            self._load_team_options()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 32, 32, 32)
        layout.setSpacing(0)

        header = QHBoxLayout()
        header.addWidget(heading("Новая задача" if self._is_create else "Редактирование задачи", "h2"))
        header.addStretch(1)
        close_button = Button(variant="iconPlain", icon_name="close")
        close_button.clicked.connect(self.reject)
        header.addWidget(close_button)
        layout.addLayout(header)
        layout.addSpacing(22)

        layout.addWidget(label_role("Название задачи"))
        layout.addSpacing(6)
        self._title_edit = self._line_edit(self._task.title if self._task else "", "Например: Подготовить отчёт по продажам")
        self._title_edit.setEnabled(self._can_edit_fields)
        layout.addWidget(self._title_edit)
        layout.addSpacing(16)

        layout.addWidget(label_role("Описание"))
        layout.addSpacing(6)
        self._description_edit = QTextEdit(self._task.description or "" if self._task else "")
        self._description_edit.setPlaceholderText("Кратко опишите, что нужно сделать")
        self._description_edit.setFixedHeight(88)
        self._description_edit.setEnabled(self._can_edit_fields)
        layout.addWidget(self._description_edit)
        layout.addSpacing(16)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)

        grid.addWidget(label_role("Исполнитель"), 0, 0)
        grid.addWidget(label_role("Команда"), 0, 1)
        self._assignee_combo = QComboBox()
        self._assignee_combo.setFixedHeight(_FIELD_HEIGHT)
        self._assignee_combo.setEnabled(self._can_edit_fields)
        self._assignee_combo.addItem("Загрузка сотрудников...", None)
        self._team_combo = QComboBox()
        self._team_combo.setFixedHeight(_FIELD_HEIGHT)
        self._team_combo.setEnabled(self._can_edit_fields)
        if self._can_edit_fields:
            self._team_combo.addItem("Загрузка команд...", None)
        else:
            current_team = self._task.team if self._task else None
            self._team_combo.addItem(current_team.name if current_team else "Без команды", None)
        grid.addWidget(self._assignee_combo, 1, 0)
        grid.addWidget(self._team_combo, 1, 1)
        layout.addLayout(grid)
        layout.addSpacing(16)

        due_grid = QGridLayout()
        due_grid.setHorizontalSpacing(16)
        due_grid.setVerticalSpacing(6)
        due_grid.addWidget(label_role("Срок выполнения"), 0, 0)

        due_row = QHBoxLayout()
        due_row.setSpacing(8)
        self._due_checkbox = QCheckBox()
        self._due_checkbox.setToolTip("Указать срок выполнения")
        self._due_checkbox.setEnabled(self._can_edit_fields)
        self._due_edit = QDateTimeEdit(QDateTime.currentDateTime().addDays(1))
        self._due_edit.setCalendarPopup(True)
        self._due_edit.setDisplayFormat("dd.MM.yyyy HH:mm")
        self._due_edit.setFixedHeight(_FIELD_HEIGHT)
        self._due_edit.setEnabled(False)
        self._due_checkbox.toggled.connect(lambda checked: self._due_edit.setEnabled(checked and self._can_edit_fields))
        if self._task and self._task.due_date:
            self._due_checkbox.setChecked(True)
            self._due_edit.setDateTime(QDateTime(self._task.due_date))
            self._due_edit.setEnabled(self._can_edit_fields)
        self._due_checkbox.setEnabled(self._can_edit_fields)
        due_row.addWidget(self._due_checkbox)
        due_row.addWidget(self._due_edit, stretch=1)
        due_row_widget = QVBoxLayout()
        due_row_widget.addLayout(due_row)
        due_grid.addLayout(due_row_widget, 1, 0)

        if not self._is_create:
            due_grid.addWidget(label_role("Статус"), 0, 1)
            self._status_combo = QComboBox()
            self._status_combo.setFixedHeight(_FIELD_HEIGHT)
            for status_code in TaskStatusCode:
                self._status_combo.addItem(TASK_STATUS_LABELS[status_code], status_code)
            if self._task:
                index = self._status_combo.findData(self._task.status.code)
                if index >= 0:
                    self._status_combo.setCurrentIndex(index)
            due_grid.addWidget(self._status_combo, 1, 1)
        else:
            self._status_combo = None
            due_grid.addWidget(label_role("Статус"), 0, 1)
            placeholder = QLabel("Новая")
            placeholder.setFixedHeight(_FIELD_HEIGHT)
            placeholder.setStyleSheet(
                f"background-color: {COLORS['bg_surface_alt']}; border: 1px solid {COLORS['border_input']}; "
                f"border-radius: 8px; padding: 0 14px; color: {COLORS['text_tertiary']};"
            )
            due_grid.addWidget(placeholder, 1, 1)

        layout.addLayout(due_grid)
        layout.addSpacing(10)

        if not self._is_create and self._task:
            meta = QLabel(
                f"Создатель: {self._task.creator.login} ({self._task.creator.email}) · "
                f"Создана: {_format_dt(self._task.created_at)} · "
                f"Завершена: {_format_dt(self._task.completed_at) if self._task.completed_at else '—'}"
            )
            meta.setWordWrap(True)
            style(meta, f"font-size: 11.5px; color: {COLORS['text_tertiary']}; margin-top: 4px;")
            layout.addWidget(meta)
            layout.addSpacing(10)

        self._error_box = QLabel("")
        self._error_box.setWordWrap(True)
        style(self._error_box, f"color: {COLORS['danger']}; font-size: 12.5px;")
        self._error_box.hide()
        layout.addWidget(self._error_box)
        layout.addSpacing(16)

        buttons_row = QHBoxLayout()
        buttons_row.addStretch(1)
        cancel_button = Button("Отмена", variant="ghost", height=40)
        cancel_button.clicked.connect(self.reject)
        self._save_button = Button(
            "Создать задачу" if self._is_create else "Сохранить", variant="primary", height=40
        )
        self._save_button.clicked.connect(self._on_save)
        buttons_row.addWidget(cancel_button)
        buttons_row.addWidget(self._save_button)
        layout.addLayout(buttons_row)

    def _line_edit(self, text: str, placeholder: str) -> QLineEdit:
        edit = QLineEdit(text)
        edit.setPlaceholderText(placeholder)
        edit.setFixedHeight(_FIELD_HEIGHT)
        return edit

    def _load_assignable_users(self) -> None:
        """ADMIN выбирает исполнителя из всех пользователей (GET /users).

        TEAM_LEAD не имеет доступа к GET /users (только ADMIN) — вместо
        этого подтягивает свои команды через GET /teams (сервер сам
        отдаёт только команды, которыми руководит текущий пользователь) и
        объединяет их участников в один список кандидатов.
        """
        if self._current_user.role.code == RoleCode.ADMIN:
            run_async(
                self._context.thread_pool,
                self._context.users_api.list_users,
                self._on_users_loaded,
                self._on_users_load_failed,
            )
        else:
            run_async(
                self._context.thread_pool,
                self._context.teams_api.list_teams,
                self._on_teams_loaded,
                self._on_users_load_failed,
            )

    def _on_teams_loaded(self, result: object) -> None:
        teams = result if isinstance(result, list) else []
        members_by_id: dict[int, UserBriefDto] = {}
        for team in teams:
            for member in team.members:
                if is_pickable_user(member.is_active, member.status):
                    members_by_id[member.id] = member
        self._populate_assignee_combo(list(members_by_id.values()))

    def _on_users_loaded(self, result: object) -> None:
        users = result if isinstance(result, list) else []
        self._populate_assignee_combo(
            [user for user in users if is_pickable_user(user.is_active, user.status)]
        )

    def _populate_assignee_combo(self, users: list[UserDto] | list[UserBriefDto]) -> None:
        self._assignee_combo.clear()
        for user in users:
            self._assignee_combo.addItem(f"{user.login} ({user.email})", user.id)
        current_assignee_id = self._task.assignee.id if self._task else None
        if current_assignee_id is not None:
            index = self._assignee_combo.findData(current_assignee_id)
            if index >= 0:
                self._assignee_combo.setCurrentIndex(index)
            else:
                self._assignee_combo.addItem(
                    f"{self._task.assignee.login} ({self._task.assignee.email})", current_assignee_id
                )
                self._assignee_combo.setCurrentIndex(self._assignee_combo.count() - 1)

    def _on_users_load_failed(self, exc: Exception) -> None:
        self._assignee_combo.clear()
        self._assignee_combo.addItem("Не удалось загрузить список сотрудников", None)
        self._show_error(humanize_error(exc))

    def _load_team_options(self) -> None:
        run_async(
            self._context.thread_pool,
            self._context.teams_api.list_teams,
            self._on_team_options_loaded,
            self._on_team_options_load_failed,
        )

    def _on_team_options_loaded(self, result: object) -> None:
        teams = result if isinstance(result, list) else []
        self._team_combo.clear()
        self._team_combo.addItem("Без команды", None)
        for team in teams:
            self._team_combo.addItem(team.name, team.id)
        current_team_id = self._task.team.id if self._task and self._task.team else None
        if current_team_id is not None:
            index = self._team_combo.findData(current_team_id)
            if index >= 0:
                self._team_combo.setCurrentIndex(index)
            else:
                self._team_combo.addItem(self._task.team.name, current_team_id)
                self._team_combo.setCurrentIndex(self._team_combo.count() - 1)

    def _on_team_options_load_failed(self, exc: Exception) -> None:
        self._team_combo.clear()
        self._team_combo.addItem("Не удалось загрузить список команд", None)
        self._show_error(humanize_error(exc))

    def _on_save(self) -> None:
        self._set_busy(True)
        if self._is_create:
            self._submit_create()
        else:
            self._submit_update()

    def _submit_create(self) -> None:
        title = self._title_edit.text().strip()
        assignee_id = self._assignee_combo.currentData()
        if not title:
            self._set_busy(False)
            self._show_error("Введите название задачи.")
            return
        if assignee_id is None:
            self._set_busy(False)
            self._show_error("Выберите исполнителя.")
            return

        team_id = self._team_combo.currentData()
        request = TaskCreateRequest(
            title=title,
            assignee_id=int(assignee_id),
            description=self._description_edit.toPlainText().strip() or None,
            due_date=self._selected_due_date(),
            team_id=int(team_id) if team_id is not None else None,
        )
        run_async(
            self._context.thread_pool,
            lambda: self._context.tasks_api.create_task(request),
            self._on_save_success,
            self._on_save_failed,
        )

    def _submit_update(self) -> None:
        assert self._task is not None
        status_code = combo_enum_data(self._status_combo, TaskStatusCode)
        assert status_code is not None  # в комбобоксе всегда выбран один из статусов

        kwargs: dict[str, object] = {"status_code": status_code}
        if self._can_edit_fields:
            kwargs["title"] = self._title_edit.text().strip()
            kwargs["description"] = self._description_edit.toPlainText().strip() or None
            assignee_id = self._assignee_combo.currentData()
            if assignee_id is not None:
                kwargs["assignee_id"] = int(assignee_id)
            kwargs["due_date"] = self._selected_due_date()
            team_id = self._team_combo.currentData()
            kwargs["team_id"] = int(team_id) if team_id is not None else None

        run_async(
            self._context.thread_pool,
            lambda: self._context.tasks_api.update_task(self._task.id, **kwargs),
            self._on_save_success,
            self._on_save_failed,
        )

    def _selected_due_date(self) -> datetime | None:
        if not self._due_checkbox.isChecked():
            return None
        return self._due_edit.dateTime().toPython()

    def _on_save_success(self, result: object) -> None:
        self._set_busy(False)
        if isinstance(result, TaskDto):
            self.result_task = result
        self.accept()

    def _on_save_failed(self, exc: Exception) -> None:
        self._set_busy(False)
        self._show_error(_task_error_message(exc))

    def _set_busy(self, busy: bool) -> None:
        self._save_button.setEnabled(not busy)

    def _show_error(self, message: str) -> None:
        self._error_box.setText(message)
        self._error_box.show()


def _task_error_message(exc: Exception) -> str:
    if isinstance(exc, ApiError) and exc.status_code == 404:
        return "Задача не найдена — возможно, её уже удалили."
    return humanize_error(exc)


def _format_dt(value: datetime | None) -> str:
    if value is None:
        return "—"
    return value.astimezone().strftime("%d.%m.%Y %H:%M")

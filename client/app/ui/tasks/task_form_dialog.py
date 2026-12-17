"""Диалог создания/редактирования задачи.

Показывает только то, что позволяют права на задачу: ADMIN и TEAM_LEAD,
управляющий задачей (её команда — одна из его команд, либо он её создал),
редактируют все поля; исполнитель — только статус и описание. Это
исключительно удобство интерфейса (см. SERVER.md/CLIENT.md — "клиент может
скрывать недоступные кнопки, но это не считается защитой") — реальная
проверка прав всегда на сервере, и любая попытка обойти ограничение просто
вернёт 403 от API.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QDateTime
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from app.core.app_context import AppContext
from app.core.exceptions import ApiError
from app.models.dto import RoleCode, TaskDto, TaskStatusCode, UserBriefDto, UserDto
from app.models.requests import TaskCreateRequest
from app.utils.errors import humanize_error
from app.utils.labels import TASK_STATUS_LABELS
from app.utils.qt_helpers import combo_enum_data
from app.utils.user_filters import is_pickable_user
from app.workers.network_worker import run_async

# Рекомендуемый порядок смены статуса — чисто UX-подсказка: сервер теперь
# разрешает любой переход, но клиент предупреждает, если выбранный переход
# ему не соответствует (см. _confirm_status_transition).
_RECOMMENDED_TRANSITIONS: dict[TaskStatusCode, frozenset[TaskStatusCode]] = {
    TaskStatusCode.NEW: frozenset({TaskStatusCode.IN_PROGRESS}),
    TaskStatusCode.IN_PROGRESS: frozenset({TaskStatusCode.DONE}),
}


class TaskFormDialog(QDialog):
    """Возвращает результат через `result_task`/`deleted_task_id` после exec()."""

    def __init__(
        self,
        context: AppContext,
        current_user: UserDto,
        task: TaskDto | None,
        led_team_ids: frozenset[int] = frozenset(),
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._context = context
        self._current_user = current_user
        self._task = task
        self._is_create = task is None
        self._can_edit_fields = _can_manage_task(current_user, task, led_team_ids)
        self._can_edit_description = self._can_edit_fields or not self._is_create
        self._can_delete = (not self._is_create) and self._can_edit_fields

        self.result_task: TaskDto | None = None
        self.deleted_task_id: int | None = None

        # Кандидаты в исполнители и состав команд: когда выбрана команда,
        # список исполнителей сужается до её участников (сервер всё равно
        # проверяет, что исполнитель состоит в команде задачи).
        self._candidates: list[UserDto] | list[UserBriefDto] | None = None
        self._teams_loaded = False
        self._team_member_ids: dict[int, set[int]] = {}

        self.setWindowTitle("Новая задача" if self._is_create else f"Задача №{task.id}")
        self.setMinimumWidth(420)
        self._build_ui()
        if self._can_edit_fields:
            self._load_assignable_users()
            self._load_team_options()

    def _build_ui(self) -> None:
        self._title_edit = QLineEdit(self._task.title if self._task else "")
        self._title_edit.setEnabled(self._can_edit_fields)

        self._description_edit = QTextEdit(self._task.description or "" if self._task else "")
        self._description_edit.setReadOnly(not self._can_edit_description)
        self._description_edit.setFixedHeight(90)

        self._assignee_combo = QComboBox()
        self._assignee_combo.setEnabled(self._can_edit_fields)
        if not self._can_edit_fields and self._task:
            assignee = self._task.assignee
            self._assignee_combo.addItem(f"{assignee.login} ({assignee.email})", assignee.id)
        else:
            self._assignee_combo.addItem("Загрузка сотрудников...", None)

        self._team_combo = QComboBox()
        self._team_combo.setEnabled(self._can_edit_fields)
        if self._can_edit_fields:
            self._team_combo.addItem("Загрузка команд...", None)
        else:
            current_team = self._task.team if self._task else None
            self._team_combo.addItem(current_team.name if current_team else "Без команды", None)

        self._due_checkbox = QCheckBox("Указать срок выполнения")
        self._due_checkbox.setEnabled(self._can_edit_fields)
        self._due_edit = QDateTimeEdit(QDateTime.currentDateTime().addDays(1))
        self._due_edit.setCalendarPopup(True)
        self._due_edit.setEnabled(False)
        self._due_checkbox.toggled.connect(self._due_edit.setEnabled)
        if self._task and self._task.due_date:
            self._due_checkbox.setChecked(True)
            self._due_edit.setDateTime(QDateTime(self._task.due_date.astimezone()))
        self._due_edit.setEnabled(self._can_edit_fields and self._due_checkbox.isChecked())
        self._initial_due = self._selected_due_date()

        self._status_combo = QComboBox()
        for status_code in TaskStatusCode:
            self._status_combo.addItem(TASK_STATUS_LABELS[status_code], status_code)
        if self._task:
            index = self._status_combo.findData(self._task.status.code)
            if index >= 0:
                self._status_combo.setCurrentIndex(index)

        form = QFormLayout()
        form.addRow("Название:", self._title_edit)
        form.addRow("Описание:", self._description_edit)
        form.addRow("Исполнитель:", self._assignee_combo)
        form.addRow("Команда:", self._team_combo)
        form.addRow("", self._due_checkbox)
        form.addRow("Срок:", self._due_edit)
        if not self._is_create:
            form.addRow("Статус:", self._status_combo)
            form.addRow("Создатель:", QLabel(f"{self._task.creator.login} ({self._task.creator.email})"))
            form.addRow("Создана:", QLabel(_format_dt(self._task.created_at)))
            form.addRow(
                "Завершена:",
                QLabel(_format_dt(self._task.completed_at) if self._task.completed_at else "—"),
            )

        self._error_label = QLabel("")
        self._error_label.setObjectName("errorLabel")
        self._error_label.setWordWrap(True)
        self._error_label.hide()

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        self._save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        self._save_button.setProperty("cta", True)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self._error_label)

        if self._can_delete:
            self._delete_button = QPushButton("Удалить задачу")
            self._delete_button.setProperty("danger", True)
            self._delete_button.clicked.connect(self._on_delete)
            layout.addWidget(self._delete_button)

        layout.addWidget(buttons)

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
        self._candidates = list(members_by_id.values())
        self._refresh_assignee_combo()

    def _on_users_loaded(self, result: object) -> None:
        users = result if isinstance(result, list) else []
        self._candidates = [user for user in users if is_pickable_user(user.is_active, user.status)]
        self._refresh_assignee_combo()

    def _refresh_assignee_combo(self) -> None:
        if self._candidates is None:
            return
        team_id = self._team_combo.currentData()
        allowed_ids = self._team_member_ids.get(team_id) if team_id is not None else None
        users = [u for u in self._candidates if allowed_ids is None or u.id in allowed_ids]
        self._populate_assignee_combo(users, self._assignee_combo.currentData())

    def _populate_assignee_combo(
        self, users: list[UserDto] | list[UserBriefDto], selected_id: int | None
    ) -> None:
        self._assignee_combo.clear()
        for user in users:
            self._assignee_combo.addItem(f"{user.login} ({user.email})", user.id)
        preferred_id = selected_id
        if preferred_id is None and self._task is not None:
            preferred_id = self._task.assignee.id
        index = self._assignee_combo.findData(preferred_id) if preferred_id is not None else -1
        if index >= 0:
            self._assignee_combo.setCurrentIndex(index)
        elif self._task is not None and preferred_id == self._task.assignee.id:
            # Текущий исполнитель может не входить в список (деактивирован и т.п.) —
            # оставляем его выбранным, чтобы не переназначить задачу незаметно.
            self._assignee_combo.addItem(
                f"{self._task.assignee.login} ({self._task.assignee.email})", preferred_id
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
        self._team_member_ids = {team.id: {member.id for member in team.members} for team in teams}
        self._team_combo.blockSignals(True)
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
        self._team_combo.blockSignals(False)
        self._teams_loaded = True
        self._team_combo.currentIndexChanged.connect(lambda _i: self._refresh_assignee_combo())
        self._refresh_assignee_combo()

    def _on_team_options_load_failed(self, exc: Exception) -> None:
        self._team_combo.clear()
        self._team_combo.addItem("Не удалось загрузить список команд", None)
        self._show_error(humanize_error(exc))

    def _on_save(self) -> None:
        if not self._is_create and not self._confirm_status_transition():
            return
        self._set_busy(True)
        if self._is_create:
            self._submit_create()
        else:
            self._submit_update()

    def _confirm_status_transition(self) -> bool:
        assert self._task is not None
        new_status = combo_enum_data(self._status_combo, TaskStatusCode)
        current_status = self._task.status.code
        if new_status is None or new_status == current_status:
            return True
        recommended = _RECOMMENDED_TRANSITIONS.get(current_status)
        if recommended is None or new_status in recommended:
            return True
        answer = QMessageBox.warning(
            self,
            "Нестандартный переход статуса",
            f'Переход «{TASK_STATUS_LABELS[current_status]}» → «{TASK_STATUS_LABELS[new_status]}» '
            "не соответствует рекомендуемому порядку выполнения задачи.\n\nВсё равно сохранить?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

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
        if self._can_edit_description:
            kwargs["description"] = self._description_edit.toPlainText().strip() or None
        if self._can_edit_fields:
            title = self._title_edit.text().strip()
            if not title:
                self._set_busy(False)
                self._show_error("Введите название задачи.")
                return
            kwargs["title"] = title
            assignee_id = self._assignee_combo.currentData()
            if assignee_id is not None:
                kwargs["assignee_id"] = int(assignee_id)
            due_date = self._selected_due_date()
            if due_date != self._initial_due:
                kwargs["due_date"] = due_date
            # Пока список загружается или недоступен, None не означает «Без команды».
            if self._teams_loaded:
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
        # toPython() даёт время без часового пояса — привязываем к местному,
        # чтобы сервер получил ISO 8601 со смещением.
        return self._due_edit.dateTime().toPython().astimezone()

    def _on_save_success(self, result: object) -> None:
        self._set_busy(False)
        if isinstance(result, TaskDto):
            self.result_task = result
        self.accept()

    def _on_save_failed(self, exc: Exception) -> None:
        self._set_busy(False)
        self._show_error(_task_error_message(exc))

    def _on_delete(self) -> None:
        assert self._task is not None
        confirm = QMessageBox.question(
            self,
            "Удаление задачи",
            f'Удалить задачу "{self._task.title}"?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return

        task_id = self._task.id
        self._set_busy(True)
        run_async(
            self._context.thread_pool,
            lambda: self._context.tasks_api.delete_task(task_id),
            lambda _result: self._on_delete_success(task_id),
            self._on_save_failed,
        )

    def _on_delete_success(self, task_id: int) -> None:
        self._set_busy(False)
        self.deleted_task_id = task_id
        self.accept()

    def _set_busy(self, busy: bool) -> None:
        self._save_button.setEnabled(not busy)
        if self._can_delete:
            self._delete_button.setEnabled(not busy)

    def _show_error(self, message: str) -> None:
        self._error_label.setText(message)
        self._error_label.show()


def _can_manage_task(user: UserDto, task: TaskDto | None, led_team_ids: frozenset[int]) -> bool:
    """Повторяет правило сервера (TaskService._is_manager) — только для UI."""
    if user.role.code == RoleCode.ADMIN:
        return True
    if user.role.code != RoleCode.TEAM_LEAD:
        return False
    if task is None or task.creator.id == user.id:
        return True
    return task.team is not None and task.team.id in led_team_ids


def _task_error_message(exc: Exception) -> str:
    if isinstance(exc, ApiError) and exc.status_code == 404:
        return "Задача не найдена — возможно, её уже удалили."
    return humanize_error(exc)


def _format_dt(value: datetime | None) -> str:
    if value is None:
        return "—"
    return value.astimezone().strftime("%d.%m.%Y %H:%M")

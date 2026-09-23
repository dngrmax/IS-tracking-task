"""Диалог создания/редактирования команды (доступен только ADMIN).

Тимлидом команды может быть только пользователь с ролью TEAM_LEAD —
список кандидатов подгружается из GET /users и фильтруется по роли на
клиенте только для удобства выбора; финальную проверку всё равно
выполняет сервер.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout

from app.core.app_context import AppContext
from app.models.dto import RoleCode, TeamDto
from app.models.requests import TeamCreateRequest
from app.ui.components import Button, heading, label_role
from app.ui.theme import COLORS, style
from app.utils.errors import humanize_error
from app.utils.labels import ROLE_LABELS
from app.utils.user_filters import is_pickable_user
from app.workers.network_worker import run_async

_FIELD_HEIGHT = 42


class TeamFormDialog(QDialog):
    def __init__(self, context: AppContext, team: TeamDto | None, parent=None) -> None:
        super().__init__(parent)
        self._context = context
        self._team = team
        self._is_create = team is None
        self.result_team: TeamDto | None = None

        self.setWindowTitle("Новая команда" if self._is_create else f"Команда «{team.name}»")
        self.setFixedWidth(420)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        style(self, f"background-color: {COLORS['bg_surface']}; border-radius: 16px;")
        self._build_ui()
        self._load_team_leads()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 32, 32, 32)
        layout.setSpacing(0)

        header = QHBoxLayout()
        header.addWidget(heading("Новая команда" if self._is_create else "Редактирование команды", "h2"))
        header.addStretch(1)
        close_button = Button(variant="iconPlain", icon_name="close")
        close_button.clicked.connect(self.reject)
        header.addWidget(close_button)
        layout.addLayout(header)
        layout.addSpacing(22)

        layout.addWidget(label_role("Название"))
        layout.addSpacing(6)
        self._name_edit = QLineEdit(self._team.name if self._team else "")
        self._name_edit.setPlaceholderText("Например: Отдел продаж")
        self._name_edit.setFixedHeight(_FIELD_HEIGHT)
        layout.addWidget(self._name_edit)
        layout.addSpacing(16)

        layout.addWidget(label_role("Тимлид"))
        layout.addSpacing(6)
        self._lead_combo = QComboBox()
        self._lead_combo.setFixedHeight(_FIELD_HEIGHT)
        self._lead_combo.addItem("Загрузка тимлидов...", None)
        layout.addWidget(self._lead_combo)
        layout.addSpacing(16)

        self._error_label = QLabel("")
        self._error_label.setWordWrap(True)
        style(self._error_label, f"color: {COLORS['danger']}; font-size: 12.5px;")
        self._error_label.hide()
        layout.addWidget(self._error_label)
        layout.addSpacing(10)

        buttons_row = QHBoxLayout()
        buttons_row.addStretch(1)
        cancel_button = Button("Отмена", variant="ghost", height=40)
        cancel_button.clicked.connect(self.reject)
        self._save_button = Button("Создать" if self._is_create else "Сохранить", variant="primary", height=40)
        self._save_button.clicked.connect(self._on_save)
        buttons_row.addWidget(cancel_button)
        buttons_row.addWidget(self._save_button)
        layout.addLayout(buttons_row)

    def _load_team_leads(self) -> None:
        run_async(
            self._context.thread_pool,
            lambda: self._context.users_api.list_users(),
            self._on_users_loaded,
            self._on_users_load_failed,
        )

    def _on_users_loaded(self, result: object) -> None:
        users = result if isinstance(result, list) else []
        team_leads = [
            u for u in users if u.role.code == RoleCode.TEAM_LEAD and is_pickable_user(u.is_active, u.status)
        ]
        self._lead_combo.clear()
        if not team_leads:
            self._lead_combo.addItem(f"Нет пользователей с ролью «{ROLE_LABELS[RoleCode.TEAM_LEAD]}»", None)
            return
        for user in team_leads:
            self._lead_combo.addItem(f"{user.login} ({user.email})", user.id)
        if self._team is not None:
            index = self._lead_combo.findData(self._team.team_lead.id)
            if index >= 0:
                self._lead_combo.setCurrentIndex(index)

    def _on_users_load_failed(self, exc: Exception) -> None:
        self._lead_combo.clear()
        self._lead_combo.addItem("Не удалось загрузить список тимлидов", None)
        self._show_error(humanize_error(exc))

    def _on_save(self) -> None:
        name = self._name_edit.text().strip()
        lead_id = self._lead_combo.currentData()
        if not name:
            self._show_error("Введите название команды.")
            return
        if lead_id is None:
            self._show_error("Выберите тимлида.")
            return

        self._set_busy(True)
        if self._is_create:
            request = TeamCreateRequest(name=name, team_lead_id=int(lead_id))
            run_async(
                self._context.thread_pool,
                lambda: self._context.teams_api.create_team(request),
                self._on_save_success,
                self._on_save_failed,
            )
        else:
            team_id = self._team.id
            new_lead_id = int(lead_id)
            run_async(
                self._context.thread_pool,
                lambda: self._context.teams_api.update_team(team_id, name=name, team_lead_id=new_lead_id),
                self._on_save_success,
                self._on_save_failed,
            )

    def _on_save_success(self, result: object) -> None:
        self._set_busy(False)
        if isinstance(result, TeamDto):
            self.result_team = result
        self.accept()

    def _on_save_failed(self, exc: Exception) -> None:
        self._set_busy(False)
        self._show_error(humanize_error(exc))

    def _set_busy(self, busy: bool) -> None:
        self._save_button.setEnabled(not busy)

    def _show_error(self, message: str) -> None:
        self._error_label.setText(message)
        self._error_label.show()

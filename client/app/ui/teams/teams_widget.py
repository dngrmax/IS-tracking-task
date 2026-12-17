"""Экран управления командами (доступен только ADMIN).

Слева — список команд, справа — состав выбранной команды. Все операции
(создание команды, назначение/смена тимлида, добавление/удаление
участников) сервер разрешает только ADMIN — клиент лишь вызывает
соответствующий endpoint /teams и показывает ответ/ошибку.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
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
from app.models.dto import TeamDto
from app.ui.teams.team_form_dialog import TeamFormDialog
from app.utils.errors import humanize_error
from app.utils.qt_helpers import SortableTableItem, sorting_paused
from app.utils.user_filters import is_pickable_user
from app.workers.network_worker import run_async

_TEAM_COLUMNS = ["ID", "Название", "Тимлид"]
_MEMBER_COLUMNS = ["ID", "Логин", "Email"]
_TEAM_ID_ROLE = Qt.ItemDataRole.UserRole
_MEMBER_ID_ROLE = Qt.ItemDataRole.UserRole


class TeamsWidget(QWidget):
    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self._teams: dict[int, TeamDto] = {}
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        self._create_button = QPushButton("Создать команду")
        self._create_button.setProperty("cta", True)
        self._create_button.clicked.connect(self._on_create_team)
        self._edit_button = QPushButton("Переименовать / сменить тимлида")
        self._edit_button.clicked.connect(self._on_edit_team)
        self._delete_button = QPushButton("Удалить команду")
        self._delete_button.setProperty("danger", True)
        self._delete_button.clicked.connect(self._on_delete_team)
        self._refresh_button = QPushButton("Обновить")
        self._refresh_button.clicked.connect(self.refresh)

        teams_toolbar = QHBoxLayout()
        for button in (self._create_button, self._edit_button, self._delete_button, self._refresh_button):
            teams_toolbar.addWidget(button)
        teams_toolbar.addStretch()

        self._teams_table = QTableWidget(0, len(_TEAM_COLUMNS))
        self._teams_table.setHorizontalHeaderLabels(_TEAM_COLUMNS)
        self._teams_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._teams_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._teams_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._teams_table.verticalHeader().setVisible(False)
        teams_header = self._teams_table.horizontalHeader()
        teams_header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        teams_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._teams_table.setSortingEnabled(True)
        self._teams_table.itemSelectionChanged.connect(self._on_team_selected)

        left = QVBoxLayout()
        left.addLayout(teams_toolbar)
        left.addWidget(self._teams_table)

        self._members_label = QLabel("Выберите команду слева")
        self._add_member_button = QPushButton("Добавить участника")
        self._add_member_button.clicked.connect(self._on_add_member)
        self._remove_member_button = QPushButton("Удалить участника")
        self._remove_member_button.clicked.connect(self._on_remove_member)

        members_toolbar = QHBoxLayout()
        members_toolbar.addWidget(self._add_member_button)
        members_toolbar.addWidget(self._remove_member_button)
        members_toolbar.addStretch()

        self._members_table = QTableWidget(0, len(_MEMBER_COLUMNS))
        self._members_table.setHorizontalHeaderLabels(_MEMBER_COLUMNS)
        self._members_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._members_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._members_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._members_table.verticalHeader().setVisible(False)
        members_header = self._members_table.horizontalHeader()
        members_header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        members_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        # До первого щелчка по заголовку сохраняем порядок вставки.
        members_header.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self._members_table.setSortingEnabled(True)
        self._members_table.itemSelectionChanged.connect(self._update_action_buttons)

        right = QVBoxLayout()
        right.addWidget(self._members_label)
        right.addLayout(members_toolbar)
        right.addWidget(self._members_table)

        layout = QHBoxLayout(self)
        layout.addLayout(left, stretch=1)
        layout.addLayout(right, stretch=1)
        self._update_action_buttons()

    def refresh(self) -> None:
        run_async(
            self._context.thread_pool,
            self._context.teams_api.list_teams,
            self._on_loaded,
            self._on_load_failed,
        )

    def _on_loaded(self, result: object) -> None:
        teams = result if isinstance(result, list) else []
        self._teams = {team.id: team for team in teams}
        self._render_team_rows(sorted(self._teams.values(), key=lambda t: t.id))
        self._render_members(None)

    def _on_load_failed(self, exc: Exception) -> None:
        QMessageBox.warning(self, "Не удалось загрузить команды", humanize_error(exc))

    def _render_team_rows(self, teams: list[TeamDto]) -> None:
        with sorting_paused(self._teams_table):
            self._teams_table.setRowCount(0)
            for team in teams:
                row = self._teams_table.rowCount()
                self._teams_table.insertRow(row)
                self._set_team_row(row, team)

    def _set_team_row(self, row: int, team: TeamDto) -> None:
        id_item = SortableTableItem(str(team.id), team.id)
        id_item.setData(_TEAM_ID_ROLE, team.id)
        values = [
            id_item,
            QTableWidgetItem(team.name),
            QTableWidgetItem(f"{team.team_lead.login} ({team.team_lead.email})"),
        ]
        for column, item in enumerate(values):
            self._teams_table.setItem(row, column, item)

    def _find_team_row(self, team_id: int) -> int | None:
        for row in range(self._teams_table.rowCount()):
            item = self._teams_table.item(row, 0)
            if item is not None and item.data(_TEAM_ID_ROLE) == team_id:
                return row
        return None

    def _selected_team(self) -> TeamDto | None:
        row = self._teams_table.currentRow()
        if row < 0:
            return None
        item = self._teams_table.item(row, 0)
        if item is None:
            return None
        return self._teams.get(item.data(_TEAM_ID_ROLE))

    def _on_team_selected(self) -> None:
        self._render_members(self._selected_team())
        self._update_action_buttons()

    def _render_members(self, team: TeamDto | None) -> None:
        with sorting_paused(self._members_table):
            self._members_table.setRowCount(0)
            if team is None:
                self._members_label.setText("Выберите команду слева")
                return
            self._members_label.setText(f"Участники команды «{team.name}»")
            for member in sorted(team.members, key=lambda member: member.id != team.team_lead.id):
                row = self._members_table.rowCount()
                self._members_table.insertRow(row)
                id_item = SortableTableItem(str(member.id), member.id)
                id_item.setData(_MEMBER_ID_ROLE, member.id)
                self._members_table.setItem(row, 0, id_item)
                login = f"{member.login} (тимлид)" if member.id == team.team_lead.id else member.login
                self._members_table.setItem(row, 1, QTableWidgetItem(login))
                self._members_table.setItem(row, 2, QTableWidgetItem(member.email))

    def _update_action_buttons(self) -> None:
        team = self._selected_team()
        self._edit_button.setEnabled(team is not None)
        self._delete_button.setEnabled(team is not None)
        self._add_member_button.setEnabled(team is not None)
        member_item = self._members_table.item(self._members_table.currentRow(), 0)
        selected_member_id = member_item.data(_MEMBER_ID_ROLE) if member_item is not None else None
        # Тимлида исключить нельзя — для этого его нужно сменить в карточке команды.
        self._remove_member_button.setEnabled(
            team is not None
            and selected_member_id is not None
            and selected_member_id != team.team_lead.id
        )

    def _on_create_team(self) -> None:
        dialog = TeamFormDialog(self._context, None, self)
        dialog.exec()
        if dialog.result_team is not None:
            self._upsert_team(dialog.result_team)

    def _on_edit_team(self) -> None:
        team = self._selected_team()
        if team is None:
            return
        dialog = TeamFormDialog(self._context, team, self)
        dialog.exec()
        if dialog.result_team is not None:
            self._upsert_team(dialog.result_team)

    def _on_delete_team(self) -> None:
        team = self._selected_team()
        if team is None:
            return
        confirm = QMessageBox.question(
            self,
            "Удаление команды",
            f'Удалить команду "{team.name}"?\n\nЗадачи команды останутся без команды.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        team_id = team.id
        self._run(
            lambda: self._context.teams_api.delete_team(team_id),
            "Не удалось удалить команду",
            lambda _result: self._remove_team(team_id),
        )

    def _on_add_member(self) -> None:
        team = self._selected_team()
        if team is None:
            return
        # Тимлид уже состоит в команде — кандидатом он не является.
        current_member_ids = {m.id for m in team.members} | {team.team_lead.id}
        run_async(
            self._context.thread_pool,
            self._context.users_api.list_users,
            lambda result: self._prompt_add_member(team.id, result, current_member_ids),
            lambda exc: QMessageBox.warning(self, "Не удалось загрузить сотрудников", humanize_error(exc)),
        )

    def _prompt_add_member(self, team_id: int, result: object, current_member_ids: set[int]) -> None:
        users = result if isinstance(result, list) else []
        candidates = [
            u
            for u in users
            if u.id not in current_member_ids and is_pickable_user(u.is_active, u.status)
        ]
        if not candidates:
            QMessageBox.information(self, "Добавление участника", "Нет доступных пользователей для добавления.")
            return
        labels = [f"{u.login} ({u.email})" for u in candidates]
        choice, ok = QInputDialog.getItem(self, "Добавить участника", "Сотрудник:", labels, 0, False)
        if not ok:
            return
        user = candidates[labels.index(choice)]
        self._run(
            lambda: self._context.teams_api.add_member(team_id, user.id),
            "Не удалось добавить участника",
            lambda updated_team: self._upsert_team(updated_team),
        )

    def _on_remove_member(self) -> None:
        team = self._selected_team()
        row = self._members_table.currentRow()
        if team is None or row < 0:
            return
        item = self._members_table.item(row, 0)
        if item is None:
            return
        user_id = item.data(_MEMBER_ID_ROLE)
        team_id = team.id
        self._run(
            lambda: self._context.teams_api.remove_member(team_id, user_id),
            "Не удалось удалить участника",
            lambda updated_team: self._upsert_team(updated_team),
        )

    def _upsert_team(self, team: TeamDto) -> None:
        self._teams[team.id] = team
        with sorting_paused(self._teams_table):
            row = self._find_team_row(team.id)
            if row is not None:
                self._set_team_row(row, team)
            else:
                row = self._teams_table.rowCount()
                self._teams_table.insertRow(row)
                self._set_team_row(row, team)
        selected = self._selected_team()
        if selected is not None and selected.id == team.id:
            self._render_members(team)
        self._update_action_buttons()

    def _remove_team(self, team_id: int) -> None:
        self._teams.pop(team_id, None)
        row = self._find_team_row(team_id)
        if row is not None:
            self._teams_table.removeRow(row)
        self._render_members(None)
        self._update_action_buttons()

    def _run(
        self,
        call: Callable[[], object],
        error_title: str,
        on_success: Callable[[object], None],
    ) -> None:
        run_async(
            self._context.thread_pool,
            call,
            on_success,
            lambda exc: QMessageBox.warning(self, error_title, humanize_error(exc)),
        )

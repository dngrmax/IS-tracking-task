"""Просмотр своей команды для WORKER и TEAM_LEAD (только чтение).

Слева — команды, в которых состоит текущий пользователь (тимлид
автоматически состоит в командах, которыми руководит), справа — состав выбранной
команды. Никакого управления (создание/удаление команды, добавление и
удаление участников) здесь нет — это исключительно ADMIN-функциональность,
см. teams_widget.py/TeamsWidget.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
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
from app.models.dto import TeamDto, UserDto
from app.utils.errors import humanize_error
from app.utils.qt_helpers import SortableTableItem, sorting_paused
from app.workers.network_worker import run_async

_TEAM_COLUMNS = ["ID", "Название", "Тимлид"]
_MEMBER_COLUMNS = ["ID", "Логин", "Email"]
_TEAM_ID_ROLE = Qt.ItemDataRole.UserRole


class MyTeamWidget(QWidget):
    def __init__(self, context: AppContext, current_user: UserDto, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self._current_user = current_user
        self._teams: dict[int, TeamDto] = {}
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        self._refresh_button = QPushButton("Обновить")
        self._refresh_button.clicked.connect(self.refresh)

        teams_toolbar = QHBoxLayout()
        teams_toolbar.addWidget(self._refresh_button)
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

        right = QVBoxLayout()
        right.addWidget(self._members_label)
        right.addWidget(self._members_table)

        layout = QHBoxLayout(self)
        layout.addLayout(left, stretch=1)
        layout.addLayout(right, stretch=1)

    def refresh(self) -> None:
        run_async(
            self._context.thread_pool,
            self._context.teams_api.list_my_teams,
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
                self._members_table.setItem(row, 0, SortableTableItem(str(member.id), member.id))
                login = f"{member.login} (тимлид)" if member.id == team.team_lead.id else member.login
                self._members_table.setItem(row, 1, QTableWidgetItem(login))
                self._members_table.setItem(row, 2, QTableWidgetItem(member.email))

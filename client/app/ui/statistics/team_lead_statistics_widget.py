"""Статистика TEAM_LEAD: три вкладки, как у ADMIN, но в рамках команд

текущего лида — сервер сам ограничивает видимость, клиент это не фильтрует.
"Общая" — сводка по всем командам лида вместе (GET /statistics/team).
"Команды" — тимлид может руководить несколькими командами, поэтому здесь
разбивка по каждой отдельно (GET /statistics/team/teams), а не одна общая
цифра. "Пользователи" — участники всех его команд (GET /statistics/team/users),
с колонкой "Команды" — участник может состоять сразу в нескольких командах
этого же лида.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.app_context import AppContext
from app.models.dto import TeamStatisticsDto, UserStatisticsDto
from app.ui.statistics.cards_widget import StatisticsCardsWidget
from app.ui.statistics.period_filter_widget import PeriodFilterWidget
from app.ui.statistics.user_statistics_dialog import UserStatisticsDialog
from app.utils.errors import humanize_error
from app.utils.qt_helpers import NO_VALUE_SORT_KEY, SortableTableItem, sorting_paused
from app.workers.network_worker import run_async

_TEAM_COLUMNS = [
    "Команда",
    "Всего",
    "Выполнено",
    "В работе",
    "Просрочено",
    "Выполнение",
    "Среднее время выполнения",
    "Выполнено в срок",
]
_USER_COLUMNS = [
    "Пользователь",
    "Команды",
    "Всего",
    "Выполнено",
    "В работе",
    "Просрочено",
    "Выполнение",
    "Среднее время выполнения",
    "Выполнено в срок",
]
_USER_TEAMS_COLUMN = 1
_USER_TEAMS_COLUMN_WIDTH = 160
_TEAM_ROLE = Qt.ItemDataRole.UserRole
_USER_ROLE = Qt.ItemDataRole.UserRole


class TeamLeadStatisticsWidget(QWidget):
    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self._users: dict[int, UserStatisticsDto] = {}
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        self._period_filter = PeriodFilterWidget()
        self._period_filter.changed.connect(self.refresh)

        self._refresh_button = QPushButton("Обновить")
        self._refresh_button.clicked.connect(self.refresh)

        toolbar = QHBoxLayout()
        toolbar.addWidget(self._period_filter)
        toolbar.addWidget(self._refresh_button)
        toolbar.addStretch()

        self._cards = StatisticsCardsWidget()

        self._teams_table = QTableWidget(0, len(_TEAM_COLUMNS))
        self._teams_table.setHorizontalHeaderLabels(_TEAM_COLUMNS)
        self._teams_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._teams_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._teams_table.verticalHeader().setVisible(False)
        teams_header = self._teams_table.horizontalHeader()
        teams_header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        teams_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._teams_table.setSortingEnabled(True)

        self._users_table = QTableWidget(0, len(_USER_COLUMNS))
        self._users_table.setHorizontalHeaderLabels(_USER_COLUMNS)
        self._users_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._users_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._users_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._users_table.verticalHeader().setVisible(False)
        self._users_table.setWordWrap(True)
        users_header = self._users_table.horizontalHeader()
        users_header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        users_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        users_header.setSectionResizeMode(_USER_TEAMS_COLUMN, QHeaderView.ResizeMode.Interactive)
        self._users_table.setColumnWidth(_USER_TEAMS_COLUMN, _USER_TEAMS_COLUMN_WIDTH)
        self._users_table.setSortingEnabled(True)
        self._users_table.doubleClicked.connect(lambda _index: self._open_selected())

        tabs = QTabWidget()
        tabs.addTab(self._cards, "Общая")
        tabs.addTab(self._teams_table, "Команды")
        tabs.addTab(self._users_table, "Пользователи")

        layout = QVBoxLayout(self)
        layout.addLayout(toolbar)
        layout.addWidget(tabs)

    def refresh(self) -> None:
        period = self._period_filter.period()
        date_from = self._period_filter.date_from()
        date_to = self._period_filter.date_to()
        run_async(
            self._context.thread_pool,
            lambda: self._context.statistics_api.get_team_statistics(period, date_from, date_to),
            self._on_summary_loaded,
            self._on_load_failed,
        )
        run_async(
            self._context.thread_pool,
            lambda: self._context.statistics_api.get_lead_teams_statistics(period, date_from, date_to),
            self._on_teams_loaded,
            self._on_load_failed,
        )
        run_async(
            self._context.thread_pool,
            lambda: self._context.statistics_api.get_team_users_statistics(period, date_from, date_to),
            self._on_users_loaded,
            self._on_load_failed,
        )

    def _on_summary_loaded(self, result: object) -> None:
        self._cards.set_summary(result)  # type: ignore[arg-type]

    def _on_teams_loaded(self, result: object) -> None:
        teams = result if isinstance(result, list) else []
        self._render_team_rows(sorted(teams, key=lambda t: t.team_name))

    def _on_users_loaded(self, result: object) -> None:
        users = result if isinstance(result, list) else []
        self._users = {user.user_id: user for user in users}
        self._render_user_rows(sorted(users, key=lambda u: u.login))

    def _on_load_failed(self, exc: Exception) -> None:
        self._cards.clear()
        QMessageBox.warning(self, "Не удалось загрузить статистику", humanize_error(exc))

    def _render_team_rows(self, teams: list[TeamStatisticsDto]) -> None:
        with sorting_paused(self._teams_table):
            self._teams_table.setRowCount(0)
            for team in teams:
                row = self._teams_table.rowCount()
                self._teams_table.insertRow(row)
                name_item = QTableWidgetItem(team.team_name)
                name_item.setData(_TEAM_ROLE, team.team_id)
                values = [
                    name_item,
                    SortableTableItem(str(team.total_tasks), team.total_tasks),
                    SortableTableItem(str(team.completed_tasks), team.completed_tasks),
                    SortableTableItem(str(team.in_progress_tasks), team.in_progress_tasks),
                    SortableTableItem(str(team.overdue_tasks), team.overdue_tasks),
                    SortableTableItem(f"{team.completion_rate:.1f}%", team.completion_rate),
                    SortableTableItem(
                        f"{team.avg_completion_hours:.1f} ч" if team.avg_completion_hours is not None else "—",
                        team.avg_completion_hours if team.avg_completion_hours is not None else NO_VALUE_SORT_KEY,
                    ),
                    SortableTableItem(
                        (
                            f"{team.on_time_completion_rate:.1f}%"
                            if team.on_time_completion_rate is not None
                            else "—"
                        ),
                        (
                            team.on_time_completion_rate
                            if team.on_time_completion_rate is not None
                            else NO_VALUE_SORT_KEY
                        ),
                    ),
                ]
                for column, item in enumerate(values):
                    self._teams_table.setItem(row, column, item)

    def _render_user_rows(self, users: list[UserStatisticsDto]) -> None:
        with sorting_paused(self._users_table):
            self._users_table.setRowCount(0)
            for user in users:
                row = self._users_table.rowCount()
                self._users_table.insertRow(row)
                login_item = QTableWidgetItem(user.login)
                login_item.setData(_USER_ROLE, user.user_id)
                values = [
                    login_item,
                    QTableWidgetItem("\n".join(user.teams) if user.teams else "—"),
                    SortableTableItem(str(user.total_tasks), user.total_tasks),
                    SortableTableItem(str(user.completed_tasks), user.completed_tasks),
                    SortableTableItem(str(user.in_progress_tasks), user.in_progress_tasks),
                    SortableTableItem(str(user.overdue_tasks), user.overdue_tasks),
                    SortableTableItem(f"{user.completion_rate:.1f}%", user.completion_rate),
                    SortableTableItem(
                        f"{user.avg_completion_hours:.1f} ч" if user.avg_completion_hours is not None else "—",
                        user.avg_completion_hours if user.avg_completion_hours is not None else NO_VALUE_SORT_KEY,
                    ),
                    SortableTableItem(
                        (
                            f"{user.on_time_completion_rate:.1f}%"
                            if user.on_time_completion_rate is not None
                            else "—"
                        ),
                        (
                            user.on_time_completion_rate
                            if user.on_time_completion_rate is not None
                            else NO_VALUE_SORT_KEY
                        ),
                    ),
                ]
                for column, item in enumerate(values):
                    self._users_table.setItem(row, column, item)
            self._users_table.resizeRowsToContents()

    def _open_selected(self) -> None:
        row = self._users_table.currentRow()
        if row < 0:
            return
        item = self._users_table.item(row, 0)
        if item is None:
            return
        user = self._users.get(item.data(_USER_ROLE))
        if user is None:
            return
        period = self._period_filter.period()
        date_from = self._period_filter.date_from()
        date_to = self._period_filter.date_to()
        dialog = UserStatisticsDialog(
            self._context, user, period, date_from, date_to, can_refresh=False, parent=self
        )
        dialog.exec()

    def on_tasks_changed(self) -> None:
        self.refresh()

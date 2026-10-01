"""Статистика WORKER: собственные задачи (GET /statistics/me) плюс разбивка

тех же задач по командам, в которых состоит сотрудник (GET /statistics/me/teams)
— сотрудник может быть участником нескольких команд, поэтому одной общей
карточки недостаточно, чтобы увидеть вклад по каждой из них.
"""

from __future__ import annotations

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
from app.models.dto import TeamStatisticsDto
from app.ui.statistics.cards_widget import StatisticsCardsWidget
from app.ui.statistics.period_filter_widget import PeriodFilterWidget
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


class WorkerStatisticsWidget(QWidget):
    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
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

        layout = QVBoxLayout(self)
        layout.addLayout(toolbar)
        layout.addWidget(self._cards)
        layout.addWidget(QLabel("Команды:"))
        layout.addWidget(self._teams_table)

    def refresh(self) -> None:
        period = self._period_filter.period()
        date_from = self._period_filter.date_from()
        date_to = self._period_filter.date_to()
        run_async(
            self._context.thread_pool,
            lambda: self._context.statistics_api.get_my_statistics(period, date_from, date_to),
            self._on_loaded,
            self._on_load_failed,
        )
        run_async(
            self._context.thread_pool,
            lambda: self._context.statistics_api.get_my_teams_statistics(period, date_from, date_to),
            self._on_teams_loaded,
            self._on_load_failed,
        )

    def _on_loaded(self, result: object) -> None:
        self._cards.set_summary(result)  # type: ignore[arg-type]

    def _on_teams_loaded(self, result: object) -> None:
        teams = result if isinstance(result, list) else []
        self._render_team_rows(sorted(teams, key=lambda t: t.team_name))

    def _on_load_failed(self, exc: Exception) -> None:
        self._cards.clear()
        self._teams_table.setRowCount(0)
        QMessageBox.warning(self, "Не удалось загрузить статистику", humanize_error(exc))

    def _render_team_rows(self, teams: list[TeamStatisticsDto]) -> None:
        with sorting_paused(self._teams_table):
            self._teams_table.setRowCount(0)
            for team in teams:
                row = self._teams_table.rowCount()
                self._teams_table.insertRow(row)
                values = [
                    QTableWidgetItem(team.team_name),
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

    def on_tasks_changed(self) -> None:
        self.refresh()

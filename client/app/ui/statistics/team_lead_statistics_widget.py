"""Статистика TEAM_LEAD: сводка по своей команде (GET /statistics/team) и

таблица участников (GET /statistics/team/users) — сервер сам ограничивает
видимость только командой текущего лида, клиент никак это не фильтрует.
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
from app.models.dto import UserStatisticsDto
from app.ui.statistics.cards_widget import StatisticsCardsWidget
from app.ui.statistics.period_filter_widget import PeriodFilterWidget
from app.ui.statistics.user_statistics_dialog import UserStatisticsDialog
from app.utils.errors import humanize_error
from app.utils.qt_helpers import NO_VALUE_SORT_KEY, SortableTableItem, sorting_paused
from app.workers.network_worker import run_async

_COLUMNS = [
    "Пользователь",
    "Всего",
    "Выполнено",
    "В работе",
    "Просрочено",
    "Выполнение",
    "Среднее время выполнения",
    "Выполнено в срок",
]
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

        self._table = QTableWidget(0, len(_COLUMNS))
        self._table.setHorizontalHeaderLabels(_COLUMNS)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.verticalHeader().setVisible(False)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._table.setSortingEnabled(True)
        self._table.doubleClicked.connect(lambda _index: self._open_selected())

        layout = QVBoxLayout(self)
        layout.addLayout(toolbar)
        layout.addWidget(self._cards)
        layout.addWidget(QLabel("Сотрудники команды:"))
        layout.addWidget(self._table)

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
            lambda: self._context.statistics_api.get_team_users_statistics(period, date_from, date_to),
            self._on_users_loaded,
            self._on_load_failed,
        )

    def _on_summary_loaded(self, result: object) -> None:
        self._cards.set_summary(result)  # type: ignore[arg-type]

    def _on_users_loaded(self, result: object) -> None:
        users = result if isinstance(result, list) else []
        self._users = {user.user_id: user for user in users}
        self._render_rows(sorted(users, key=lambda u: u.login))

    def _on_load_failed(self, exc: Exception) -> None:
        self._cards.clear()
        QMessageBox.warning(self, "Не удалось загрузить статистику", humanize_error(exc))

    def _render_rows(self, users: list[UserStatisticsDto]) -> None:
        with sorting_paused(self._table):
            self._table.setRowCount(0)
            for user in users:
                row = self._table.rowCount()
                self._table.insertRow(row)
                login_item = QTableWidgetItem(user.login)
                login_item.setData(_USER_ROLE, user.user_id)
                values = [
                    login_item,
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
                    self._table.setItem(row, column, item)

    def _open_selected(self) -> None:
        row = self._table.currentRow()
        if row < 0:
            return
        item = self._table.item(row, 0)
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

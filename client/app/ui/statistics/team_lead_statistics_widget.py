"""Статистика TEAM_LEAD: сводка по своей команде (GET /statistics/team) и

таблица участников (GET /statistics/team/users) — сервер сам ограничивает
видимость только командой текущего лида, клиент никак это не фильтрует.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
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
from app.models.dto import PeriodFilter, UserStatisticsDto
from app.ui.statistics.cards_widget import StatisticsCardsWidget
from app.ui.statistics.user_statistics_dialog import UserStatisticsDialog
from app.utils.errors import humanize_error
from app.utils.labels import PERIOD_LABELS
from app.utils.qt_helpers import combo_enum_data
from app.workers.network_worker import run_async

_COLUMNS = ["Пользователь", "Всего", "Выполнено", "В работе", "Просрочено", "Выполнение"]
_USER_ROLE = Qt.ItemDataRole.UserRole


class TeamLeadStatisticsWidget(QWidget):
    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self._users: dict[int, UserStatisticsDto] = {}
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        self._period_filter = QComboBox()
        for period in PeriodFilter:
            self._period_filter.addItem(PERIOD_LABELS[period], period)
        self._period_filter.currentIndexChanged.connect(lambda _i: self.refresh())

        self._refresh_button = QPushButton("Обновить")
        self._refresh_button.clicked.connect(self.refresh)

        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel("Период:"))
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
        self._table.doubleClicked.connect(lambda _index: self._open_selected())

        layout = QVBoxLayout(self)
        layout.addLayout(toolbar)
        layout.addWidget(self._cards)
        layout.addWidget(QLabel("Сотрудники команды:"))
        layout.addWidget(self._table)

    def refresh(self) -> None:
        period = combo_enum_data(self._period_filter, PeriodFilter) or PeriodFilter.ALL_TIME
        run_async(
            self._context.thread_pool,
            lambda: self._context.statistics_api.get_team_statistics(period),
            self._on_summary_loaded,
            self._on_load_failed,
        )
        run_async(
            self._context.thread_pool,
            lambda: self._context.statistics_api.get_team_users_statistics(period),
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
        self._table.setRowCount(0)
        for user in users:
            row = self._table.rowCount()
            self._table.insertRow(row)
            values = [
                user.login,
                str(user.total_tasks),
                str(user.completed_tasks),
                str(user.in_progress_tasks),
                str(user.overdue_tasks),
                f"{user.completion_rate:.1f}%",
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 0:
                    item.setData(_USER_ROLE, user.user_id)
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
        period = combo_enum_data(self._period_filter, PeriodFilter) or PeriodFilter.ALL_TIME
        dialog = UserStatisticsDialog(self._context, user, period, can_refresh=False, parent=self)
        dialog.exec()

    def on_tasks_changed(self) -> None:
        self.refresh()

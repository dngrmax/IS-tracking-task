"""Статистика WORKER: только собственные задачи (GET /statistics/me).

Фильтр периода — единственный элемент управления, всё остальное — карточки
StatisticsCardsWidget, которые просто рендерят DTO, пришедший от сервера.
"""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget

from app.core.app_context import AppContext
from app.models.dto import PeriodFilter
from app.ui.statistics.cards_widget import StatisticsCardsWidget
from app.utils.errors import humanize_error
from app.utils.labels import PERIOD_LABELS
from app.utils.qt_helpers import combo_enum_data
from app.workers.network_worker import run_async


class WorkerStatisticsWidget(QWidget):
    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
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

        layout = QVBoxLayout(self)
        layout.addLayout(toolbar)
        layout.addWidget(self._cards)
        layout.addStretch()

    def refresh(self) -> None:
        period = combo_enum_data(self._period_filter, PeriodFilter) or PeriodFilter.ALL_TIME
        run_async(
            self._context.thread_pool,
            lambda: self._context.statistics_api.get_my_statistics(period),
            self._on_loaded,
            self._on_load_failed,
        )

    def _on_loaded(self, result: object) -> None:
        self._cards.set_summary(result)  # type: ignore[arg-type]

    def _on_load_failed(self, exc: Exception) -> None:
        self._cards.clear()
        QMessageBox.warning(self, "Не удалось загрузить статистику", humanize_error(exc))

    def on_tasks_changed(self) -> None:
        self.refresh()

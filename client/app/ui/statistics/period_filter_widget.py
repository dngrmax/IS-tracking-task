"""Фильтр периода для статистики: комбобокс ALL_TIME/WEEK/MONTH/CUSTOM +

пара QDateEdit "с"/"по", которые появляются только для CUSTOM. Расчёт
границ периода всё равно делает сервер (StatisticsService._resolve_period)
— здесь только сборка значений для запроса.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from PySide6.QtCore import QDate, Signal
from PySide6.QtWidgets import QComboBox, QDateEdit, QHBoxLayout, QLabel, QWidget

from app.models.dto import PeriodFilter
from app.utils.labels import PERIOD_LABELS
from app.utils.qt_helpers import combo_enum_data


class PeriodFilterWidget(QWidget):
    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self._period_combo = QComboBox()
        for period in PeriodFilter:
            self._period_combo.addItem(PERIOD_LABELS[period], period)
        self._period_combo.currentIndexChanged.connect(self._on_period_changed)

        today = QDate.currentDate()

        self._from_label = QLabel("с:")
        self._date_from = QDateEdit()
        self._date_from.setCalendarPopup(True)
        self._date_from.setDisplayFormat("dd.MM.yyyy")
        self._date_from.setMaximumDate(today)
        self._date_from.setDate(today.addMonths(-1))
        self._date_from.dateChanged.connect(self._on_date_from_changed)

        self._to_label = QLabel("по:")
        self._date_to = QDateEdit()
        self._date_to.setCalendarPopup(True)
        self._date_to.setDisplayFormat("dd.MM.yyyy")
        self._date_to.setMinimumDate(self._date_from.date())
        self._date_to.setDate(today)
        self._date_to.dateChanged.connect(lambda _d: self.changed.emit())

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel("Период:"))
        layout.addWidget(self._period_combo)
        layout.addWidget(self._from_label)
        layout.addWidget(self._date_from)
        layout.addWidget(self._to_label)
        layout.addWidget(self._date_to)

        self._update_date_visibility()

    def _on_period_changed(self, _index: int) -> None:
        self._update_date_visibility()
        self.changed.emit()

    def _on_date_from_changed(self, new_date: QDate) -> None:
        """date_to не может быть раньше date_from — двигаем нижнюю границу

        второго поля вместе с первым, чтобы такую комбинацию невозможно было
        выбрать в самом UI, а не только отловить по ответу сервера.
        """
        self._date_to.setMinimumDate(new_date)
        self.changed.emit()

    def _update_date_visibility(self) -> None:
        is_custom = self.period() == PeriodFilter.CUSTOM
        for widget in (self._from_label, self._date_from, self._to_label, self._date_to):
            widget.setVisible(is_custom)

    def period(self) -> PeriodFilter:
        return combo_enum_data(self._period_combo, PeriodFilter) or PeriodFilter.ALL_TIME

    def date_from(self) -> datetime | None:
        """Начало выбранного дня по местному времени (с часовым поясом)."""
        if self.period() != PeriodFilter.CUSTOM:
            return None
        return datetime.combine(self._date_from.date().toPython(), time.min).astimezone()

    def date_to(self) -> datetime | None:
        """Конец выбранного дня (включительно) — сервер фильтрует created_at < date_to,

        поэтому граница ставится на местную полночь следующего дня.
        """
        if self.period() != PeriodFilter.CUSTOM:
            return None
        next_day = self._date_to.date().toPython() + timedelta(days=1)
        return datetime.combine(next_day, time.min).astimezone()

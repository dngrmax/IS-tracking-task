"""Переиспользуемая "шапка" статистики: карточки со счётчиками + прогресс-бар

выполнения. Используется и у WORKER (свои задачи), и у TEAM_LEAD (сводка
команды), и у ADMIN (сводка по всей системе) — рендерит уже готовый
StatisticsSummaryDto, полученный от сервера, никаких расчётов здесь нет.
"""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

from app.models.dto import StatisticsSummaryDto

_CARD_SPECS: list[tuple[str, str]] = [
    ("total_tasks", "Всего задач"),
    ("new_tasks", "Новые"),
    ("in_progress_tasks", "В работе"),
    ("completed_tasks", "Выполнено"),
    ("overdue_tasks", "Просрочено"),
]


class _StatCard(QFrame):
    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setFixedHeight(110)

        self._value_label = QLabel("—")
        self._value_label.setStyleSheet("font-size: 32px; font-weight: 700;")
        title_label = QLabel(title)
        title_label.setStyleSheet("font-size: 13px;")
        title_label.setProperty("tone", "secondary")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(6)
        layout.addWidget(self._value_label)
        layout.addWidget(title_label)

    def set_value(self, value: int) -> None:
        self._value_label.setText(str(value))

    def clear(self) -> None:
        self._value_label.setText("—")


class StatisticsCardsWidget(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self._cards: dict[str, _StatCard] = {}
        cards_row = QHBoxLayout()
        cards_row.setSpacing(16)
        for field, title in _CARD_SPECS:
            card = _StatCard(title)
            self._cards[field] = card
            cards_row.addWidget(card)

        self._completion_bar = QProgressBar()
        self._completion_bar.setRange(0, 100)
        self._completion_bar.setMinimumHeight(28)
        self._completion_label = QLabel("Процент выполнения: —")
        self._completion_label.setStyleSheet("font-size: 14px; font-weight: 600;")

        self._overdue_label = QLabel("Процент просроченных: —")
        self._overdue_label.setStyleSheet("font-size: 14px; font-weight: 600;")

        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.addLayout(cards_row)
        layout.addSpacing(10)
        layout.addWidget(self._completion_label)
        layout.addWidget(self._completion_bar)
        layout.addSpacing(6)
        layout.addWidget(self._overdue_label)
        layout.addStretch()

    def set_summary(self, summary: StatisticsSummaryDto) -> None:
        self._cards["total_tasks"].set_value(summary.total_tasks)
        self._cards["new_tasks"].set_value(summary.new_tasks)
        self._cards["in_progress_tasks"].set_value(summary.in_progress_tasks)
        self._cards["completed_tasks"].set_value(summary.completed_tasks)
        self._cards["overdue_tasks"].set_value(summary.overdue_tasks)

        self._completion_bar.setValue(round(summary.completion_rate))
        self._completion_label.setText(f"Процент выполнения: {summary.completion_rate:.1f}%")
        self._overdue_label.setText(f"Процент просроченных: {summary.overdue_rate:.1f}%")

    def clear(self) -> None:
        for card in self._cards.values():
            card.clear()
        self._completion_bar.setValue(0)
        self._completion_label.setText("Процент выполнения: —")
        self._overdue_label.setText("Процент просроченных: —")

"""Сегментированный статус-бар: 100% ширины — все задачи выборки, синий

сегмент — доля выполненных, красный — доля просроченных, остаток — нейтральный
серый. completed_tasks и overdue_tasks — непересекающиеся подмножества total
(выполненная задача не может быть просроченной, см. StatisticsRepository), так
что сегменты корректно складываются в стек без наложений.
"""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QHBoxLayout, QWidget

from app.ui.theme import set_tone


class TaskStatusBar(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(20)

        self._completed = self._make_segment("accent-fill")
        self._overdue = self._make_segment("danger-fill")
        self._neutral = self._make_segment("neutral-fill")

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._layout.addWidget(self._completed)
        self._layout.addWidget(self._overdue)
        self._layout.addWidget(self._neutral)
        self.set_counts(0, 0, 0)

    def _make_segment(self, tone: str) -> QFrame:
        frame = QFrame()
        frame.setMinimumWidth(0)
        set_tone(frame, tone)
        return frame

    def set_counts(self, total: int, completed: int, overdue: int) -> None:
        if total <= 0:
            completed_pct, overdue_pct = 0, 0
        else:
            completed_pct = round(completed / total * 100)
            overdue_pct = round(overdue / total * 100)
        neutral_pct = max(0, 100 - completed_pct - overdue_pct)

        self._layout.setStretch(0, completed_pct)
        self._layout.setStretch(1, overdue_pct)
        self._layout.setStretch(2, neutral_pct if total > 0 else 1)

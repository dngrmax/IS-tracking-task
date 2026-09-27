"""Сегментированный статус-бар: соотношение выполненных и просроченных задач

между собой, а не относительно всех задач выборки — ещё не выполненные и не
просроченные задачи (NEW/IN_PROGRESS без просрочки) и отменённые в бар не
входят, это соотношение только "выполнено vs просрочено". 100% ширины =
completed + overdue. completed_tasks и overdue_tasks — непересекающиеся
подмножества (выполненная задача не может быть просроченной, см.
StatisticsRepository), так что синий и красный сегменты корректно
складываются в стек без наложений; серый сегмент — не "остальные задачи", а
только остаток от независимого округления двух долей (обычно 0-1%). Скругление
задаётся не через общий tone-стиль (иначе оно было бы видно и на стыках
сегментов), а адресно на каждый вызов set_counts — скругляются только внешние
углы крайних видимых (ширина > 0) сегментов, стыки между сегментами всегда
прямые. Над баром — подпись вида "Выполнено: P% · Просрочено: P%".
"""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.ui.theme import set_tone

_RADIUS = "4px"


class TaskStatusBar(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self._label = QLabel()
        self._label.setStyleSheet("font-size: 12px;")
        self._label.setProperty("tone", "secondary")

        self._completed = self._make_segment("accent-fill")
        self._overdue = self._make_segment("danger-fill")
        self._neutral = self._make_segment("neutral-fill")

        bar_row = QWidget()
        bar_row.setFixedHeight(20)
        self._layout = QHBoxLayout(bar_row)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._layout.addWidget(self._completed)
        self._layout.addWidget(self._overdue)
        self._layout.addWidget(self._neutral)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)
        outer.addWidget(self._label)
        outer.addWidget(bar_row)

        self.set_counts(0, 0)

    def _make_segment(self, tone: str) -> QFrame:
        frame = QFrame()
        frame.setMinimumWidth(0)
        set_tone(frame, tone)
        return frame

    @staticmethod
    def _corner_style(left_round: bool, right_round: bool) -> str:
        left = _RADIUS if left_round else "0px"
        right = _RADIUS if right_round else "0px"
        return (
            f"border-top-left-radius: {left}; border-bottom-left-radius: {left};"
            f"border-top-right-radius: {right}; border-bottom-right-radius: {right};"
        )

    def set_counts(self, completed: int, overdue: int) -> None:
        relevant = completed + overdue
        if relevant <= 0:
            completed_pct, overdue_pct = 0, 0
        else:
            completed_pct = round(completed / relevant * 100)
            overdue_pct = round(overdue / relevant * 100)
        neutral_stretch = max(0, 100 - completed_pct - overdue_pct) if relevant > 0 else 1

        self._layout.setStretch(0, completed_pct)
        self._layout.setStretch(1, overdue_pct)
        self._layout.setStretch(2, neutral_stretch)

        segments = [self._completed, self._overdue, self._neutral]
        stretches = [completed_pct, overdue_pct, neutral_stretch]
        visible = [i for i, s in enumerate(stretches) if s > 0]
        first_visible = visible[0] if visible else None
        last_visible = visible[-1] if visible else None
        for i, frame in enumerate(segments):
            frame.setStyleSheet(self._corner_style(i == first_visible, i == last_visible))

        if relevant <= 0:
            self._label.setText("н/д")
        else:
            self._label.setText(f"Выполнено: {completed_pct}% · Просрочено: {overdue_pct}%")

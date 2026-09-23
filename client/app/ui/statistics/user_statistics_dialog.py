"""Подробная статистика одного пользователя (двойной клик по строке таблицы

у TEAM_LEAD/ADMIN). Диалог сразу показывает уже загруженную строку (без
лишнего запроса), а для ADMIN дополнительно обращается к
GET /statistics/admin/users/{id}, чтобы получить самые свежие числа — этот
эндпоинт доступен только ADMIN, поэтому для TEAM_LEAD повторный запрос не
выполняется (сервер всё равно ответил бы 403).
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtWidgets import QDialog, QFormLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

from app.core.app_context import AppContext
from app.models.dto import PeriodFilter, UserStatisticsDto
from app.workers.network_worker import run_async


class UserStatisticsDialog(QDialog):
    def __init__(
        self,
        context: AppContext,
        initial: UserStatisticsDto,
        period: PeriodFilter,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        *,
        can_refresh: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._context = context
        self._user_id = initial.user_id
        self._period = period
        self._date_from = date_from
        self._date_to = date_to
        self.setWindowTitle(f"Статистика: {initial.login}")

        self._teams_label = QLabel()
        self._total_label = QLabel()
        self._new_label = QLabel()
        self._in_progress_label = QLabel()
        self._completed_label = QLabel()
        self._overdue_label = QLabel()
        self._completion_bar = QProgressBar()
        self._completion_bar.setRange(0, 100)

        form = QFormLayout()
        form.addRow("Email:", QLabel(initial.email))
        form.addRow("Команды:", self._teams_label)
        form.addRow("Всего задач:", self._total_label)
        form.addRow("Новые:", self._new_label)
        form.addRow("В работе:", self._in_progress_label)
        form.addRow("Выполнено:", self._completed_label)
        form.addRow("Просрочено:", self._overdue_label)
        form.addRow("Выполнение:", self._completion_bar)

        layout = QVBoxLayout(self)
        layout.addLayout(form)

        self._render(initial)
        if can_refresh:
            run_async(
                self._context.thread_pool,
                lambda: self._context.statistics_api.get_user_statistics(
                    self._user_id, self._period, self._date_from, self._date_to
                ),
                self._render,
                lambda _exc: None,
            )

    def _render(self, data: object) -> None:
        if not isinstance(data, UserStatisticsDto):
            return
        self._teams_label.setText(", ".join(data.teams) if data.teams else "—")
        self._total_label.setText(str(data.total_tasks))
        self._new_label.setText(str(data.new_tasks))
        self._in_progress_label.setText(str(data.in_progress_tasks))
        self._completed_label.setText(str(data.completed_tasks))
        self._overdue_label.setText(str(data.overdue_tasks))
        self._completion_bar.setValue(round(data.completion_rate))
        self._completion_bar.setFormat(f"{data.completion_rate:.1f}%")

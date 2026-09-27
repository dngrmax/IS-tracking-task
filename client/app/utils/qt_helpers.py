"""Мелкие помощники для работы с виджетами Qt.

QComboBox хранит userData через QVariant: для значений на основе
StrEnum (RoleCode, UserStatus, TaskStatusCode) при обратном чтении
через currentData() Qt отдаёт обычную str, а не исходный enum —
`TaskStatusCode.NEW` превращается просто в `"NEW"`. Прямой доступ к
`.value` на таком "почти enum" падает с AttributeError. combo_enum_data
всегда пересобирает нужный enum явно, вне зависимости от того, что
именно вернул Qt.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, TypeVar

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QTableWidget, QTableWidgetItem

T = TypeVar("T")

_SORT_KEY_ROLE = Qt.ItemDataRole.UserRole + 100

# Сортировочный ключ для метрик, которых нет у части строк (например,
# avg_completion_hours/on_time_completion_rate = None при отсутствии данных
# для расчёта) — такие строки всегда уходят в конец при сортировке по
# возрастанию, а не путаются с реальными нулевыми значениями.
NO_VALUE_SORT_KEY = float("inf")


def combo_enum_data(combo: QComboBox, enum_cls: Callable[[object], T]) -> T | None:
    raw = combo.currentData()
    return None if raw is None else enum_cls(raw)


class SortableTableItem(QTableWidgetItem):
    """QTableWidgetItem, сортируемый по отдельному "сырому" значению (sort_key),

    а не по отображаемому тексту — иначе числа и даты сортировались бы как
    строки (например, "10" раньше "2", а "05.01.2025" раньше "03.06.2024"
    из-за формата dd.mm.yyyy).
    """

    def __init__(self, text: str, sort_key: Any) -> None:
        super().__init__(text)
        self.setData(_SORT_KEY_ROLE, sort_key)

    def __lt__(self, other: QTableWidgetItem) -> bool:
        if isinstance(other, SortableTableItem):
            return self.data(_SORT_KEY_ROLE) < other.data(_SORT_KEY_ROLE)
        return super().__lt__(other)


@contextmanager
def sorting_paused(table: QTableWidget) -> Iterator[None]:
    """Отключает сортировку таблицы на время массовой вставки/обновления строк.

    При setSortingEnabled(True) QTableWidget пересортировывает таблицу после
    каждого отдельного setItem — если писать несколько колонок одной строки
    построчно, промежуточные вызовы могут попасть уже не в ту строку.
    """
    was_enabled = table.isSortingEnabled()
    table.setSortingEnabled(False)
    try:
        yield
    finally:
        table.setSortingEnabled(was_enabled)

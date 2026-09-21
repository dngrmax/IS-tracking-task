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

from collections.abc import Callable
from typing import TypeVar

from PySide6.QtWidgets import QComboBox

T = TypeVar("T")


def combo_enum_data(combo: QComboBox, enum_cls: Callable[[object], T]) -> T | None:
    raw = combo.currentData()
    return None if raw is None else enum_cls(raw)

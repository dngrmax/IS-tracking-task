"""Боковая навигация (232px, тёмная) — см. Main.dc.html / SPEC.md §4.

Состав пунктов зависит от роли: "Пользователи" видит только ADMIN (см.
CLIENT.md §7 — это удобство интерфейса, а не защита, реальные права
проверяет сервер).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.ui import icons
from app.ui.theme import COLORS, SIDEBAR_WIDTH, style

_NAV_ITEMS = [
    ("tasks", "tasks", "Задачи"),
    ("teams", "teams", "Команды"),
    ("users", "users", "Пользователи"),
]


class _NavItem(QFrame):
    clicked = Signal(str)

    def __init__(self, key: str, icon_name: str, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._key = key
        self.setFixedHeight(40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setSpacing(10)

        self._icon_name = icon_name
        self._icon_label = QLabel(self)
        self._text_label = QLabel(text, self)
        style(self._text_label, "font-size: 14px; font-weight: 500; background: transparent;")
        layout.addWidget(self._icon_label)
        layout.addWidget(self._text_label, stretch=1)

        self.set_active(False)

    def set_active(self, active: bool) -> None:
        color = "#FFFFFF" if active else COLORS["sidebar_text"]
        self._icon_label.setPixmap(icons.pixmap(self._icon_name, color=color, size=18))
        self._text_label.setStyleSheet(
            f"font-size: 14px; font-weight: 500; background: transparent; color: {color};"
        )
        bg = COLORS["sidebar_active"] if active else "transparent"
        style(self, f"background-color: {bg}; border-radius: 8px;")

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().mousePressEvent(event)
        self.clicked.emit(self._key)


class Sidebar(QWidget):
    navigate_requested = Signal(str)

    def __init__(self, *, show_users: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(SIDEBAR_WIDTH)
        style(self, f"background-color: {COLORS['sidebar']};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 24, 16, 24)
        layout.setSpacing(0)

        brand_box = QVBoxLayout()
        brand_box.setSpacing(2)
        tagline = QLabel("Учёт выполнения задач")
        style(tagline, f"font-size: 12px; color: {COLORS['text_tertiary']};")
        brand_box.addWidget(tagline)

        brand_frame = QFrame()
        style(brand_frame, "border-bottom: 1px solid rgba(255,255,255,0.08); background: transparent;")
        brand_frame_layout = QVBoxLayout(brand_frame)
        brand_frame_layout.setContentsMargins(8, 0, 8, 24)
        brand_frame_layout.addLayout(brand_box)
        layout.addWidget(brand_frame)
        layout.addSpacing(8)

        self._items: dict[str, _NavItem] = {}
        nav_box = QVBoxLayout()
        nav_box.setSpacing(4)
        for key, icon_name, text in _NAV_ITEMS:
            if key == "users" and not show_users:
                continue
            item = _NavItem(key, icon_name, text)
            item.clicked.connect(self._on_item_clicked)
            self._items[key] = item
            nav_box.addWidget(item)
        layout.addLayout(nav_box)

        layout.addStretch(1)

        version_label = QLabel("TaskTrack · v0.1")
        style(version_label, f"font-size: 11px; color: {COLORS['text_secondary']};")
        version_box = QHBoxLayout()
        version_box.setContentsMargins(8, 0, 8, 0)
        version_box.addWidget(version_label)
        layout.addLayout(version_box)

        self._active_key: str | None = None

    def _on_item_clicked(self, key: str) -> None:
        self.set_active(key)
        self.navigate_requested.emit(key)

    def set_active(self, key: str) -> None:
        self._active_key = key
        for item_key, item in self._items.items():
            item.set_active(item_key == key)

"""Инлайновые SVG-иконки в стиле макетов (stroke, viewBox 24×24, скруглённые

концы) — набор и параметры описаны в `design/SPEC.md` §6. Рендерятся через
QSvgRenderer в QPixmap/QIcon нужного цвета и размера, а не хранятся как
файлы: цвет иконки должен меняться вместе с состоянием виджета (обычный /
hover / disabled / опасное действие), как и `stroke="currentColor"` в
исходных макетах.
"""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_PATHS: dict[str, str] = {
    "tasks": (
        '<path d="M9 6h11"/><path d="M9 12h11"/><path d="M9 18h11"/>'
        '<path d="M4 6l1.4 1.4L8 4.8"/><path d="M4 12l1.4 1.4L8 10.8"/>'
        '<path d="M4 18l1.4 1.4L8 16.8"/>'
    ),
    "teams": (
        '<circle cx="9" cy="8" r="3"/><path d="M3.3 20c0-3.6 2.9-6 5.7-6s5.7 2.4 5.7 6"/>'
        '<circle cx="18" cy="9" r="2.4"/><path d="M15.6 14.2c2.2.3 4.2 2.3 4.7 5.8"/>'
    ),
    "users": (
        '<circle cx="12" cy="8" r="3.2"/><path d="M5 20c0-3.9 3.1-6.5 7-6.5s7 2.6 7 6.5"/>'
    ),
    "logout": (
        '<path d="M9 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h4"/>'
        '<path d="M15 16l4-4-4-4"/><path d="M19 12H9"/>'
    ),
    "chevron_down": '<path d="M6 9l6 6 6-6"/>',
    "plus": '<path d="M12 5v14"/><path d="M5 12h14"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-3.8-3.8"/>',
    "eye": (
        '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z"/>'
        '<circle cx="12" cy="12" r="2.6"/>'
    ),
    "edit": (
        '<path d="M4 20l.9-4L17.5 3.4a1.5 1.5 0 0 1 2.1 0l1 1a1.5 1.5 0 0 1 0 2.1L8 19l-4 1Z"/>'
        '<path d="M15 6l3 3"/>'
    ),
    "trash": (
        '<path d="M4 7h16"/><path d="M9 7V4.8c0-.4.4-.8.9-.8h4.2c.5 0 .9.4.9.8V7"/>'
        '<path d="M6.5 7l.7 12.2c0 .7.6 1.3 1.3 1.3h7c.7 0 1.3-.6 1.3-1.3L17.5 7"/>'
    ),
    "close": '<path d="M5 5l14 14"/><path d="M19 5L5 19"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7"/>',
    "calendar": (
        '<rect x="3.5" y="5" width="17" height="15.5" rx="2"/>'
        '<path d="M3.5 9.5h17"/><path d="M8 3v4"/><path d="M16 3v4"/>'
    ),
    "warning": '<path d="M12 4.5l9 15.5H3l9-15.5Z"/><path d="M12 10v4"/><path d="M12 17h.01"/>',
}


def _document(name: str, color: str, stroke_width: float) -> QByteArray:
    body = _PATHS[name]
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="{stroke_width}" '
        'stroke-linecap="round" stroke-linejoin="round">'
        f"{body}</svg>"
    )
    return QByteArray(svg.encode("utf-8"))


def pixmap(name: str, color: str = "#1C1B18", size: int = 16, stroke_width: float = 1.7) -> QPixmap:
    renderer = QSvgRenderer(_document(name, color, stroke_width))
    scale = 2  # рендерим в 2x для чёткости на HiDPI
    pm = QPixmap(QSize(size, size) * scale)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    renderer.render(painter)
    painter.end()
    pm.setDevicePixelRatio(scale)
    return pm


def icon(name: str, color: str = "#1C1B18", size: int = 16, stroke_width: float = 1.7) -> QIcon:
    return QIcon(pixmap(name, color, size, stroke_width))

"""Переиспользуемые виджеты дизайн-системы TaskTrack: аватар с инициалами,

бейдж-пилюля (роль/статус), кнопки-варианты, заголовки. Все размеры и
цвета — из `design/SPEC.md` §2/§5, а не подобраны на глаз, чтобы экраны
не расходились между собой.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget

from app.models.dto import RoleCode, TaskStatusCode, UserStatus
from app.ui import icons
from app.ui.theme import AVATAR_COLORS, ROLE_COLORS, TASK_STATUS_COLORS, USER_STATUS_COLORS, style
from app.utils.labels import ROLE_LABELS, TASK_STATUS_LABELS, USER_STATUS_LABELS


def initials(login: str) -> str:
    parts = [p for p in login.replace("_", ".").replace(" ", ".").split(".") if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    if login:
        return login[:2].upper()
    return "??"


def heading(text: str, level: str = "h1") -> QLabel:
    label = QLabel(text)
    label.setProperty("role", level)
    return label


def label_role(text: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("role", "label")
    return label


def meta_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("role", "meta-label")
    return label


def meta_value(text: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("role", "meta-value")
    return label


def caption(text: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("role", "caption")
    return label


class Avatar(QLabel):
    """Круглый аватар с инициалами (Space Grotesk 600), см. SPEC.md §5."""

    def __init__(self, text: str, size: int = 32, bg: str = "#EDEBE3", fg: str = "#5B5947", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = QFont("Space Grotesk", max(9, int(size * 0.34)))
        font.setWeight(QFont.Weight.DemiBold)
        self.setFont(font)
        self.set_colors(bg, fg)

    def set_colors(self, bg: str, fg: str) -> None:
        radius = self.width() // 2
        self.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border-radius: {radius}px;"
        )


def avatar_for_role(login: str, role_code: RoleCode | None, size: int = 32, *, pending: bool = False) -> Avatar:
    key = "PENDING" if pending else (role_code.value if role_code else "WORKER")
    bg, fg = AVATAR_COLORS.get(key, AVATAR_COLORS["WORKER"])
    return Avatar(initials(login), size=size, bg=bg, fg=fg)


class Badge(QWidget):
    """Пилюля-бейдж с опциональной цветной точкой (роль/статус)."""

    def __init__(
        self,
        text: str,
        bg: str,
        fg: str,
        dot: str | None = None,
        *,
        height: int = 24,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        # QWidget (в отличие от QFrame) по умолчанию не рисует фон из QSS —
        # нужен WA_StyledBackground, иначе у пилюли останется только точка.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        style(self, f"background-color: {bg}; border-radius: {height // 2}px;")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(6)

        if dot is not None:
            dot_label = QFrame(self)
            dot_label.setFixedSize(6, 6)
            style(dot_label, f"background-color: {dot}; border-radius: 3px;")
            layout.addWidget(dot_label, alignment=Qt.AlignmentFlag.AlignVCenter)

        text_label = QLabel(text, self)
        style(text_label, f"color: {fg}; font-size: 12px; font-weight: 600; background: transparent;")
        layout.addWidget(text_label, alignment=Qt.AlignmentFlag.AlignVCenter)


def task_status_badge(status_code: TaskStatusCode, label: str | None = None) -> Badge:
    bg, fg, dot = TASK_STATUS_COLORS[status_code.value]
    return Badge(label or TASK_STATUS_LABELS[status_code], bg, fg, dot)


def role_badge(role_code: RoleCode, label: str | None = None) -> Badge:
    bg, fg = ROLE_COLORS[role_code.value]
    return Badge(label or ROLE_LABELS[role_code], bg, fg)


def user_status_badge(status: UserStatus, label: str | None = None) -> Badge:
    bg, fg, dot = USER_STATUS_COLORS[status.value]
    return Badge(label or USER_STATUS_LABELS[status], bg, fg, dot)


_BUTTON_HEIGHTS = {
    "primary": 40,
    "primarySmall": 32,
    "ghost": 36,
    "ghostDanger": 36,
    "ghostSuccess": 36,
    "icon": 32,
    "iconPlain": 32,
    "link": 24,
}

_ICON_COLOR_BY_VARIANT = {
    "primary": "#FFFFFF",
    "primarySmall": "#FFFFFF",
    "ghost": "#1C1B18",
    "ghostDanger": "#A23B2E",
    "ghostSuccess": "#1F6D3B",
    "icon": "#6B6A61",
    "iconPlain": "#6B6A61",
    "link": "#2F6F62",
}


class Button(QPushButton):
    """QPushButton со «стилевым вариантом» (см. QSS `[variant=...]` в theme.py)."""

    def __init__(
        self,
        text: str = "",
        *,
        variant: str = "ghost",
        icon_name: str | None = None,
        height: int | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, parent)
        self.setProperty("variant", variant)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(height or _BUTTON_HEIGHTS.get(variant, 36))
        if variant == "icon" or variant == "iconPlain":
            self.setFixedWidth(self.height())
        if icon_name is not None:
            color = _ICON_COLOR_BY_VARIANT.get(variant, "#1C1B18")
            size = 15 if variant in ("icon", "iconPlain") else 13
            self.setIcon(icons.icon(icon_name, color=color, size=size))
            self.setIconSize(QSize(size, size))

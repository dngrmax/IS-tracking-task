"""Единая тема оформления клиента — реализация дизайн-системы TaskTrack

из `design/SPEC.md` (см. также `design/mockups/StyleGuide.dc.html`).
Палитра, шрифты (Space Grotesk / IBM Plex Sans, см. `resources/fonts/`),
отступы и размеры компонентов — точные значения оттуда, а не придуманные.
Дизайн light-only (тёплый светлый фон), поэтому в отличие от старой темы
здесь нет отдельной тёмной палитры.

Применяется один раз в main.py через apply_theme(app) — Fusion-стиль,
общий QSS и загрузка шрифтов из `resources/fonts/`.
"""

from __future__ import annotations

import itertools

from PySide6.QtGui import QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication, QWidget

_STYLE_SEQ = itertools.count()

from app.utils.paths import resource_path

FONT_HEADING = "Space Grotesk"
FONT_BODY = "IBM Plex Sans"

COLORS: dict[str, str] = {
    "bg_app": "#F5F4EF",
    "bg_surface": "#FFFFFF",
    "bg_surface_alt": "#FAF9F5",
    "sidebar": "#1C1B18",
    "sidebar_active": "#2C2A25",
    "sidebar_text": "#C9C7BE",
    "text_primary": "#1C1B18",
    "text_secondary": "#6B6A61",
    "text_tertiary": "#9B998E",
    "border": "#E4E2D8",
    "border_input": "#D6D3C6",
    "accent": "#2F6F62",
    "accent_hover": "#235850",
    "accent_pressed": "#1B443E",
    "danger": "#A23B2E",
    "danger_border": "#F0C9C1",
    "danger_tint": "#F5E3E0",
    "success": "#1F6D3B",
    "success_border": "#BFE0C9",
    "success_tint": "#E1F0E5",
    "disabled_bg": "#F5F4EF",
    "disabled_border": "#E4E2D8",
    "disabled_text": "#B4B2A7",
}

# Роли/статусы — фон+текст (+точка, где применяется) бейджей, см. SPEC.md §2.
TASK_STATUS_COLORS: dict[str, tuple[str, str, str]] = {
    "NEW": ("#E9EAF2", "#454C7A", "#6A72AD"),
    "IN_PROGRESS": ("#FBEEDA", "#92600F", "#C4841F"),
    "DONE": ("#E1F0E5", "#1F6D3B", "#3C9A5C"),
    "CANCELLED": ("#F5E3E0", "#93382A", "#B85142"),
}

ROLE_COLORS: dict[str, tuple[str, str]] = {
    "WORKER": ("#EDEBE3", "#5B5947"),
    "TEAM_LEAD": ("#E4EEEC", "#235850"),
    "ADMIN": ("#EFE3ED", "#6B3A61"),
}

USER_STATUS_COLORS: dict[str, tuple[str, str, str]] = {
    "PENDING": ("#FBEEDA", "#92600F", "#C4841F"),
    "APPROVED": ("#E1F0E5", "#1F6D3B", "#3C9A5C"),
    "REJECTED": ("#F5E3E0", "#93382A", "#B85142"),
}

# Аватар — фон/текст по роли (совпадает с ROLE_COLORS у teal/beige, PENDING — отдельно).
AVATAR_COLORS: dict[str, tuple[str, str]] = {
    "WORKER": ("#EDEBE3", "#5B5947"),
    "TEAM_LEAD": ("#E4EEEC", "#235850"),
    "ADMIN": ("#E4EEEC", "#235850"),
    "PENDING": ("#FBEEDA", "#92600F"),
}

SPACING = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24, "xxl": 32, "xxxl": 48, "huge": 64}

SIDEBAR_WIDTH = 232
TOPBAR_HEIGHT = 64

_FONT_FILES = ("SpaceGrotesk[wght].ttf", "IBMPlexSans[wdth,wght].ttf")

_TEMPLATE = """
QMainWindow, QDialog, QWidget {{
    background-color: {bg_app};
    color: {text_primary};
    selection-background-color: {accent};
    selection-color: #FFFFFF;
    font-family: '{font_body}';
    font-size: 14px;
}}

QLabel {{ background-color: transparent; }}
QLabel[tone="error"] {{ color: {danger}; }}
QLabel[tone="success"] {{ color: {success}; }}
QLabel[tone="warn"] {{ color: #92600F; }}
QLabel[tone="ok"] {{ color: {success}; }}
QLabel[tone="muted"] {{ color: {text_secondary}; }}

QLabel[role="h1"] {{
    font-family: '{font_heading}'; font-size: 26px; font-weight: 600; color: {text_primary};
}}
QLabel[role="h2"] {{
    font-family: '{font_heading}'; font-size: 20px; font-weight: 600; color: {text_primary};
}}
QLabel[role="label"] {{ font-size: 13px; font-weight: 600; color: {text_primary}; }}
QLabel[role="meta-label"] {{
    font-size: 11px; font-weight: 600; color: {text_tertiary}; text-transform: uppercase;
}}
QLabel[role="meta-value"] {{ font-size: 14px; color: {text_primary}; }}
QLabel[role="caption"] {{ font-size: 12px; color: {text_tertiary}; }}
QLabel[role="body-secondary"] {{ font-size: 13px; color: {text_secondary}; }}

QLineEdit, QTextEdit, QComboBox, QDateTimeEdit {{
    background-color: {bg_surface};
    border: 1px solid {border_input};
    border-radius: 8px;
    padding: 4px 13px;
    color: {text_primary};
    selection-background-color: {accent};
    selection-color: #FFFFFF;
}}
QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QDateTimeEdit:focus {{
    border: 2px solid {accent};
    padding: 3px 12px;
}}
QLineEdit:disabled, QTextEdit:disabled, QComboBox:disabled, QDateTimeEdit:disabled {{
    background-color: {disabled_bg};
    color: {disabled_text};
    border-color: {disabled_border};
}}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{
    background-color: {bg_surface};
    border: 1px solid {border};
    selection-background-color: {accent};
    selection-color: #FFFFFF;
    outline: none;
    padding: 4px;
}}

QPushButton {{
    background-color: {bg_surface};
    border: 1px solid {border_input};
    border-radius: 8px;
    padding: 6px 16px;
    color: {text_primary};
    font-weight: 500;
}}
QPushButton:hover {{ background-color: {bg_surface_alt}; }}
QPushButton:pressed {{ background-color: {border}; }}
QPushButton:disabled {{
    color: {disabled_text};
    background-color: {disabled_bg};
    border-color: {disabled_border};
}}

QPushButton[variant="primary"], QPushButton[variant="primarySmall"] {{
    background-color: {accent};
    border: none;
    color: #FFFFFF;
    font-weight: 600;
}}
QPushButton[variant="primary"]:hover, QPushButton[variant="primarySmall"]:hover {{ background-color: {accent_hover}; }}
QPushButton[variant="primary"]:pressed, QPushButton[variant="primarySmall"]:pressed {{ background-color: {accent_pressed}; }}
QPushButton[variant="primary"]:disabled, QPushButton[variant="primarySmall"]:disabled {{
    background-color: {disabled_bg};
    color: {disabled_text};
    border: 1px solid {disabled_border};
}}

QPushButton[variant="ghost"] {{
    background-color: {bg_surface};
    border: 1px solid {border_input};
    color: {text_primary};
    font-weight: 500;
}}
QPushButton[variant="ghost"]:hover {{ background-color: {bg_surface_alt}; }}

QPushButton[variant="ghostDanger"] {{
    background-color: {bg_surface};
    border: 1px solid {danger_border};
    color: {danger};
    font-weight: 500;
}}
QPushButton[variant="ghostDanger"]:hover {{ background-color: {danger_tint}; }}

QPushButton[variant="ghostSuccess"] {{
    background-color: {bg_surface};
    border: 1px solid {success_border};
    color: {success};
    font-weight: 500;
}}
QPushButton[variant="ghostSuccess"]:hover {{ background-color: {success_tint}; }}

QPushButton[variant="icon"] {{
    background-color: {bg_surface};
    border: 1px solid {border};
    color: {text_secondary};
    padding: 0;
}}
QPushButton[variant="icon"]:hover {{ background-color: {bg_surface_alt}; }}

QPushButton[variant="iconPlain"] {{
    background-color: transparent;
    border: none;
    color: {text_secondary};
    padding: 0;
}}
QPushButton[variant="iconPlain"]:hover {{ color: {text_primary}; }}

QPushButton[variant="link"] {{
    background-color: transparent;
    border: none;
    color: {accent};
    font-weight: 600;
    padding: 2px 4px;
    text-align: left;
}}
QPushButton[variant="link"]:hover {{ color: {accent_hover}; }}

QCheckBox {{ spacing: 8px; color: {text_primary}; }}

QTableWidget {{
    background-color: {bg_surface};
    border: none;
    gridline-color: transparent;
    selection-background-color: {bg_surface_alt};
    selection-color: {text_primary};
    outline: none;
}}
QTableWidget::item {{
    border-bottom: 1px solid {border};
    padding: 0;
}}
QTableWidget::item:selected {{ background-color: {bg_surface_alt}; }}
QHeaderView::section {{
    background-color: {bg_surface_alt};
    color: {text_secondary};
    padding: 0 20px;
    border: none;
    border-bottom: 1px solid {border};
    font-size: 11px;
    font-weight: 600;
}}
QTableCornerButton::section {{ background-color: {bg_surface_alt}; border: none; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {border_input}; border-radius: 5px; min-height: 24px; }}
QScrollBar::handle:vertical:hover {{ background: {text_tertiary}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}

QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {border_input}; border-radius: 5px; min-width: 24px; }}
QScrollBar::handle:horizontal:hover {{ background: {text_tertiary}; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

QMenu {{
    background-color: {bg_surface};
    border: 1px solid {border};
    border-radius: 8px;
    padding: 4px;
}}
QMenu::item {{ padding: 6px 14px; border-radius: 6px; }}
QMenu::item:selected {{ background-color: {bg_surface_alt}; }}

QToolTip {{
    background-color: {sidebar};
    color: #FFFFFF;
    border: none;
    padding: 4px 8px;
    border-radius: 4px;
}}
"""


def _load_fonts() -> None:
    for file_name in _FONT_FILES:
        path = resource_path("fonts", file_name)
        if path.exists():
            QFontDatabase.addApplicationFont(str(path))


def _build_stylesheet() -> str:
    tokens = dict(COLORS)
    tokens["font_heading"] = FONT_HEADING
    tokens["font_body"] = FONT_BODY
    return _TEMPLATE.format(**tokens)


def apply_theme(app: QApplication) -> None:
    _load_fonts()
    app.setStyle("Fusion")
    app.setFont(QFont(FONT_BODY, 10))
    palette = app.palette()
    palette.setColor(QPalette.ColorRole.PlaceholderText, "#9B998E")
    app.setPalette(palette)
    app.setStyleSheet(_build_stylesheet())


def set_tone(widget: QWidget, tone: str) -> None:
    """Задаёт/меняет свойство "tone" (error/success/warn/ok/muted) у виджета.

    Обычный setProperty после первого показа виджета сам по себе не
    обновляет уже применённый стиль — нужно принудительно переприменить его.
    """
    widget.setProperty("tone", tone)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def style(widget: QWidget, css: str) -> None:
    """Аналог `widget.setStyleSheet(css)`, но всегда со селектором по objectName.

    `widget.setStyleSheet("background-color: X;")` без селектора Qt трактует
    как правило для этого виджета И ВСЕХ ЕГО ПОТОМКОВ (задокументированное
    поведение Qt Style Sheets — "голые" объявления наследуются дочерними
    виджетами так же, как палитра/шрифт), и такое правило, будучи заданным
    локально на виджете-контейнере, перекрывает даже более специфичные
    правила из QApplication.setStyleSheet() (`QPushButton[variant=...]` и
    т.п.) для тех же CSS-свойств — у кнопок/полей внутри такого контейнера
    пропадал фон/бордер. Оборачиваем правило в селектор по уникальному
    objectName, чтобы оно применялось только к этому виджету.
    """
    name = widget.objectName()
    if not name:
        name = f"tt{next(_STYLE_SEQ)}"
        widget.setObjectName(name)
    widget.setStyleSheet(f"#{name} {{ {css} }}")


def set_role(widget: QWidget, role: str) -> None:
    """Задаёт/меняет свойство "role" (h1/h2/label/meta-label/...) у виджета."""
    widget.setProperty("role", role)
    widget.style().unpolish(widget)
    widget.style().polish(widget)

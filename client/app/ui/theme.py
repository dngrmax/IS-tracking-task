"""Единая тема оформления клиента: нейтральная палитра с одним акцентным

цветом, светлый и тёмный варианты. Применяется один раз в main.py через
apply_theme(app) — Fusion-стиль (иначе часть QSS-правил native-стили просто
игнорируют) плюс общий QSS, собранный из токенов палитры. Тема переключается
живьём при смене системной цветовой схемы (Qt.colorSchemeChanged).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

_LIGHT: dict[str, str] = {
    "bg_app": "#f5f6f8",
    "bg_surface": "#ffffff",
    "bg_surface_alt": "#eef0f3",
    "border": "#d7dae0",
    "text_primary": "#1f2328",
    "text_secondary": "#6b7280",
    "text_disabled": "#a3a7ae",
    "accent": "#3b5bdb",
    "accent_hover": "#3249b8",
    "accent_pressed": "#2a3f9c",
    "accent_tint": "rgba(59, 91, 219, 0.14)",
    "danger": "#c0392b",
    "danger_tint": "rgba(192, 57, 43, 0.10)",
    "success": "#27632a",
    "warning": "#b8860b",
}

_DARK: dict[str, str] = {
    "bg_app": "#1c1d21",
    "bg_surface": "#25262b",
    "bg_surface_alt": "#2d2f35",
    "border": "#3a3c43",
    "text_primary": "#e7e8ea",
    "text_secondary": "#9a9ea7",
    "text_disabled": "#5b5e66",
    "accent": "#7b93f0",
    "accent_hover": "#8ba0f5",
    "accent_pressed": "#5f78d9",
    "accent_tint": "rgba(123, 147, 240, 0.18)",
    "danger": "#e0564a",
    "danger_tint": "rgba(224, 86, 74, 0.16)",
    "success": "#4caf50",
    "warning": "#d9a441",
}

_TEMPLATE = """
QMainWindow, QDialog, QWidget {{
    background-color: {bg_app};
    color: {text_primary};
    selection-background-color: {accent_tint};
    selection-color: {text_primary};
}}

QLabel {{
    background-color: transparent;
}}
QLabel#errorLabel {{
    color: {danger};
    font-weight: 500;
}}
QLabel[tone="error"] {{ color: {danger}; }}
QLabel[tone="success"] {{ color: {success}; }}
QLabel[tone="warn"] {{ color: {warning}; }}
QLabel[tone="ok"] {{ color: {success}; }}
QLabel[tone="muted"] {{ color: {text_secondary}; }}

QFrame[tone="accent-fill"] {{ background-color: {accent}; border-radius: 4px; }}
QFrame[tone="danger-fill"] {{ background-color: {danger}; border-radius: 4px; }}
QFrame[tone="neutral-fill"] {{
    background-color: {bg_surface_alt};
    border: 1px solid {border};
    border-radius: 4px;
}}

QLineEdit, QTextEdit, QComboBox, QDateTimeEdit {{
    background-color: {bg_surface};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 5px 8px;
    color: {text_primary};
}}
QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QDateTimeEdit:focus {{
    border: 1px solid {accent};
}}
QLineEdit:disabled, QTextEdit:disabled, QComboBox:disabled, QDateTimeEdit:disabled {{
    background-color: {bg_app};
    color: {text_disabled};
    border-color: {border};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox QAbstractItemView {{
    background-color: {bg_surface};
    border: 1px solid {border};
    selection-background-color: {accent_tint};
    selection-color: {text_primary};
    outline: none;
}}

QPushButton {{
    background-color: {bg_surface};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 6px 16px;
    color: {text_primary};
}}
QPushButton:hover {{ background-color: {bg_surface_alt}; }}
QPushButton:pressed {{ background-color: {border}; }}
QPushButton:disabled {{
    color: {text_disabled};
    background-color: {bg_app};
    border-color: {border};
}}

QPushButton[cta="true"] {{
    background-color: {accent};
    border: 1px solid {accent};
    color: #ffffff;
    font-weight: 600;
}}
QPushButton[cta="true"]:hover {{ background-color: {accent_hover}; border-color: {accent_hover}; }}
QPushButton[cta="true"]:pressed {{ background-color: {accent_pressed}; border-color: {accent_pressed}; }}
QPushButton[cta="true"]:disabled {{
    background-color: {bg_surface_alt};
    border-color: {border};
    color: {text_disabled};
}}

QPushButton[danger="true"] {{
    background-color: transparent;
    border: 1px solid {danger};
    color: {danger};
}}
QPushButton[danger="true"]:hover {{ background-color: {danger_tint}; }}
QPushButton[danger="true"]:pressed {{ background-color: {danger_tint}; }}
QPushButton[danger="true"]:disabled {{
    border-color: {border};
    color: {text_disabled};
}}

QCheckBox {{
    spacing: 8px;
    color: {text_primary};
}}

QTabWidget::pane {{
    border: none;
    border-top: 1px solid {border};
    top: -1px;
    background: {bg_app};
}}
QTabBar::tab {{
    background: transparent;
    color: {text_secondary};
    padding: 8px 18px;
    border-bottom: 2px solid transparent;
    margin-right: 4px;
}}
QTabBar::tab:selected {{
    color: {text_primary};
    border-bottom: 2px solid {accent};
    font-weight: 600;
}}
QTabBar::tab:hover:!selected {{ color: {text_primary}; }}

QTableWidget {{
    background-color: {bg_surface};
    alternate-background-color: {bg_surface};
    border: 1px solid {border};
    border-radius: 8px;
    gridline-color: {border};
    selection-background-color: {accent_tint};
    selection-color: {text_primary};
}}
QTableWidget::item {{ padding: 6px 8px; border: none; }}
QHeaderView::section {{
    background-color: {bg_surface_alt};
    color: {text_secondary};
    padding: 6px 8px;
    border: none;
    border-bottom: 1px solid {border};
    font-weight: 600;
}}
QTableCornerButton::section {{
    background-color: {bg_surface_alt};
    border: none;
}}

QStatusBar {{
    background-color: {bg_app};
    border-top: 1px solid {border};
    color: {text_secondary};
}}

QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {border};
    border-radius: 5px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{ background: {text_disabled}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}

QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {border};
    border-radius: 5px;
    min-width: 24px;
}}
QScrollBar::handle:horizontal:hover {{ background: {text_disabled}; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

QMenu {{
    background-color: {bg_surface};
    border: 1px solid {border};
}}
QMenu::item:selected {{ background-color: {accent_tint}; }}
"""


def _build_stylesheet(tokens: dict[str, str]) -> str:
    return _TEMPLATE.format(**tokens)


def _refresh(app: QApplication) -> None:
    scheme = app.styleHints().colorScheme()
    tokens = _DARK if scheme == Qt.ColorScheme.Dark else _LIGHT
    app.setStyleSheet(_build_stylesheet(tokens))


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    _refresh(app)
    app.styleHints().colorSchemeChanged.connect(lambda _scheme: _refresh(app))


def set_tone(widget: QWidget, tone: str) -> None:
    """Задаёт/меняет свойство "tone" (error/success/warn/ok/muted) у виджета.

    Обычный setProperty после первого показа виджета сам по себе не
    обновляет уже применённый стиль — нужно принудительно переприменить его.
    """
    widget.setProperty("tone", tone)
    widget.style().unpolish(widget)
    widget.style().polish(widget)

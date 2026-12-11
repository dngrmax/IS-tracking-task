import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="session", autouse=True)
def qt_application() -> QApplication:
    """Единое Qt-приложение для сигналов и тестов экранных форм."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app

import pytest
from PySide6.QtCore import QCoreApplication


@pytest.fixture(scope="session", autouse=True)
def qt_application() -> QCoreApplication:
    """QObject-сигналы (Session, WebSocketClient) требуют существующий Qt event loop object."""
    app = QCoreApplication.instance()
    if app is None:
        app = QCoreApplication([])
    return app

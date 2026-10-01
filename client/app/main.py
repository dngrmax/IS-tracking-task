"""Точка входа тонкого клиента.

Отвечает только за создание QApplication, композицию зависимостей
(AppContext) и переключение между окнами Login → Registration → Main
в зависимости от состояния сессии. Никакой бизнес-логики здесь нет.
"""

from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
from PySide6.QtWidgets import QApplication, QWidget

from app.core.app_context import AppContext
from app.core.config import settings
from app.models.dto import UserDto
from app.ui.login_window import LoginWindow
from app.ui.main_window import MainWindow
from app.ui.registration_window import RegistrationWindow
from app.ui.theme import apply_theme
from app.workers.network_worker import run_async

logger = logging.getLogger(__name__)


class AppController:
    """Управляет жизненным циклом окон Login/Registration/Main.

    Поток данных при запуске:
        startup -> GET /auth/me -> сессия валидна -> MainWindow
                                 -> сессии нет -> LoginWindow
    """

    def __init__(self, context: AppContext) -> None:
        self._context = context
        self._current_window: QWidget | None = None

    def start(self) -> None:
        run_async(
            self._context.thread_pool,
            self._context.auth_api.me,
            self._on_session_restored,
            lambda _exc: self._show_login(),
        )

    def _on_session_restored(self, result: object) -> None:
        if isinstance(result, UserDto):
            self._context.session.set_user(result)
            self._show_main(result)
        else:
            self._show_login()

    def _show_login(self) -> None:
        window = LoginWindow(self._context)
        window.login_succeeded.connect(self._on_login_succeeded)
        window.register_requested.connect(self._show_registration)
        self._replace_window(window)

    def _show_registration(self) -> None:
        window = RegistrationWindow(self._context)
        window.back_to_login_requested.connect(self._show_login)
        self._replace_window(window)

    def _on_login_succeeded(self, user: UserDto) -> None:
        self._context.session.set_user(user)
        self._show_main(user)

    def _show_main(self, user: UserDto) -> None:
        window = MainWindow(self._context, user)
        window.logout_finished.connect(self._show_login)
        self._replace_window(window)

    def _replace_window(self, window: QWidget) -> None:
        old_window = self._current_window
        self._current_window = window
        window.show()
        if old_window is not None:
            old_window.close()
            old_window.deleteLater()


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )


def _install_qt_translations(app: QApplication) -> None:
    """Русифицирует стандартные элементы Qt: кнопки QDialogButtonBox
    (Save/Cancel), QInputDialog (OK/Cancel), QMessageBox (Yes/No).

    Без переводчика Qt показывает их подписи по-английски независимо от
    языка остального интерфейса. Если файл перевода не найден (например,
    в урезанной сборке), клиент продолжает работать с английскими подписями.
    """
    translator = QTranslator(app)
    translations_path = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if translator.load(QLocale(QLocale.Language.Russian), "qtbase", "_", translations_path):
        app.installTranslator(translator)
    else:
        logger.warning("Не найден перевод Qt (qtbase_ru) в %s", translations_path)


def main() -> int:
    _configure_logging()
    logger.info("Запуск клиента, API=%s WS=%s", settings.api_base_url, settings.ws_base_url)

    app = QApplication(sys.argv)
    app.setApplicationName("Учёт выполнения задач")
    app.setQuitOnLastWindowClosed(True)
    _install_qt_translations(app)
    apply_theme(app)

    context = AppContext.create(settings)
    controller = AppController(context)
    controller.start()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

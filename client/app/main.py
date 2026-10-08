"""Точка входа тонкого клиента.

Отвечает только за создание QApplication, композицию зависимостей
(AppContext) и переключение между окнами ServerConnection → Login →
Registration → Main в зависимости от сохранённого адреса сервера и
состояния сессии. Никакой бизнес-логики здесь нет.
"""

from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QLibraryInfo, QLocale, QThreadPool, QTranslator
from PySide6.QtWidgets import QApplication, QDialog, QWidget

from app.core.app_context import AppContext
from app.core.config import Settings, settings
from app.core.connection_store import load_server_url, save_server_url, with_server_url
from app.core.exceptions import ApiError
from app.models.dto import UserDto
from app.ui.login_window import LoginWindow
from app.ui.main_window import MainWindow
from app.ui.registration_window import RegistrationWindow
from app.ui.server_connection_dialog import ServerConnectionDialog
from app.ui.theme import apply_theme
from app.workers.network_worker import run_async

logger = logging.getLogger(__name__)


class AppController:
    """Управляет жизненным циклом окон ServerConnection/Login/Registration/Main.

    Поток данных при запуске:
        startup -> адрес сервера сохранён? -> нет -> окно «Подключение к серверу»
                                                     -> «Отмена» -> выход из приложения
                -> сохранённая cookie? -> GET /auth/me -> сессия валидна -> MainWindow
                                                        -> 401/403 -> файл удаляется -> LoginWindow
                -> файла нет -> LoginWindow
    """

    def __init__(self, base_settings: Settings) -> None:
        # Настройки из .env; адрес сервера в них подменяется выбранным в окне
        # подключения, поэтому AppContext пересоздаётся при смене сервера.
        self._base_settings = base_settings
        self._context: AppContext | None = None
        self._current_window: QWidget | None = None

    def start(self) -> bool:
        """False — пользователь отказался указывать адрес сервера, запускать нечего."""
        server_url = load_server_url(self._base_settings.connection_file)
        if server_url is None:
            server_url = self._ask_server_url(self._base_settings.api_base_url)
            if server_url is None:
                return False
            save_server_url(self._base_settings.connection_file, server_url)

        self._context = AppContext.create(with_server_url(self._base_settings, server_url))
        logger.info(
            "Сервер: API=%s WS=%s",
            self._context.settings.api_base_url,
            self._context.settings.ws_base_url,
        )
        if not self._context.http_client.restore_session():
            self._show_login()
            return
        run_async(
            self._context.thread_pool,
            self._context.auth_api.me,
            self._on_session_restored,
            self._on_session_restore_failed,
        )
        return True

    def _ask_server_url(self, initial_url: str) -> str | None:
        dialog = ServerConnectionDialog(
            self._base_settings, initial_url, QThreadPool.globalInstance(), self._current_window
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.server_url()

    def _change_server(self) -> None:
        current_url = self._context.settings.api_base_url
        server_url = self._ask_server_url(current_url)
        if server_url is None or server_url == current_url:
            return
        save_server_url(self._base_settings.connection_file, server_url)
        # Cookie выдана прежним сервером и для нового бесполезна — забываем её
        # вместе с файлом сессии, чтобы не отправлять чужому серверу.
        self._context.ws_client.stop()
        self._context.http_client.clear_session()
        self._context.ws_client.deleteLater()
        self._context = AppContext.create(with_server_url(self._base_settings, server_url))
        logger.info("Сервер изменён: API=%s", server_url)
        self._show_login()

    def _on_session_restore_failed(self, exc: Exception) -> None:
        # Сохранённая сессия недействительна (истекла, пользователь деактивирован) —
        # забываем её. При сетевой ошибке файл оставляем: сервер может быть временно недоступен.
        if isinstance(exc, ApiError) and exc.status_code in (401, 403):
            self._context.http_client.clear_session()
        self._show_login()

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
        window.server_change_requested.connect(self._change_server)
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
    logger.info("Запуск клиента")

    app = QApplication(sys.argv)
    app.setApplicationName("Учёт выполнения задач")
    app.setQuitOnLastWindowClosed(True)
    _install_qt_translations(app)
    apply_theme(app)

    controller = AppController(settings)
    if not controller.start():
        return 0

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

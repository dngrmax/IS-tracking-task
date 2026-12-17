"""Точка входа тонкого клиента.

Отвечает только за создание QApplication, композицию зависимостей
(AppContext) и переключение между окнами ServerConnection → Login →
Registration → Main в зависимости от сохранённого адреса сервера и
состояния сессии. Никакой бизнес-логики здесь нет.
"""

from __future__ import annotations

import logging
import sys
import time

from PySide6.QtCore import QLibraryInfo, QLocale, QThreadPool, QTranslator, QTimer, QObject, Slot
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QWidget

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
from app.websocket.client import WebSocketClient
from app.workers.network_worker import run_async

logger = logging.getLogger(__name__)


class AppController(QObject):
    """Управляет жизненным циклом окон ServerConnection/Login/Registration/Main.

    Поток данных при запуске:
        startup -> адрес сервера сохранён? -> нет -> окно «Подключение к серверу»
                                                     -> «Отмена» -> выход из приложения
                -> сохранённая cookie? -> GET /auth/me -> сессия валидна -> MainWindow
                                                        -> 401/403 -> файл удаляется -> LoginWindow
                -> файла нет -> LoginWindow
    """

    def __init__(self, base_settings: Settings) -> None:
        super().__init__()
        # Настройки из .env; адрес сервера в них подменяется выбранным в окне
        # подключения, поэтому AppContext пересоздаётся при смене сервера.
        self._base_settings = base_settings
        self._context: AppContext | None = None
        self._current_window: QWidget | None = None
        self._expiry_timer = QTimer(self)
        self._expiry_timer.setSingleShot(True)
        self._expiry_timer.timeout.connect(self._on_expiry_timer)
        self._expiry_handled = False
        self._logging_out = False

    def start(self) -> bool:
        """False — пользователь отказался указывать адрес сервера, запускать нечего."""
        server_url = load_server_url(self._base_settings.connection_file)
        if server_url is None:
            server_url = self._ask_server_url(self._base_settings.api_base_url)
            if server_url is None:
                return False
            save_server_url(self._base_settings.connection_file, server_url)

        self._context = AppContext.create(with_server_url(self._base_settings, server_url))
        self._connect_context_signals(self._context)
        logger.info(
            "Сервер: API=%s WS=%s",
            self._context.settings.api_base_url,
            self._context.settings.ws_base_url,
        )
        if not self._context.http_client.restore_session():
            self._show_login()
            return True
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
        self._expiry_timer.stop()
        old_context = self._context
        old_context.session.unauthorized.disconnect(self._on_unauthorized)
        old_context.ws_client.session_expired.disconnect(self._expire_session)
        old_context.ws_client.authentication_required.disconnect(self._probe_websocket_session)
        save_server_url(self._base_settings.connection_file, server_url)
        # Cookie выдана прежним сервером и для нового бесполезна — забываем её
        # вместе с файлом сессии, чтобы не отправлять чужому серверу.
        self._context.ws_client.stop()
        self._context.http_client.clear_session()
        self._context.ws_client.deleteLater()
        self._context = AppContext.create(with_server_url(self._base_settings, server_url))
        self._connect_context_signals(self._context)
        logger.info("Сервер изменён: API=%s", server_url)
        self._show_login()

    def _connect_context_signals(self, context: AppContext) -> None:
        context.session.unauthorized.connect(self._on_unauthorized)
        context.ws_client.session_expired.connect(self._expire_session)
        context.ws_client.authentication_required.connect(self._probe_websocket_session)

    def _on_session_restore_failed(self, exc: Exception) -> None:
        # Сохранённая сессия недействительна (истекла, пользователь деактивирован) —
        # забываем её. При сетевой ошибке файл оставляем: сервер может быть временно недоступен.
        if isinstance(exc, ApiError) and exc.status_code in (401, 403):
            self._context.http_client.clear_session()
        self._show_login()

    def _on_session_restored(self, result: object) -> None:
        if isinstance(result, UserDto):
            self._expiry_handled = False
            self._context.session.set_user(result)
            self._arm_expiry_timer()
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
        self._logging_out = False
        self._expiry_handled = False
        self._context.session.set_user(user)
        self._arm_expiry_timer()
        self._show_main(user)

    def _show_main(self, user: UserDto) -> None:
        window = MainWindow(self._context, user)
        window.logout_started.connect(self._on_logout_started)
        window.logout_finished.connect(self._on_logout_finished)
        window.session_invalidated.connect(self._on_account_changed)
        self._replace_window(window)

    @Slot(str)
    def _on_account_changed(self, message: str) -> None:
        self._expire_session(4403, message)

    @Slot()
    def _on_logout_started(self) -> None:
        self._logging_out = True
        self._expiry_timer.stop()

    @Slot()
    def _on_logout_finished(self) -> None:
        self._expiry_timer.stop()
        self._expiry_handled = False
        self._logging_out = False
        self._show_login()

    def _arm_expiry_timer(self) -> None:
        expires = self._context.http_client.cookie_expiry()
        self._expiry_timer.stop()
        if expires is not None:
            # QTimer принимает интервал в миллисекундах со знаком длиной 32 бита.
            remaining_ms = max(1, int((expires - time.time()) * 1000))
            self._expiry_timer.start(min(remaining_ms, 2_147_483_647))

    @Slot()
    def _on_expiry_timer(self) -> None:
        expires = self._context.http_client.cookie_expiry() if self._context else None
        if expires is None or not self._context.session.is_authenticated:
            return
        if expires > time.time():
            self._arm_expiry_timer()
            return
        self._expire_session()

    @Slot(object, str, str, int)
    def _on_unauthorized(self, source: object, path: str, cookie: str, generation: int) -> None:
        if self._context is None or source is not self._context.session:
            return
        if path == "/auth/login" or self._logging_out or not self._context.session.is_authenticated:
            return
        current = self._context.http_client.cookie_value("access_token") or ""
        if (
            not cookie
            or generation != self._context.http_client.generation
            or (current and cookie != current)
        ):
            return
        self._expire_session()

    def _probe_websocket_session(self) -> None:
        if self._context is None:
            return
        source = self.sender()
        if isinstance(source, WebSocketClient) and source is not self._context.ws_client:
            return
        if not self._context.session.is_authenticated:
            return
        cookie = self._context.http_client.cookie_value("access_token")
        if not cookie:
            self._expire_session()
            return
        context = self._context
        generation = context.http_client.generation
        def same_session() -> bool:
            return (
                self._context is context
                and context.session.is_authenticated
                and context.http_client.generation == generation
            )
        def current() -> bool:
            return same_session() and context.http_client.cookie_value("access_token") == cookie
        def success(user: object) -> None:
            if isinstance(user, UserDto) and current():
                context.ws_client.resume_after_authentication_probe(cookie)
        def failed(exc: Exception) -> None:
            if not same_session():
                return
            if isinstance(exc, ApiError) and exc.status_code in (401, 403):
                self._expire_session()
            elif current():
                context.ws_client.resume_after_authentication_probe(cookie)
        run_async(context.thread_pool, context.auth_api.me, success, failed)

    @Slot(int)
    def _expire_session(self, close_code: int = 4401, detail: str | None = None) -> None:
        source = self.sender()
        if isinstance(source, WebSocketClient) and self._context is not None and source is not self._context.ws_client:
            return
        if self._expiry_handled or self._logging_out or self._context is None or not self._context.session.is_authenticated:
            return
        self._expiry_handled = True
        self._expiry_timer.stop()
        self._context.ws_client.stop()
        self._context.http_client.clear_session()
        self._context.session.clear()
        message = detail or (
            "Срок действия сессии истёк. Войдите снова."
            if close_code == 4401 else "Сессия завершена. Войдите снова."
        )
        QMessageBox.information(self._current_window, "Сессия завершена", message)
        self._show_login()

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
    # Названия месяцев и дней недели QCalendarWidget берёт из локали,
    # а не из qtbase_ru. Язык приложения не зависит от языка ОС.
    QLocale.setDefault(QLocale(QLocale.Language.Russian))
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

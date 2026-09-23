"""Главное окно: боковая навигация + верхняя панель + стек экранов.

Композиционный корень для подключения сигналов WebSocketClient к
конкретным виджетам (TasksWidget, UsersWidget) — сам WebSocketClient
ничего не знает про QWidget.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QMainWindow, QStackedWidget, QVBoxLayout, QWidget

from app.api.auth_api import SESSION_COOKIE_NAME
from app.core.app_context import AppContext
from app.models.dto import RoleCode, UserDto
from app.ui.sidebar import Sidebar
from app.ui.tasks.tasks_widget import TasksWidget
from app.ui.teams.my_team_widget import MyTeamWidget
from app.ui.teams.teams_widget import TeamsWidget
from app.ui.theme import COLORS, style
from app.ui.topbar import TopBar
from app.ui.users.users_widget import UsersWidget
from app.workers.network_worker import run_async

_TITLES = {"tasks": "Задачи", "teams": "Команды", "users": "Пользователи"}


class MainWindow(QMainWindow):
    logout_finished = Signal()

    def __init__(self, context: AppContext, user: UserDto, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self._user = user
        self.setWindowTitle("Учёт выполнения задач")
        self.resize(1440, 900)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        style(self, f"background-color: {COLORS['bg_app']};")

        self._users_widget: UsersWidget | None = None
        self._build_ui()
        self._connect_websocket()
        self._start_websocket()

    def _build_ui(self) -> None:
        is_admin = self._user.role.code == RoleCode.ADMIN
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._sidebar = Sidebar(show_users=is_admin)
        self._sidebar.navigate_requested.connect(self._on_navigate)
        root.addWidget(self._sidebar)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        self._topbar = TopBar(self._user)
        self._topbar.logout_requested.connect(self._on_logout)
        content_layout.addWidget(self._topbar)

        self._stack = QStackedWidget()
        content_layout.addWidget(self._stack, stretch=1)
        root.addWidget(content, stretch=1)

        self._tasks_widget = TasksWidget(self._context, self._user)
        self._stack.addWidget(self._tasks_widget)

        if is_admin:
            self._users_widget = UsersWidget(self._context)
            teams_page: QWidget = TeamsWidget(self._context)
        else:
            teams_page = MyTeamWidget(self._context, self._user)
        self._teams_page = teams_page
        self._stack.addWidget(self._teams_page)

        if self._users_widget is not None:
            self._stack.addWidget(self._users_widget)

        self.setCentralWidget(central)
        self.statusBar().hide()

        self._sidebar.set_active("tasks")
        self._topbar.set_title(_TITLES["tasks"])

    def _on_navigate(self, key: str) -> None:
        self._topbar.set_title(_TITLES.get(key, ""))
        if key == "tasks":
            self._stack.setCurrentWidget(self._tasks_widget)
        elif key == "teams":
            self._stack.setCurrentWidget(self._teams_page)
        elif key == "users" and self._users_widget is not None:
            self._stack.setCurrentWidget(self._users_widget)

    def _connect_websocket(self) -> None:
        """Подключается к сигналам общего (пережившего logout/login) WebSocketClient.

        Важно использовать настоящие bound methods `self`, а не лямбды: `ws_client`
        — это один и тот же долгоживущий объект в AppContext на весь процесс, а
        MainWindow пересоздаётся при каждом входе. Qt автоматически отключает
        соединение, когда QObject-получатель (то есть это MainWindow) уничтожается
        — но только если получатель зарегистрирован как настоящий слот (bound
        method), а не как замыкание лямбды поверх self. С лямбдой соединение
        осталось бы висеть на ws_client и после закрытия окна, а при следующем
        событии обратилось бы к уже удалённому QLabel — именно так проявлялся
        баг "logout иногда вылетает".
        """
        ws = self._context.ws_client
        ws.connected.connect(self._on_ws_connected)
        ws.disconnected.connect(self._on_ws_disconnected)
        ws.connection_error.connect(self._on_ws_connection_error)
        ws.task_event.connect(self._tasks_widget.handle_task_event)
        if self._users_widget is not None:
            ws.user_event.connect(self._users_widget.handle_user_event)

    def _on_ws_connected(self) -> None:
        self._topbar.set_connection_state("ok")

    def _on_ws_disconnected(self) -> None:
        self._topbar.set_connection_state("warn")

    def _on_ws_connection_error(self, message: str) -> None:
        self._topbar.set_connection_error(message)

    def _start_websocket(self) -> None:
        token = self._context.http_client.cookie_value(SESSION_COOKIE_NAME)
        if token is not None:
            self._context.ws_client.start(token)

    def _on_logout(self) -> None:
        self.setEnabled(False)
        run_async(
            self._context.thread_pool,
            self._context.auth_api.logout,
            lambda _result: self._finish_logout(),
            lambda _exc: self._finish_logout(),
        )

    def _finish_logout(self) -> None:
        self._context.ws_client.stop()
        self._context.session.clear()
        self.setEnabled(True)
        self.logout_finished.emit()

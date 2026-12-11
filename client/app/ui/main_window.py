"""Главное окно: верхняя панель (пользователь/выход), вкладки, индикатор

состояния WebSocket-соединения в статус-баре. Композиционный корень для
подключения сигналов WebSocketClient к конкретным виджетам (TasksWidget,
UsersWidget) — сам WebSocketClient ничего не знает про QWidget.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.api.auth_api import SESSION_COOKIE_NAME
from app.core.app_context import AppContext
from app.models.dto import RoleCode, UserDto
from app.ui.statistics.admin_statistics_widget import AdminStatisticsWidget
from app.ui.statistics.team_lead_statistics_widget import TeamLeadStatisticsWidget
from app.ui.statistics.worker_statistics_widget import WorkerStatisticsWidget
from app.ui.tasks.tasks_widget import TasksWidget
from app.ui.teams.my_team_widget import MyTeamWidget
from app.ui.teams.teams_widget import TeamsWidget
from app.ui.theme import set_tone
from app.ui.users.users_widget import UsersWidget
from app.websocket.events import UserEvent
from app.workers.network_worker import run_async


class MainWindow(QMainWindow):
    logout_started = Signal()
    logout_finished = Signal()
    session_invalidated = Signal(str)

    def __init__(self, context: AppContext, user: UserDto, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self._user = user
        self.setWindowTitle("Учёт выполнения задач")
        self.resize(1280, 720)
        self.setMinimumSize(1024, 600)

        self._users_widget: UsersWidget | None = None
        self._build_ui()
        self._connect_websocket()
        self._start_websocket()

    def _build_ui(self) -> None:
        central = QWidget()
        layout = QVBoxLayout(central)

        top_bar = QHBoxLayout()
        top_bar.addWidget(QLabel(f"<b>{self._user.login}</b> ({self._user.role.name})"))
        top_bar.addStretch()
        logout_button = QPushButton("Выход")
        logout_button.clicked.connect(self._on_logout)
        top_bar.addWidget(logout_button)
        layout.addLayout(top_bar)

        tabs = QTabWidget()
        self._tasks_widget = TasksWidget(self._context, self._user)
        tabs.addTab(self._tasks_widget, "Задачи")

        if self._user.role.code == RoleCode.ADMIN:
            self._users_widget = UsersWidget(self._context)
            tabs.addTab(self._users_widget, "Пользователи")
            tabs.addTab(TeamsWidget(self._context), "Команды")
        else:
            tabs.addTab(MyTeamWidget(self._context, self._user), "Команда")

        self._statistics_widget = self._build_statistics_widget()
        tabs.addTab(self._statistics_widget, "Статистика")

        layout.addWidget(tabs)
        self.setCentralWidget(central)

        self._connection_label = QLabel("Соединение: —")
        self.statusBar().addPermanentWidget(self._connection_label)

    def _build_statistics_widget(
        self,
    ) -> WorkerStatisticsWidget | TeamLeadStatisticsWidget | AdminStatisticsWidget:
        if self._user.role.code == RoleCode.ADMIN:
            return AdminStatisticsWidget(self._context)
        if self._user.role.code == RoleCode.TEAM_LEAD:
            return TeamLeadStatisticsWidget(self._context)
        return WorkerStatisticsWidget(self._context)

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
        ws.task_event.connect(self._on_task_event_for_statistics)
        ws.user_event.connect(self._on_user_event)

    def _on_task_event_for_statistics(self, _event: object) -> None:
        """Раздел 16 требований: WS-событие о задаче не несёт готовую статистику,

        клиент просто считает текущие цифры устаревшими и перезапрашивает их
        (StatisticsWidget.refresh) — без дублирования расчётов на клиенте.
        """
        self._statistics_widget.on_tasks_changed()

    def _on_user_event(self, event: UserEvent) -> None:
        if self._users_widget is not None:
            self._users_widget.handle_user_event(event)
        if event.user.id != self._user.id:
            return
        if not event.user.is_active:
            message = "Ваша учётная запись деактивирована администратором."
        elif event.user.role.code != self._user.role.code:
            message = (
                f"Администратор изменил вашу роль на «{event.user.role.name}». "
                "Войдите снова, чтобы продолжить работу."
            )
        else:
            return
        # Набор вкладок и прав зависит от роли. Контроллер завершит сессию
        # через общий путь, чтобы закрытие WS не показало второе уведомление.
        self._context.ws_client.stop()
        self.session_invalidated.emit(message)

    def _on_ws_connected(self) -> None:
        self._connection_label.setText("Соединение: подключено")
        set_tone(self._connection_label, "ok")

    def _on_ws_disconnected(self) -> None:
        self._connection_label.setText("Соединение: переподключение...")
        set_tone(self._connection_label, "warn")

    def _on_ws_connection_error(self, message: str) -> None:
        self._connection_label.setText(f"Соединение: ошибка ({message})")
        set_tone(self._connection_label, "error")

    def _start_websocket(self) -> None:
        token = self._context.http_client.cookie_value(SESSION_COOKIE_NAME)
        if token is not None:
            self._context.ws_client.start(token)

    def _disconnect_websocket(self) -> None:
        """События, пришедшие во время выхода, уже не должны запускать запросы:
        cookie вот-вот будет очищена, и они закончились бы ошибкой 401.
        """
        ws = self._context.ws_client
        for signal, slot in (
            (ws.connected, self._on_ws_connected),
            (ws.disconnected, self._on_ws_disconnected),
            (ws.connection_error, self._on_ws_connection_error),
            (ws.task_event, self._tasks_widget.handle_task_event),
            (ws.task_event, self._on_task_event_for_statistics),
            (ws.user_event, self._on_user_event),
        ):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass  # уже отключено

    def _on_logout(self) -> None:
        self.logout_started.emit()
        self._disconnect_websocket()
        self._context.ws_client.stop()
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

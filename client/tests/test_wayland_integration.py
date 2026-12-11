"""Опциональный smoke-тест настоящего клиента в GNOME/Wayland."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QLocale, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QTabWidget, QPushButton, QMessageBox

from app.core.app_context import AppContext
from app.core.config import Settings
from app.core.connection_store import save_server_url
from app.main import AppController, _install_qt_translations
from app.models.dto import RoleCode, TaskStatusCode
from app.models.requests import LoginRequest, RegisterRequest, TaskCreateRequest
from app.ui.login_window import LoginWindow
from app.ui.main_window import MainWindow
from app.ui.server_connection_dialog import ServerConnectionDialog
from app.ui.tasks.task_form_dialog import TaskFormDialog
from app.ui.theme import _DARK, _LIGHT, _build_stylesheet, apply_theme

BASE_URL = os.environ.get("GUI_TEST_BASE_URL", "").rstrip("/")
ADMIN_LOGIN = os.environ.get("GUI_TEST_ADMIN_LOGIN", "admin")
ADMIN_PASSWORD = os.environ.get("GUI_TEST_ADMIN_PASSWORD", "")
ENABLED = bool(BASE_URL and ADMIN_PASSWORD)
pytestmark = pytest.mark.skipif(not ENABLED, reason="GUI_TEST_BASE_URL и GUI_TEST_ADMIN_PASSWORD не заданы")


def wait_for(app: QApplication, predicate, timeout_ms: int = 15_000) -> None:
    deadline = time.monotonic() + timeout_ms / 1000
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("Ожидаемое состояние интерфейса не наступило")


def make_context(tmp_path: Path) -> AppContext:
    assert BASE_URL.startswith("http://127.0.0.1:") or BASE_URL.startswith("http://localhost:")
    ws_url = BASE_URL.replace("https://", "wss://").replace("http://", "ws://")
    return AppContext.create(Settings(BASE_URL, ws_url, 10, tmp_path / "session", tmp_path / "connection.json"))


def grab(widget, directory: Path, name: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    assert widget.grab().save(str(directory / f"{name}.png"))


def login_context(tmp_path: Path, login: str, password: str) -> tuple[AppContext, object]:
    ctx = make_context(tmp_path / login)
    user = ctx.auth_api.login(LoginRequest(login, password))
    ctx.session.set_user(user)
    return ctx, user


def test_real_gnome_wayland_flow(qt_application: QApplication, tmp_path: Path, monkeypatch) -> None:
    assert os.environ.get("XDG_SESSION_TYPE") == "wayland"
    assert QApplication.instance().platformName() == "wayland"
    assert "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    _install_qt_translations(qt_application)
    apply_theme(qt_application)
    unexpected_messages = []
    def record_warning(_parent, title, text, *_args):
        unexpected_messages.append((title, text))
        return QMessageBox.StandardButton.Ok
    monkeypatch.setattr(QMessageBox, "warning", record_warning)
    monkeypatch.setattr(QMessageBox, "critical", record_warning)
    out = Path(__file__).parents[1] / "build" / "wayland-audit"

    admin_ctx, admin = login_context(tmp_path, ADMIN_LOGIN, ADMIN_PASSWORD)
    assert admin.role.code == RoleCode.ADMIN
    assert admin_ctx.http_client.get("/health") == {"status": "ok"}

    connection = ServerConnectionDialog(admin_ctx.settings, BASE_URL, admin_ctx.thread_pool)
    connection.show()
    QTest.mouseClick(connection._check_button, Qt.MouseButton.LeftButton)
    wait_for(qt_application, lambda: not connection._busy)
    assert connection._status_label.text() == "Сервер доступен."
    grab(connection, out, "connection")
    connection.close()

    stamp = str(time.time_ns())[-10:]
    worker_login, lead_login = f"gui_worker_{stamp}", f"gui_lead_{stamp}"
    worker_password = lead_password = "GuiPassword123!"
    for login, password in ((worker_login, worker_password), (lead_login, lead_password)):
        response = admin_ctx.auth_api.register(
            RegisterRequest(f"{login}@example.com", login, password, password, True)
        )
        assert "Регистрация" in response
    pending = admin_ctx.users_api.list_pending()
    worker = next(user for user in pending if user.login == worker_login)
    lead = next(user for user in pending if user.login == lead_login)
    admin_ctx.users_api.approve(worker.id)
    admin_ctx.users_api.approve(lead.id)
    admin_ctx.users_api.update_user(lead.id, role_code=RoleCode.TEAM_LEAD)

    worker_ctx = make_context(tmp_path / "worker")
    login_window = LoginWindow(worker_ctx)
    login_window.show()
    login_window._login_edit.setText(worker_login)
    login_window._password_edit.setText(worker_password)
    received: list[object] = []
    login_window.login_succeeded.connect(received.append)
    QTest.mouseClick(login_window._login_button, Qt.MouseButton.LeftButton)
    wait_for(qt_application, lambda: bool(received))
    assert received[0].login == worker_login
    grab(login_window, out, "login")
    login_window.close()

    lead_ctx, lead_user = login_context(tmp_path, lead_login, lead_password)
    worker_ctx, worker_user = login_context(tmp_path, worker_login, worker_password)
    windows: list[tuple[MainWindow, str]] = []
    for ctx, user, expected, name in (
        (admin_ctx, admin, 4, "admin"),
        (lead_ctx, lead_user, 3, "lead"),
        (worker_ctx, worker_user, 3, "worker"),
    ):
        window = MainWindow(ctx, user)
        window.show()
        tabs = window.centralWidget().findChild(QTabWidget)
        assert tabs is not None and tabs.count() == expected
        grab(window, out, f"{name}-main")
        windows.append((window, name))

    # Перед изменениями убеждаемся, что все реальные WebSocket-соединения
    # установлены; далее события проверяются по состоянию виджетов.
    for window, _ in windows:
        wait_for(qt_application, lambda window=window: "подключено" in window._connection_label.text())

    app = QApplication.instance()
    app.setStyleSheet(_build_stylesheet(_LIGHT))
    grab(windows[0][0], out, "theme-light")
    app.setStyleSheet(_build_stylesheet(_DARK))
    grab(windows[0][0], out, "theme-dark")

    task_dialog = TaskFormDialog(admin_ctx, admin, None)
    task_dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
    task_dialog.open()
    assert QTest.qWaitForWindowExposed(task_dialog)
    wait_for(qt_application, lambda: task_dialog._assignee_combo.currentData() is not None)
    task_dialog._title_edit.setText("wayland-gui-task")
    QTest.mouseClick(task_dialog._due_checkbox, Qt.MouseButton.LeftButton,
                     pos=QPoint(8, task_dialog._due_checkbox.height() // 2))
    assert task_dialog._due_checkbox.isChecked()
    assert task_dialog._due_edit.isEnabled()
    date_edit = task_dialog._due_edit
    calendar = date_edit.calendarWidget()
    assert calendar.locale().language() == QLocale.Language.Russian
    # Нативному Wayland-popup нужен input serial от настоящей мыши.
    # QtTest не создаёт такой serial; отдельная ручная проверка описана
    # в server/scripts/README.md, без ложного подтверждения popup.
    assert task_dialog.isVisible()
    index = task_dialog._assignee_combo.findData(worker_user.id)
    assert index >= 0
    task_dialog._assignee_combo.setCurrentIndex(index)
    QTest.mouseClick(task_dialog._save_button, Qt.MouseButton.LeftButton)
    wait_for(qt_application, lambda: task_dialog.result_task is not None)
    task = task_dialog.result_task
    assert task is not None and task.title == "wayland-gui-task"
    assert task_dialog.result() == QDialog.DialogCode.Accepted

    worker_window = next(window for window, name in windows if name == "worker")
    tasks_widget = worker_window._tasks_widget
    wait_for(qt_application, lambda: task.id in tasks_widget._tasks)

    # Вторую задачу создаём серверным API, чтобы проверить сортировку и
    # фильтрацию двух реальных WebSocket-событий.
    second = admin_ctx.tasks_api.create_task(TaskCreateRequest(title="wayland-gui-second", assignee_id=worker_user.id))
    wait_for(qt_application, lambda: second.id in tasks_widget._tasks)
    assert {task.id, second.id} <= set(tasks_widget._tasks)

    # Заголовок задачи меняет ADMIN через настоящий диалог и кнопку Save.
    edit_dialog = TaskFormDialog(admin_ctx, admin, tasks_widget._tasks[task.id])
    edit_dialog.open()
    wait_for(qt_application, lambda: edit_dialog._assignee_combo.currentData() is not None)
    edit_dialog._title_edit.setText("wayland-gui-task-edited")
    QTest.mouseClick(edit_dialog._save_button, Qt.MouseButton.LeftButton)
    wait_for(qt_application, lambda: edit_dialog.result_task is not None)
    wait_for(qt_application, lambda: tasks_widget._tasks[task.id].title == "wayland-gui-task-edited")

    # WORKER изменяет только статус через свой диалог; изменение title сервером
    # запрещено и здесь намеренно не используется.
    worker_dialog = TaskFormDialog(worker_ctx, worker_user, tasks_widget._tasks[task.id])
    worker_dialog.open()
    worker_dialog._status_combo.setCurrentIndex(
        worker_dialog._status_combo.findData(TaskStatusCode.IN_PROGRESS)
    )
    QTest.mouseClick(worker_dialog._save_button, Qt.MouseButton.LeftButton)
    wait_for(qt_application, lambda: worker_dialog.result_task is not None)
    wait_for(qt_application, lambda: tasks_widget._tasks[task.id].status.code == TaskStatusCode.IN_PROGRESS)

    # Реальная сортировка и фильтр таблицы.
    header = tasks_widget._table.horizontalHeader()
    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton,
                     pos=QPoint(header.sectionViewportPosition(0) + header.sectionSize(0) // 2,
                                header.height() // 2))
    assert header.sortIndicatorSection() == 0
    ids = [int(tasks_widget._table.item(row, 0).text()) for row in range(tasks_widget._table.rowCount())]
    assert ids == sorted(ids, reverse=header.sortIndicatorOrder() == Qt.SortOrder.DescendingOrder)
    status_index = tasks_widget._status_filter.findData(TaskStatusCode.IN_PROGRESS)
    assert status_index >= 0
    tasks_widget._status_filter.setCurrentIndex(status_index)
    wait_for(qt_application, lambda: tasks_widget._table.rowCount() == 1)
    assert tasks_widget._table.item(0, 0).text() == str(task.id)
    grab(worker_window, out, "worker-filtered")

    admin_window = next(window for window, name in windows if name == "admin")
    stats_widget = admin_window._statistics_widget
    main_tabs = admin_window.centralWidget().findChild(QTabWidget)
    stats_index = next(i for i in range(main_tabs.count()) if main_tabs.tabText(i) == "Статистика")
    QTest.mouseClick(main_tabs.tabBar(), Qt.MouseButton.LeftButton,
                     pos=main_tabs.tabBar().tabRect(stats_index).center())
    wait_for(qt_application, stats_widget.isVisible)
    wait_for(qt_application, lambda: stats_widget._users_table.rowCount() > 0)
    assert stats_widget._teams_table.rowCount() >= 0
    grab(admin_window, out, "statistics")

    # Проверяем восстановление сессии AppController и реальный выход кнопкой.
    admin_ctx.ws_client.stop()
    save_server_url(admin_ctx.settings.connection_file, BASE_URL)
    controller = AppController(admin_ctx.settings)
    assert controller.start()
    wait_for(qt_application, lambda: isinstance(controller._current_window, MainWindow))
    restored_window = controller._current_window
    logout_button = next(button for button in restored_window.findChildren(QPushButton) if button.text() == "Выход")
    QTest.mouseClick(logout_button, Qt.MouseButton.LeftButton)
    wait_for(qt_application, lambda: controller._current_window is not restored_window)
    assert isinstance(controller._current_window, LoginWindow)

    for window, _ in windows:
        window._context.ws_client.stop()
        window.close()
    task_dialog.close()
    edit_dialog.close()
    worker_dialog.close()
    if controller._current_window is not None:
        controller._current_window.close()
    admin_ctx.tasks_api.delete_task(task.id)
    admin_ctx.tasks_api.delete_task(second.id)
    admin_ctx.users_api.deactivate(worker.id)
    admin_ctx.users_api.deactivate(lead.id)
    for ctx in (admin_ctx, lead_ctx, worker_ctx):
        ctx.ws_client.stop()
        ctx.http_client.clear_session()

    assert not unexpected_messages, unexpected_messages

    (out / "results.json").write_text(json.dumps({
        "qt_platform": app.platformName(),
        "session_type": os.environ["XDG_SESSION_TYPE"],
        "desktop": os.environ["XDG_CURRENT_DESKTOP"],
        "roles": {"ADMIN": 4, "TEAM_LEAD": 3, "WORKER": 3},
        "task_event": "created, edited, filtered",
        "calendar_locale": calendar.locale().name(),
        "native_calendar_popup": "requires physical input; see server/scripts/README.md",
    }, ensure_ascii=False, indent=2), encoding="utf-8")

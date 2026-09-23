"""Просмотр своей команды для WORKER и TEAM_LEAD (только чтение).

Слева — команды текущего пользователя (для WORKER — те, где он участник,
для TEAM_LEAD — те, которыми он руководит), справа — состав выбранной
команды. Никакого управления (создание/удаление команды, добавление и
удаление участников) здесь нет — это исключительно ADMIN-функциональность,
см. teams_widget.py/TeamsWidget. Визуально экран — тот же Teams.dc.html,
но без кнопок-действий.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMessageBox, QScrollArea, QVBoxLayout, QWidget

from app.core.app_context import AppContext
from app.models.dto import RoleCode, TeamDto, UserDto
from app.ui.components import Badge, avatar_for_role, heading
from app.ui.theme import COLORS, style
from app.utils.errors import humanize_error
from app.workers.network_worker import run_async


class _TeamCard(QFrame):
    clicked = Signal(int)

    def __init__(self, team: TeamDto, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._team_id = team.id
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(4)
        name_label = QLabel(team.name)
        style(name_label, "font-size: 14.5px; font-weight: 600;")
        lead_label = QLabel(f"Тимлид: {team.team_lead.login}")
        style(lead_label, f"font-size: 12.5px; color: {COLORS['text_secondary']};")
        count = len(team.members)
        self._count_label = QLabel(f"{count} участников" if count != 1 else "1 участник")
        layout.addWidget(name_label)
        layout.addWidget(lead_label)
        layout.addWidget(self._count_label)
        self.set_selected(False)

    def set_selected(self, selected: bool) -> None:
        if selected:
            style(self, "background-color: #E4EEEC; border: 1px solid #BFDBD5; border-radius: 10px;")
            style(self._count_label, "font-size: 12px; color: #235850; font-weight: 600;")
        else:
            style(self, f"background-color: {COLORS['bg_surface']}; border: 1px solid {COLORS['border']}; border-radius: 10px;")
            style(self._count_label, f"font-size: 12px; color: {COLORS['text_secondary']};")

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().mousePressEvent(event)
        self.clicked.emit(self._team_id)


class MyTeamWidget(QWidget):
    def __init__(self, context: AppContext, current_user: UserDto, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context
        self._current_user = current_user
        self._teams: dict[int, TeamDto] = {}
        self._cards: dict[int, _TeamCard] = {}
        self._selected_team_id: int | None = None
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(24)

        left = QVBoxLayout()
        left.setSpacing(14)
        title = QLabel("МОИ КОМАНДЫ")
        style(title, f"font-size: 13px; font-weight: 600; color: {COLORS['text_secondary']};")
        left.addWidget(title)

        self._cards_container = QVBoxLayout()
        self._cards_container.setSpacing(10)
        self._cards_container.addStretch(1)
        cards_holder = QWidget()
        cards_holder.setLayout(self._cards_container)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(cards_holder)
        left.addWidget(scroll, stretch=1)

        left_widget = QWidget()
        left_widget.setLayout(left)
        left_widget.setFixedWidth(340)
        layout.addWidget(left_widget)

        self._detail_card = QFrame()
        style(self._detail_card, f"background-color: {COLORS['bg_surface']}; border: 1px solid {COLORS['border']}; border-radius: 12px;")
        self._detail_layout = QVBoxLayout(self._detail_card)
        self._detail_layout.setContentsMargins(32, 32, 32, 32)
        self._detail_layout.setSpacing(0)
        layout.addWidget(self._detail_card, stretch=1)

        self._render_empty_detail()

    def refresh(self) -> None:
        loader = (
            self._context.teams_api.list_my_teams
            if self._current_user.role.code == RoleCode.WORKER
            else self._context.teams_api.list_teams
        )
        run_async(self._context.thread_pool, loader, self._on_loaded, self._on_load_failed)

    def _on_loaded(self, result: object) -> None:
        teams = result if isinstance(result, list) else []
        self._teams = {team.id: team for team in teams}
        self._render_cards(sorted(self._teams.values(), key=lambda t: t.id))
        if self._selected_team_id not in self._teams:
            self._selected_team_id = next(iter(self._teams), None)
        self._select_team(self._selected_team_id)

    def _on_load_failed(self, exc: Exception) -> None:
        QMessageBox.warning(self, "Не удалось загрузить команды", humanize_error(exc))

    def _render_cards(self, teams: list[TeamDto]) -> None:
        while self._cards_container.count():
            item = self._cards_container.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._cards = {}
        for team in teams:
            card = _TeamCard(team)
            card.clicked.connect(self._select_team)
            self._cards_container.addWidget(card)
            self._cards[team.id] = card
        self._cards_container.addStretch(1)

    def _select_team(self, team_id: int | None) -> None:
        self._selected_team_id = team_id
        for tid, card in self._cards.items():
            card.set_selected(tid == team_id)
        team = self._teams.get(team_id) if team_id is not None else None
        if team is None:
            self._render_empty_detail()
        else:
            self._render_detail(team)

    def _clear_detail(self) -> None:
        while self._detail_layout.count():
            item = self._detail_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _render_empty_detail(self) -> None:
        self._clear_detail()
        placeholder = QLabel("Выберите команду слева")
        style(placeholder, f"color: {COLORS['text_tertiary']}; font-size: 14px;")
        placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._detail_layout.addWidget(placeholder)

    def _render_detail(self, team: TeamDto) -> None:
        self._clear_detail()

        self._detail_layout.addWidget(heading(team.name, "h1"))
        self._detail_layout.addSpacing(20)

        lead_box = QFrame()
        style(lead_box, f"background-color: {COLORS['bg_surface_alt']}; border-radius: 10px;")
        lead_layout = QHBoxLayout(lead_box)
        lead_layout.setContentsMargins(16, 14, 16, 14)
        lead_layout.setSpacing(12)
        lead_layout.addWidget(avatar_for_role(team.team_lead.login, None, size=36))
        lead_text = QVBoxLayout()
        lead_login = QLabel(team.team_lead.login)
        style(lead_login, "font-size: 14px; font-weight: 600;")
        lead_email = QLabel(team.team_lead.email)
        style(lead_email, f"font-size: 12px; color: {COLORS['text_tertiary']};")
        lead_text.addWidget(lead_login)
        lead_text.addWidget(lead_email)
        lead_layout.addLayout(lead_text, stretch=1)
        lead_layout.addWidget(Badge("Тимлид команды", "#E4EEEC", "#235850"))
        self._detail_layout.addWidget(lead_box)
        self._detail_layout.addSpacing(24)

        members_title = QLabel(f"УЧАСТНИКИ ({len(team.members)})")
        style(members_title, f"font-size: 13px; font-weight: 600; color: {COLORS['text_secondary']};")
        self._detail_layout.addWidget(members_title)
        self._detail_layout.addSpacing(6)

        members_scroll = QScrollArea()
        members_scroll.setWidgetResizable(True)
        members_scroll.setFrameShape(QFrame.Shape.NoFrame)
        members_holder = QWidget()
        members_layout = QVBoxLayout(members_holder)
        members_layout.setContentsMargins(0, 0, 0, 0)
        members_layout.setSpacing(0)
        for member in team.members:
            members_layout.addWidget(self._member_row(member))
        members_layout.addStretch(1)
        members_scroll.setWidget(members_holder)
        self._detail_layout.addWidget(members_scroll, stretch=1)

    def _member_row(self, member) -> QWidget:
        row = QFrame()
        style(row, f"border-bottom: 1px solid {COLORS['border']}; background: transparent;")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(4, 12, 4, 12)
        layout.setSpacing(12)
        layout.addWidget(avatar_for_role(member.login, None, size=28))
        text_box = QVBoxLayout()
        text_box.setSpacing(2)
        login_label = QLabel(member.login)
        style(login_label, "font-size: 13.5px; font-weight: 500;")
        email_label = QLabel(member.email)
        style(email_label, f"font-size: 12px; color: {COLORS['text_tertiary']};")
        text_box.addWidget(login_label)
        text_box.addWidget(email_label)
        layout.addLayout(text_box, stretch=1)
        layout.addWidget(Badge("Участник", "#EDEBE3", "#5B5947"))
        return row

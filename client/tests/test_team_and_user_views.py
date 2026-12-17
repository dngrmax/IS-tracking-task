from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import Qt

from app.models.dto import RoleCode, TeamDto, UserBriefDto, UserStatus
from app.ui.teams.my_team_widget import MyTeamWidget
from app.ui.teams.teams_widget import TeamsWidget
from app.ui.users.users_widget import UsersWidget


@pytest.mark.parametrize("widget_type", [TeamsWidget, MyTeamWidget])
def test_lead_is_first_until_user_sorts(monkeypatch, widget_type):
    monkeypatch.setattr(widget_type, "refresh", lambda self: None)
    widget = widget_type(MagicMock()) if widget_type is TeamsWidget else widget_type(MagicMock(), MagicMock())
    try:
        people = [
            UserBriefDto(i, f"user{i}", f"user{i}@example.org", True, UserStatus.APPROVED)
            for i in (1, 3, 2)
        ]
        team = TeamDto(1, "Тест", people[2], people)
        widget._render_members(team)
        table = widget._members_table
        assert table.item(0, 1).text() == "user2 (тимлид)"
        assert table.item(0, 2).text() == people[2].email
        table.sortItems(0, Qt.SortOrder.AscendingOrder)
        widget._render_members(team)
        assert [table.item(i, 0).text() for i in range(3)] == ["1", "2", "3"]
    finally:
        widget.close()


def test_admin_cannot_deactivate_self(monkeypatch):
    monkeypatch.setattr(UsersWidget, "refresh", lambda self: None)
    widget = UsersWidget(MagicMock())
    try:
        selected = MagicMock(is_active=True, status=UserStatus.APPROVED)
        monkeypatch.setattr(widget, "_selected_user", lambda: selected)
        for role, enabled in [(RoleCode.ADMIN, False), (RoleCode.WORKER, True)]:
            selected.role.code = role
            widget._update_action_buttons()
            assert widget._deactivate_button.isEnabled() == enabled
    finally:
        widget.close()

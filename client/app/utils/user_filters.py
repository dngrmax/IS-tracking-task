"""Общий фильтр для списков выбора пользователя (исполнитель, тимлид,

участник команды): деактивированные и отклонённые пользователи не должны
появляться в выпадающих списках. Это скрытие только для удобства — реальная
проверка всегда на сервере (см. task_form_dialog.py, team_form_dialog.py).
"""

from __future__ import annotations

from app.models.dto import UserStatus


def is_pickable_user(is_active: bool, status: UserStatus) -> bool:
    return is_active and status != UserStatus.REJECTED

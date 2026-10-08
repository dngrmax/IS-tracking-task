"""Работа с файлами настроек клиента в профиле пользователя ОС."""

import os
from pathlib import Path


def restrict_to_owner(path: Path) -> None:
    # На Windows файл в %APPDATA% и так доступен только владельцу профиля.
    if os.name == "posix":
        path.chmod(0o600)

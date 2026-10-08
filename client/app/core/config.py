import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    # Адрес из .env — только значение по умолчанию для окна «Подключение к
    # серверу»; рабочий адрес берётся из connection_file (см. connection_store).
    api_base_url: str
    ws_base_url: str
    http_timeout_seconds: float
    # Файл, в котором между запусками хранится cookie сессии (None — не сохранять).
    session_file: Path | None = None
    # Файл с адресом сервера, выбранным в окне подключения (None — не сохранять).
    connection_file: Path | None = None


def load_settings() -> Settings:
    """Читает конфигурацию из .env / переменных окружения.

    Ищет .env рядом с точкой запуска приложения, чтобы работать одинаково
    из исходников и из собранного PyInstaller-бандла.
    """
    env_path = Path(__file__).resolve().parent.parent.parent / ".env"
    load_dotenv(dotenv_path=env_path, override=False)

    return Settings(
        api_base_url=os.environ.get("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/"),
        ws_base_url=os.environ.get("WS_BASE_URL", "ws://127.0.0.1:8000").rstrip("/"),
        http_timeout_seconds=float(os.environ.get("HTTP_TIMEOUT_SECONDS", "10")),
        session_file=Path(os.environ.get("SESSION_FILE") or _profile_dir() / "session"),
        connection_file=Path(os.environ.get("CONNECTION_FILE") or _profile_dir() / "connection.json"),
    )


def _profile_dir() -> Path:
    """Каталог в профиле пользователя: %APPDATA% на Windows, XDG_DATA_HOME на Linux."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "task-tracking-client"


settings = load_settings()

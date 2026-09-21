import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    api_base_url: str
    ws_base_url: str
    http_timeout_seconds: float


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
    )


settings = load_settings()

"""Адрес сервера, выбранный пользователем в окне «Подключение к серверу».

Хранится в JSON-файле в профиле пользователя ОС (Settings.connection_file,
рядом с файлом сессии): {"api_base_url": "http://127.0.0.1:8000"}. Адрес
WebSocket не хранится — он однозначно выводится из адреса HTTP API.
"""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

from app.core.config import Settings
from app.utils.files import restrict_to_owner

logger = logging.getLogger(__name__)

_WS_SCHEMES = {"http": "ws", "https": "wss"}


def normalize_api_url(text: str) -> str:
    """Приводит введённый адрес к виду scheme://host[:port] или бросает ValueError.

    Без схемы подставляется http://. Путь, query и fragment запрещены: клиент
    сам добавляет к адресу пути эндпоинтов (/auth/login, /ws, ...).
    """
    raw = text.strip()
    if not raw:
        raise ValueError("Введите адрес сервера.")
    if "://" not in raw:
        raw = f"http://{raw}"

    parts = urlsplit(raw)
    if parts.scheme.lower() not in _WS_SCHEMES:
        raise ValueError("Адрес должен начинаться с http:// или https://.")
    if not parts.hostname:
        raise ValueError("В адресе не указан хост сервера.")
    try:
        parts.port  # noqa: B018 — проверка корректности порта
    except ValueError as exc:
        raise ValueError("Некорректный порт в адресе сервера.") from exc
    if parts.path.strip("/") or parts.query or parts.fragment:
        raise ValueError("Укажите только адрес сервера, без пути: например, http://127.0.0.1:8000.")

    return f"{parts.scheme.lower()}://{parts.netloc}"


def derive_ws_url(api_url: str) -> str:
    """http://host:port → ws://host:port, https://… → wss://…"""
    parts = urlsplit(api_url)
    return f"{_WS_SCHEMES[parts.scheme.lower()]}://{parts.netloc}"


def with_server_url(settings: Settings, api_url: str) -> Settings:
    return replace(settings, api_base_url=api_url, ws_base_url=derive_ws_url(api_url))


def load_server_url(path: Path | None) -> str | None:
    """Сохранённый адрес сервера или None, если окно подключения ещё не заполнялось."""
    if path is None or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return normalize_api_url(str(data["api_base_url"]))
    except (OSError, ValueError, KeyError, TypeError):
        # Повреждённый файл равносилен его отсутствию — пользователь просто
        # заново укажет адрес в окне подключения.
        logger.warning("Не удалось прочитать файл подключения %s", path)
        return None


def save_server_url(path: Path | None, api_url: str) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"api_base_url": api_url}), encoding="utf-8")
    restrict_to_owner(path)

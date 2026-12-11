#!/usr/bin/env bash
# Сборка запускаемого desktop-приложения для Linux через PyInstaller.
#
# Запускать из корня client/:
#   ./build_linux.sh
#
# Результат: dist/TaskTrackingClient/TaskTrackingClient и
# dist/task-tracking-client_<версия>_<архитектура>.deb
# Никаких X11-зависимых механизмов не используется — приложение работает
# и под X11, и под Wayland (в частности GNOME Wayland), так как PySide6
# сам выбирает подходящий QPA-плагин (wayland/xcb) в зависимости от сессии.

set -euo pipefail
cd "$(dirname "$0")"

if ! command -v dpkg-deb >/dev/null 2>&1; then
    echo "Ошибка: для создания .deb нужен dpkg-deb." >&2
    exit 1
fi

if [ ! -d ".venv" ]; then
    python3 -m venv .venv
fi

./.venv/bin/pip install --upgrade pip
./.venv/bin/pip install -e ".[dev]"

if [ ! -f ".env" ]; then
    cp .env.example .env
    echo "Создан .env из .env.example — при необходимости поправьте API_BASE_URL/WS_BASE_URL."
fi

./.venv/bin/python -m PyInstaller \
    --name "TaskTrackingClient" \
    --windowed \
    --noconfirm \
    --clean \
    --add-data ".env.example:." \
    app/main.py

./packaging/build_deb.sh \
    "dist/TaskTrackingClient" \
    "dist"

echo
echo "Готово: dist/TaskTrackingClient/TaskTrackingClient"
echo "Готово: .deb-пакет в каталоге dist/"

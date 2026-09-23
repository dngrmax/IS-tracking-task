# Сборка Windows .exe через PyInstaller.
#
# Запускать на Windows из корня client/ (там же, где pyproject.toml):
#   powershell -ExecutionPolicy Bypass -File .\build_windows.ps1
#
# Результат: dist\TaskTrackingClient\TaskTrackingClient.exe
# Собранный .exe не требует установленного Python для запуска.

$ErrorActionPreference = "Stop"

if (-not (Test-Path ".venv")) {
    python -m venv .venv
}

& .\.venv\Scripts\pip install --upgrade pip
& .\.venv\Scripts\pip install -e ".[dev]"

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Создан .env из .env.example — при необходимости поправьте API_BASE_URL/WS_BASE_URL."
}

& .\.venv\Scripts\python -m PyInstaller `
    --name "TaskTrackingClient" `
    --windowed `
    --noconfirm `
    --clean `
    --add-data ".env.example;." `
    --add-data "resources;resources" `
    app\main.py

Write-Host ""
Write-Host "Готово: dist\TaskTrackingClient\TaskTrackingClient.exe"
Write-Host "Перед первым запуском положите рядом с .exe файл .env (см. .env.example)."

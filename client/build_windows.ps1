# Сборка Windows из каталога client:
# powershell -ExecutionPolicy Bypass -File .\build_windows.ps1
# Для переноса приложения скопируйте всю папку dist\TaskTrackingClient.

$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    $python = ".\.venv\Scripts\python.exe"
    if (-not (Test-Path $python)) {
        python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw "Не удалось создать виртуальное окружение" }
    }

    # Установить зависимости без сборки самого проекта в изолированной среде.
    $requirements = & $python -c "import tomllib; p = tomllib.load(open('pyproject.toml', 'rb'))['project']; print(*p['dependencies'], *p['optional-dependencies']['dev'], sep=chr(10))"
    if ($LASTEXITCODE -ne 0) { throw "Проверьте pyproject.toml и версию Python (нужна 3.11+)" }
    & $python -m pip install --disable-pip-version-check @requirements
    if ($LASTEXITCODE -ne 0) { throw "Не удалось установить зависимости" }

    if (-not (Test-Path ".env")) {
        Copy-Item ".env.example" ".env"
    }

    & $python -m PyInstaller `
        --name "TaskTrackingClient" `
        --windowed `
        --noconfirm `
        --clean `
        --paths . `
        --add-data ".env.example;." `
        app\main.py

    $exe = "dist\TaskTrackingClient\TaskTrackingClient.exe"
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $exe)) { throw "Ошибка сборки PyInstaller" }
    Write-Host "Готово: $exe"
} finally {
    Pop-Location
}

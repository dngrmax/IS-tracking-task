#!/usr/bin/env python3
"""Установка пользовательского таймера systemd для резервного копирования.

Установщик управляет только двумя юнитами, имена которых зависят от пути
развёртывания и названия проекта. При установке таймера резервная копия
не создаётся.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


SCRIPT_DIR = Path(__file__).resolve().parent
SERVER_DIR = SCRIPT_DIR.parent
DEFAULT_COMPOSE = SERVER_DIR / "docker-compose.yml"
BACKUP_SCRIPT = SCRIPT_DIR / "backup.py"


def _systemd_arg(value: str) -> str:
    """Экранирует аргумент ExecStart по правилам systemd."""
    if "\n" in value or "\r" in value:
        raise ValueError("значения ExecStart не должны содержать переводы строк")
    # Даже внутри кавычек systemd обрабатывает % как начало спецификатора.
    # Для буквального процента нужен %%. Двойные кавычки сохраняют пробелы
    # и специальные символы в аргументе. При выполнении ExecStart systemd
    # не запускает командную оболочку.
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("%", "%%")
        .replace("$", "$$")
    )
    return f'"{escaped}"'


def _systemd_assignment_path(value: str) -> str:
    """Экранирует путь в параметре юнита, например WorkingDirectory=."""
    if "\n" in value or "\r" in value:
        raise ValueError("пути systemd не должны содержать переводы строк")
    safe = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/._-")
    result = []
    for char in value:
        if char in safe:
            result.append(char)
        elif char == "%":
            result.append("%%")
        else:
            result.extend(f"\\x{byte:02x}" for byte in char.encode("utf-8"))
    return "".join(result)


def _unit_name(project_directory: Path, project_name: str | None) -> str:
    identity = f"{project_directory}\0{project_name or ''}".encode()
    digest = hashlib.sha256(identity).hexdigest()[:12]
    return f"task-tracker-backup-{digest}"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-directory", type=Path, default=SERVER_DIR)
    parser.add_argument(
        "--compose-file",
        dest="compose_files",
        action="append",
        type=Path,
        help="основной Compose-файл; можно повторить для override-файлов",
    )
    parser.add_argument("--compose-override", dest="compose_overrides", action="append", type=Path)
    parser.add_argument("--env-file", type=Path, default=None)
    parser.add_argument("--project-name")
    parser.add_argument("--backup-dir", type=Path, default=None)
    parser.add_argument("--keep", type=int, default=30)
    parser.add_argument("--verify-every", type=int, default=5)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--uninstall", action="store_true")
    return parser


def _resolve_options(args: argparse.Namespace) -> dict[str, object]:
    project = args.project_directory.expanduser().resolve()
    if not args.uninstall and not project.is_dir():
        raise ValueError(f"каталог проекта не найден: {project}")
    compose_files = args.compose_files or [project / "docker-compose.yml"]
    compose = compose_files[0].expanduser().resolve()
    if not args.uninstall and not compose.is_file():
        raise ValueError(f"Compose-файл не найден: {compose}")
    overrides = [p.expanduser().resolve() for p in compose_files[1:]]
    overrides.extend(p.expanduser().resolve() for p in (args.compose_overrides or []))
    for path in overrides:
        if not args.uninstall and not path.is_file():
            raise ValueError(f"Compose override не найден: {path}")
    if args.keep < 1:
        raise ValueError("--keep должен быть положительным")
    if args.verify_every < 1:
        raise ValueError("--verify-every должен быть положительным")
    if args.project_name is not None and not args.project_name.strip():
        raise ValueError("--project-name не должен быть пустым")

    env_file = args.env_file.expanduser().resolve() if args.env_file else project / ".env"
    if args.env_file is not None:
        if not args.uninstall and not env_file.is_file():
            raise ValueError(f"env-файл не найден: {env_file}")
    elif not args.uninstall and not env_file.is_file():
        raise ValueError(
            f"env-файл по умолчанию не найден: {env_file}; "
            "укажите существующий файл явно через --env-file"
        )

    backup_default = Path.home() / ".local" / "state" / "task-tracker" / "backups" / _unit_name(project, args.project_name)
    requested_backup = (args.backup_dir or backup_default).expanduser()
    if not args.uninstall and requested_backup.is_symlink():
        raise ValueError("каталог резервных копий не может быть символической ссылкой")
    backup_dir = requested_backup.resolve()
    if not args.uninstall:
        if backup_dir in {Path(backup_dir.anchor), Path.home().resolve(), project} or project in backup_dir.parents:
            raise ValueError("для резервных копий нужен отдельный каталог вне проекта")
        _validate_backup_dir(backup_dir)
    return {
        "project": project,
        "compose": compose,
        "overrides": overrides,
        "env": env_file,
        "project_name": args.project_name,
        "backup_dir": backup_dir,
        "keep": args.keep,
        "verify_every": args.verify_every,
        "unit": _unit_name(project, args.project_name),
    }


def _validate_backup_dir(directory: Path) -> None:
    """До установки исключаем небезопасные пути и каталоги с посторонними данными."""
    if directory.is_symlink():
        raise ValueError("каталог резервных копий не может быть символической ссылкой")
    if not directory.exists():
        return
    stat = directory.stat()
    if not directory.is_dir():
        raise ValueError(f"каталог резервных копий занят не-каталогом: {directory}")
    if stat.st_uid != os.getuid():
        raise ValueError("каталог резервных копий должен принадлежать текущему пользователю")
    entries = {entry.name for entry in directory.iterdir()}
    marker = directory / ".backup-store.json"
    if marker.is_symlink():
        raise ValueError("marker хранилища не может быть символической ссылкой")
    if entries - {".backup-store.json", ".backup.lock", "state.json"} and not marker.is_file():
        raise ValueError("существующий каталог не является хранилищем резервных копий")
    if entries and not marker.is_file():
        raise ValueError("непустой каталог должен содержать marker core backup.py")
    if marker.is_file():
        try:
            value = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ValueError("не удалось прочитать marker хранилища резервных копий") from error
        if not isinstance(value, dict) or value.get("application") != "task-tracker-backup" or value.get("format") != 1:
            raise ValueError("каталог содержит marker неизвестного формата")


def _command(options: dict[str, object]) -> list[str]:
    command = [
        sys.executable,
        str(BACKUP_SCRIPT),
        "run",
        "--project-directory",
        str(options["project"]),
        "--compose-file",
        str(options["compose"]),
    ]
    for override in options["overrides"]:  # type: ignore[union-attr]
        command.extend(("--compose-file", str(override)))
    command.extend(("--env-file", str(options["env"])))
    if options["project_name"]:
        command.extend(("--project-name", str(options["project_name"])))
    command.extend(
        (
            "--backup-dir",
            str(options["backup_dir"]),
            "--keep",
            str(options["keep"]),
            "--verify-every",
            str(options["verify_every"]),
        )
    )
    return command


def _units(options: dict[str, object]) -> tuple[str, str]:
    unit = str(options["unit"])
    service = "\n".join(
        [
            "[Unit]",
            "Description=Task tracker PostgreSQL backup",
            "",
            "[Service]",
            "Type=oneshot",
            "TimeoutStartSec=infinity",
            "UMask=0077",
            f"WorkingDirectory={_systemd_assignment_path(str(options['project']))}",
            "ExecStart=" + " ".join(_systemd_arg(part) for part in _command(options)),
            "",
        ]
    )
    timer = "\n".join(
        [
            "[Unit]",
            "Description=Daily task tracker PostgreSQL backup",
            "",
            "[Timer]",
            f"Unit={unit}.service",
            "OnCalendar=*-*-* 03:00:00 Europe/Moscow",
            "Persistent=true",
            "RandomizedDelaySec=0",
            "",
            "[Install]",
            "WantedBy=timers.target",
            "",
        ]
    )
    return service, timer


def _unit_dir() -> Path:
    return Path.home() / ".config" / "systemd" / "user"


def _write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _systemctl(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["systemctl", "--user", *args], check=check, text=True, capture_output=True)


def install(options: dict[str, object], dry_run: bool) -> None:
    service, timer = _units(options)
    unit_dir = _unit_dir()
    service_path = unit_dir / f"{options['unit']}.service"
    timer_path = unit_dir / f"{options['unit']}.timer"
    print(f"unit directory: {unit_dir}")
    print(f"backup directory: {options['backup_dir']}")
    print(f"service: {service_path}")
    print(f"timer: {timer_path}")
    if dry_run:
        print("\n--- service ---\n" + service + "\n--- timer ---\n" + timer)
        return
    backup_dir = Path(options["backup_dir"])
    was_present = backup_dir.exists()
    backup_dir.mkdir(parents=True, exist_ok=True)
    if not was_present or backup_dir.stat().st_uid == os.getuid():
        os.chmod(backup_dir, 0o700)
    _write_atomic(service_path, service)
    _write_atomic(timer_path, timer)
    _systemctl("daemon-reload")
    _systemctl("enable", "--now", timer_path.name)
    print(f"Установлен и запущен таймер {timer_path.name}; первая копия будет выполнена по расписанию.")


def uninstall(options: dict[str, object], dry_run: bool) -> None:
    unit_dir = _unit_dir()
    service = f"{options['unit']}.service"
    timer = f"{options['unit']}.timer"
    print(f"uninstall service: {unit_dir / service}")
    print(f"uninstall timer: {unit_dir / timer}")
    print(f"preserved backup directory: {options['backup_dir']}")
    if dry_run:
        return
    _systemctl("disable", "--now", timer, check=False)
    _systemctl("stop", service, check=False)
    for filename in (service, timer):
        (unit_dir / filename).unlink(missing_ok=True)
    _systemctl("daemon-reload")


def main() -> int:
    args = _parser().parse_args()
    if not args.uninstall and shutil.which("docker") is None:
        print("ошибка: Docker CLI не найден в PATH", file=sys.stderr)
        return 2
    if not args.dry_run and shutil.which("systemctl") is None:
        print("ошибка: systemctl не найден в PATH", file=sys.stderr)
        return 2
    if not args.uninstall and not BACKUP_SCRIPT.is_file():
        print(f"ошибка: не найден core backup.py: {BACKUP_SCRIPT}", file=sys.stderr)
        return 2
    try:
        options = _resolve_options(args)
        (uninstall if args.uninstall else install)(options, args.dry_run)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"ошибка: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

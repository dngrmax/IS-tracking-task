from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest


SCRIPT = Path(__file__).with_name("install_backups.py")
SPEC = importlib.util.spec_from_file_location("install_backups", SCRIPT)
assert SPEC and SPEC.loader
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


def test_execstart_escapes_percent_dollar_spaces_and_quotes() -> None:
    value = 'a path/$HOME/100%/"quoted"'
    rendered = installer._systemd_arg(value)
    assert rendered == '"a path/$$HOME/100%%/\\"quoted\\""'


def test_assignment_path_uses_utf8_byte_escapes() -> None:
    assert installer._systemd_assignment_path("/tmp/Отчёт $x%") == (
        "/tmp/\\xd0\\x9e\\xd1\\x82\\xd1\\x87\\xd1\\x91\\xd1\\x82\\x20\\x24x%%"
    )


def test_existing_foreign_backup_directory_is_rejected(tmp_path, monkeypatch) -> None:
    directory = tmp_path / "backups"
    directory.mkdir()
    monkeypatch.setattr(installer.os, "getuid", lambda: directory.stat().st_uid + 1)
    with pytest.raises(ValueError, match="принадлежать текущему пользователю"):
        installer._validate_backup_dir(directory)


def test_existing_unrelated_backup_directory_is_rejected(tmp_path) -> None:
    directory = tmp_path / "backups"
    directory.mkdir()
    (directory / "important.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError, match="хранилищем резервных копий"):
        installer._validate_backup_dir(directory)


def test_existing_core_store_is_accepted(tmp_path) -> None:
    directory = tmp_path / "backups"
    directory.mkdir()
    (directory / ".backup-store.json").write_text(
        '{"application":"task-tracker-backup","format":1,"store_id":"x"}\n',
        encoding="utf-8",
    )
    (directory / ".backup.lock").touch()
    installer._validate_backup_dir(directory)


def test_uninstall_does_not_remove_other_units(tmp_path, monkeypatch) -> None:
    unit_dir = tmp_path / "systemd"
    unit_dir.mkdir()
    (unit_dir / "task-tracker-backup-own.service").write_text("own", encoding="utf-8")
    (unit_dir / "task-tracker-backup-own.timer").write_text("own", encoding="utf-8")
    other = unit_dir / "task-tracker-backup-other.timer"
    other.write_text("other", encoding="utf-8")
    monkeypatch.setattr(installer, "_unit_dir", lambda: unit_dir)
    calls = []
    monkeypatch.setattr(installer, "_systemctl", lambda *args, **kwargs: calls.append(args))
    options = {"unit": "task-tracker-backup-own", "backup_dir": tmp_path / "data"}

    installer.uninstall(options, False)

    assert not (unit_dir / "task-tracker-backup-own.service").exists()
    assert not (unit_dir / "task-tracker-backup-own.timer").exists()
    assert other.exists()
    assert calls[:2] == [
        ("disable", "--now", "task-tracker-backup-own.timer"),
        ("stop", "task-tracker-backup-own.service"),
    ]


def test_units_use_daily_schedule_and_timeout() -> None:
    options = {
        "project": Path("/tmp/project"),
        "compose": Path("/tmp/project/docker-compose.yml"),
        "overrides": [],
        "env": Path("/tmp/project/.env"),
        "project_name": None,
        "backup_dir": Path("/tmp/backups"),
        "keep": 30,
        "verify_every": 5,
        "unit": "task-tracker-backup-test",
    }
    service, timer = installer._units(options)
    assert "TimeoutStartSec=infinity" in service
    assert "OnCalendar=*-*-* 03:00:00 Europe/Moscow" in timer
    assert "Persistent=true" in timer


def test_marker_must_be_an_object(tmp_path) -> None:
    directory = tmp_path / "backups"
    directory.mkdir()
    (directory / ".backup-store.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="формата"):
        installer._validate_backup_dir(directory)


def test_cli_rejects_symlink_before_resolving_it(tmp_path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "docker-compose.yml").write_text("services: {}", encoding="utf-8")
    (project / ".env").write_text("", encoding="utf-8")
    target = tmp_path / "backups"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target, target_is_directory=True)
    args = installer._parser().parse_args(["--project-directory", str(project), "--backup-dir", str(link)])
    with pytest.raises(ValueError, match="символической"):
        installer._resolve_options(args)


def test_uninstall_resolves_identity_even_when_project_is_gone(tmp_path) -> None:
    project = tmp_path / "removed-project"
    args = installer._parser().parse_args(["--project-directory", str(project), "--uninstall"])
    options = installer._resolve_options(args)
    assert options["unit"] == installer._unit_name(project, None)
    assert not project.exists()

#!/usr/bin/env python3
"""PostgreSQL custom-format backups and isolated restore checks for this project."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

APP = "task-tracker-backup"
ARCHIVE = re.compile(r"backup-[0-9]{8,}-[0-9]{8}T[0-9]{12}Z-[0-9a-f]{8}\.dump")
SERVER = Path(__file__).resolve().parents[1]


class BackupError(Exception):
    pass


class BusyError(BackupError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def command(argv, *, stdin=None, stdout=None, timeout=600):
    """Never echo argv/env/stderr: database errors may contain private data."""
    try:
        result = subprocess.run(argv, stdin=stdin, stdout=stdout if stdout is not None else subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BackupError(f"Команда {argv[0]} не выполнена: {type(exc).__name__}") from exc
    if result.returncode:
        raise BackupError(f"Команда {argv[0]} завершилась с кодом {result.returncode}")
    return result.stdout.decode("utf-8").strip() if stdout is None else ""


def sync_directory(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_json(path, data):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".metadata-", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        sync_directory(path.parent)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_json(path):
    if path.is_symlink():
        raise BackupError(f"Символическая ссылка вместо metadata: {path.name}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BackupError(f"Не удалось прочитать metadata: {path.name}") from exc
    if not isinstance(value, dict):
        raise BackupError(f"Некорректная metadata: {path.name}")
    return value


@contextmanager
def locked_store(directory):
    directory = directory.expanduser().resolve()
    if directory in {Path(directory.anchor), Path.home().resolve(), SERVER}:
        raise BackupError("Для копий нужен отдельный каталог")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.stat().st_uid != os.getuid():
        raise BackupError("Каталог резервных копий должен принадлежать текущему пользователю")
    lock = directory / ".backup.lock"
    if lock.is_symlink():
        raise BackupError("Файл блокировки не может быть символической ссылкой")
    with lock.open("a+b") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise BusyError("Другой процесс уже работает с этим каталогом копий") from exc
        yield directory


def store(directory, source=None):
    marker = directory / ".backup-store.json"
    if not marker.exists():
        if source is None:
            raise BackupError("Каталог не зарегистрирован как хранилище резервных копий")
        if any(p.name != ".backup.lock" for p in directory.iterdir()):
            raise BackupError("Новый каталог копий должен быть пустым")
        os.chmod(directory, 0o700)
        atomic_json(marker, {"application": APP, "format": 1, "store_id": uuid.uuid4().hex,
                             "source_identity": source["identity"]})
        atomic_json(directory / "state.json", {"successful_copies": 0, "verification_pending": False,
                                                "last_verified": None})
    config = read_json(marker)
    if config.get("application") != APP or config.get("format") != 1 or not config.get("store_id"):
        raise BackupError("Неизвестный формат хранилища")
    if source is not None and config.get("source_identity") != source["identity"]:
        raise BackupError("Каталог привязан к другой базе: выберите отдельный каталог")
    if not (directory / "state.json").exists() and not any(directory.glob("backup-*.dump*")):
        # Interrupted first initialization has no completed archives to lose.
        atomic_json(directory / "state.json", {"successful_copies": 0, "verification_pending": False,
                                                "last_verified": None})
    state = read_json(directory / "state.json")
    if type(state.get("successful_copies")) is not int or state["successful_copies"] < 0:
        raise BackupError("Повреждён счётчик резервных копий; автоматическое удаление запрещено")
    if type(state.get("verification_pending")) is not bool:
        raise BackupError("Повреждено состояние проверки копий")
    last_verified = state.get("last_verified")
    if last_verified is not None and (not isinstance(last_verified, str) or not ARCHIVE.fullmatch(last_verified)):
        raise BackupError("Повреждена ссылка на последнюю проверенную копию")
    return config, state


def validate_manifest(value, config):
    if value.get("application") != APP or value.get("store_id") != config["store_id"]:
        return False
    name = value.get("archive", "")
    if not isinstance(name, str) or not ARCHIVE.fullmatch(name):
        raise BackupError("Некорректное имя архива в metadata")
    if type(value.get("sequence")) is not int or value["sequence"] < 1:
        raise BackupError("Некорректный номер копии")
    if int(name.split("-")[1]) != value["sequence"]:
        raise BackupError("Номер копии не совпадает с именем архива")
    if value.get("format") != 1 or not re.fullmatch(r"[0-9a-f]{64}", str(value.get("sha256", ""))):
        raise BackupError("Некорректный формат или контрольная сумма metadata")
    verification = value.get("verification")
    if not isinstance(verification, dict) or verification.get("status") not in {"not_scheduled", "passed", "failed"}:
        raise BackupError("Некорректное состояние проверки в metadata")
    return True


def recover_store_operations(directory, config):
    """Complete atomic publication, or roll back interrupted deletion, under the lock."""
    for ticket in directory.glob(".prune-*.dump.json"):
        metadata = read_json(ticket)
        if not validate_manifest(metadata, config):
            continue
        archive = directory / metadata["archive"]
        if ticket.name != ".prune-" + archive.name + ".json" or archive.is_symlink():
            raise BackupError("Некорректный журнал удаления")
        manifest = directory / (archive.name + ".json")
        if archive.exists():
            if manifest.exists():
                existing = read_json(manifest)
                if not validate_manifest(existing, config) or any(existing[key] != metadata[key]
                                                                  for key in ("sequence", "archive", "sha256")):
                    raise BackupError("Конфликт metadata при восстановлении журнала удаления")
                ticket.unlink()
            else:
                os.replace(ticket, manifest)
        else:
            ticket.unlink()
        sync_directory(directory)
    for intent in directory.glob(".pending-*.dump.json"):
        metadata = read_json(intent)
        if not validate_manifest(metadata, config):
            continue
        archive = directory / metadata["archive"]
        part = directory / ("." + archive.name + ".part")
        manifest = directory / (archive.name + ".json")
        if intent.name != ".pending-" + archive.name + ".json" or archive.is_symlink() or part.is_symlink():
            raise BackupError("Некорректный журнал создания копии")
        available = archive if archive.is_file() else part
        if not available.is_file():
            intent.unlink()
            continue
        if digest(available) != metadata["sha256"]:
            raise BackupError("Прерванная копия не прошла проверку контрольной суммы")
        if manifest.exists():
            existing = read_json(manifest)
            if not validate_manifest(existing, config) or any(existing[key] != metadata[key] for key in ("sequence", "archive", "sha256")):
                raise BackupError("Конфликт metadata прерванной копии")
            intent.unlink()
        else:
            if available == part:
                os.replace(part, archive)
                sync_directory(directory)
            os.replace(intent, manifest)
        sync_directory(directory)


def manifests(directory, config):
    found, seen = [], set()
    for path in directory.glob("backup-*.dump.json"):
        value = read_json(path)
        if not validate_manifest(value, config):
            continue
        name = value["archive"]
        if path.name != name + ".json":
            raise BackupError("Некорректное имя архива в metadata")
        if value["sequence"] in seen:
            raise BackupError("Повторяющийся номер копии")
        seen.add(value["sequence"])
        archive = directory / name
        if archive.is_symlink() or not archive.is_file():
            raise BackupError(f"Отсутствует обычный файл архива: {name}")
        found.append(value)
    return sorted(found, key=lambda value: value["sequence"])


def source_info(args):
    if args.container:
        container = args.container
    else:
        argv = ["docker", "compose", "--project-directory", str(args.project_directory.resolve())]
        for file in args.compose_file or [args.project_directory / "docker-compose.yml"]:
            argv += ["-f", str(file.resolve())]
        if args.env_file:
            argv += ["--env-file", str(args.env_file.resolve())]
        if args.project_name:
            argv += ["-p", args.project_name]
        container = command(argv + ["ps", "-q", args.service], timeout=30)
    if not container or len(container.splitlines()) != 1:
        raise BackupError("Нужен ровно один запущенный контейнер PostgreSQL")
    template = ('{"image":{{json .Image}},"name":{{json .Name}},'
                '"project":{{json (index .Config.Labels "com.docker.compose.project")}},'
                '"service":{{json (index .Config.Labels "com.docker.compose.service")}}}')
    fields = json.loads(command(["docker", "inspect", "--format", template, container], timeout=30))
    image, name, project, service = (fields[key] for key in ("image", "name", "project", "service"))
    identity = command(["docker", "exec", container, "sh", "-ceu",
        'printf "%s\\n%s\\n" "${POSTGRES_USER:-postgres}" "${POSTGRES_DB:-${POSTGRES_USER:-postgres}}"'], timeout=30).splitlines()
    if len(identity) != 2 or not all(identity):
        raise BackupError("Не удалось определить имя пользователя и базы")
    user, database = identity
    version = command(["docker", "exec", container, "pg_dump", "--version"], timeout=30)
    match = re.search(r"PostgreSQL\) ([0-9]+)", version)
    if match is None:
        raise BackupError("Не удалось определить major-версию PostgreSQL")
    return {"container": container, "image_id": image, "postgres_major": int(match[1]),
            "database": database, "user": user, "compose_project": project, "service": service,
            "identity": [project or name, service or name, database, user]}


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def create_archive(directory, config, source, sequence, timeout):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    name = f"backup-{sequence:08d}-{stamp}-{uuid.uuid4().hex[:8]}.dump"
    archive, temporary = directory / name, directory / ("." + name + ".part")
    try:
        with temporary.open("xb") as stream:
            command(["docker", "exec", source["container"], "sh", "-ceu",
                'export PGPASSWORD="${POSTGRES_PASSWORD:-}"; exec pg_dump --no-password '
                '--username="${POSTGRES_USER:-postgres}" --dbname="${POSTGRES_DB:-${POSTGRES_USER:-postgres}}" '
                '--format=custom --compress=6 --no-owner --no-privileges'], stdout=stream, timeout=timeout)
            stream.flush()
            os.fsync(stream.fileno())
        if temporary.stat().st_size == 0:
            raise BackupError("pg_dump создал пустой файл")
        with temporary.open("rb") as stream:
            command(["docker", "exec", "-i", source["container"], "pg_restore", "--list"],
                    stdin=stream, stdout=subprocess.DEVNULL, timeout=timeout)
        sha = digest(temporary)
        metadata = {"application": APP, "format": 1, "store_id": config["store_id"],
                    "sequence": sequence, "archive": name, "sha256": sha, "created_at": now(),
                    "image_id": source["image_id"], "postgres_major": source["postgres_major"],
                    "source": {key: source[key] for key in ("container", "database", "user", "compose_project", "service")},
                    "verification": {"status": "not_scheduled"}}
        intent = directory / (".pending-" + name + ".json")
        atomic_json(intent, metadata)
        os.replace(temporary, archive)
        sync_directory(directory)
        os.replace(intent, directory / (name + ".json"))
        sync_directory(directory)
        return metadata
    finally:
        temporary.unlink(missing_ok=True)


RESTORE_SQL = """
SELECT json_build_object(
 'table_counts',json_build_object(
   'roles',(SELECT count(*) FROM roles),'task_statuses',(SELECT count(*) FROM task_statuses),
   'users',(SELECT count(*) FROM users),'tasks',(SELECT count(*) FROM tasks),
   'teams',(SELECT count(*) FROM teams),'team_memberships',(SELECT count(*) FROM team_memberships)),
 'alembic_revision',(SELECT string_agg(version_num,',') FROM alembic_version),
 'has_user_statuses',to_regclass('public.user_statuses') IS NOT NULL AND EXISTS (
     SELECT 1 FROM information_schema.columns
     WHERE table_schema='public' AND table_name='users' AND column_name='status_id'),
 'unvalidated_constraints',(SELECT count(*) FROM pg_constraint c JOIN pg_namespace n ON n.oid=c.connamespace
                            WHERE n.nspname='public' AND NOT c.convalidated),
 'single_admin_trigger',EXISTS(SELECT 1 FROM pg_trigger WHERE tgname='trg_users_single_admin'
                             AND NOT tgisinternal AND tgenabled<>'D')
);
"""


def verify_archive(directory, metadata, timeout):
    archive = directory / metadata["archive"]
    if archive.is_symlink() or archive.parent.resolve() != directory or not archive.is_file():
        raise BackupError("Архив должен быть обычным файлом в каталоге копий")
    if not re.fullmatch(r"[0-9a-f]{64}", str(metadata.get("sha256", ""))) or digest(archive) != metadata["sha256"]:
        raise BackupError("Контрольная сумма архива не совпадает")
    major = metadata.get("postgres_major")
    if type(major) is not int or not 12 <= major <= 99:
        raise BackupError("Некорректная major-версия PostgreSQL в metadata")
    image = metadata.get("image_id", "")
    try:
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", str(image)):
            raise BackupError("Некорректный идентификатор образа")
        command(["docker", "image", "inspect", image], stdout=subprocess.DEVNULL, timeout=30)
    except BackupError:
        image = f"postgres:{major}"
    temporary = "task-tracker-restore-" + uuid.uuid4().hex
    created = False
    # Own anonymous Docker volumes only: no production mount, no network, no published ports.
    try:
        command(["docker", "run", "-d", "--rm", "--name", temporary, "--network", "none",
                 "--label", "task-tracker.restore-check=" + temporary, "--cpus", "1", "--memory", "1g",
                 "--mount", "type=volume,destination=/var/lib/postgresql/verify-data",
                 "-e", "POSTGRES_USER=restore_check", "-e", "POSTGRES_DB=restore_check",
                 "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "-e", "PGDATA=/var/lib/postgresql/verify-data", image], timeout=timeout)
        created = True
        ready = False
        for _ in range(60):
            try:
                command(["docker", "exec", temporary, "sh", "-ceu",
                         'test "$(cat /proc/1/comm)" = postgres; '
                         'pg_isready -U restore_check -d restore_check'], timeout=5)
                ready = True
                break
            except BackupError:
                time.sleep(1)
        if not ready:
            raise BackupError("Временный PostgreSQL не запустился за 60 попыток")
        version = command(["docker", "exec", temporary, "postgres", "--version"], timeout=30)
        if re.search(r"PostgreSQL\) " + str(major) + r"(?:\.|\s|$)", version) is None:
            raise BackupError("Major-версия PostgreSQL для восстановления не совпадает")
        with archive.open("rb") as stream:
            command(["docker", "exec", "-i", temporary, "pg_restore", "--username=restore_check",
                     "--dbname=restore_check", "--no-owner", "--no-privileges", "--exit-on-error",
                     "--single-transaction"], stdin=stream, stdout=subprocess.DEVNULL, timeout=timeout)
        result = json.loads(command(["docker", "exec", temporary, "psql", "-X", "-U", "restore_check",
                                    "-d", "restore_check", "-v", "ON_ERROR_STOP=1", "-Atc", RESTORE_SQL], timeout=30))
        # Старые архивы до 0006 ещё содержат текстовое поле users.status.
        if result.get("alembic_revision") == "0006" and not result.get("has_user_statuses"):
            raise BackupError("Схема не соответствует ревизии 0006: нет user_statuses или users.status_id")
        if not result.get("alembic_revision") or result.get("unvalidated_constraints") != 0 or not result.get("single_admin_trigger"):
            raise BackupError("Восстановленная схема не прошла проверку Alembic/ограничений/триггера")
        return {"status": "passed", "checked_at": now(), "restore_image": image, **result}
    finally:
        try:
            label = command(["docker", "inspect", "--format",
                             '{{index .Config.Labels "task-tracker.restore-check"}}', temporary], timeout=30)
        except BackupError:
            if created:
                raise BackupError(f"Не удалось проверить удаление временного контейнера {temporary}")
        else:
            if label != temporary:
                raise BackupError("Временный контейнер имеет чужую метку; удаление запрещено")
            command(["docker", "rm", "-f", "-v", temporary], stdout=subprocess.DEVNULL, timeout=30)


def verify_and_record(directory, metadata, state, timeout):
    try:
        result = verify_archive(directory, metadata, timeout)
    except (BackupError, ValueError) as exc:
        metadata["verification"] = {"status": "failed", "checked_at": now(), "error": str(exc)}
        atomic_json(directory / (metadata["archive"] + ".json"), metadata)
        state["verification_pending"] = True
        if state.get("last_verified") == metadata["archive"]:
            state["last_verified"] = None
        atomic_json(directory / "state.json", state)
        raise BackupError(f"Проверка восстановления копии #{metadata['sequence']} не пройдена: {exc}") from exc
    metadata["verification"] = result
    atomic_json(directory / (metadata["archive"] + ".json"), metadata)
    if metadata["sequence"] == state["successful_copies"]:
        state["verification_pending"] = False
    # Manual checking an old archive must not replace the newest verified copy.
    current = state.get("last_verified")
    current_seq = int(current.split("-")[1]) if isinstance(current, str) and ARCHIVE.fullmatch(current) else -1
    if metadata["sequence"] >= current_seq:
        state["last_verified"] = metadata["archive"]
    atomic_json(directory / "state.json", state)
    return result


def prune(directory, config, state, keep):
    copies = manifests(directory, config)
    protected = {copy["archive"] for copy in copies[-keep:]}
    protected.add(state.get("last_verified"))
    deleted = []
    for copy in copies:
        if copy["archive"] not in protected:
            manifest = directory / (copy["archive"] + ".json")
            ticket = directory / (".prune-" + copy["archive"] + ".json")
            os.replace(manifest, ticket)
            sync_directory(directory)
            (directory / copy["archive"]).unlink()
            sync_directory(directory)
            ticket.unlink()
            sync_directory(directory)
            deleted.append(copy["archive"])
    return deleted


def run_backup(args):
    source = source_info(args)
    with locked_store(args.backup_dir) as directory:
        config, state = store(directory, source)
        recover_store_operations(directory, config)
        copies = manifests(directory, config)
        state["successful_copies"] = max([state["successful_copies"], *(copy["sequence"] for copy in copies)])
        # Recover an interrupted scheduled check before permitting retention.
        verified_through = max([0, *(copy["sequence"] for copy in copies
                                   if copy.get("verification", {}).get("status") == "passed")])
        if any(copy["sequence"] > verified_through
               and (copy["verification"]["status"] == "failed"
                    or (copy["sequence"] % args.verify_every == 0 and copy["verification"]["status"] != "passed"))
               for copy in copies):
            state["verification_pending"] = True
        if state.get("last_verified") and not (directory / state["last_verified"]).is_file():
            state["last_verified"] = None
            state["verification_pending"] = True
        sequence = state["successful_copies"] + 1
        metadata = create_archive(directory, config, source, sequence, args.timeout)
        state["successful_copies"] = sequence
        check = sequence % args.verify_every == 0 or state["verification_pending"]
        state["verification_pending"] = check
        atomic_json(directory / "state.json", state)
        if check:
            verify_and_record(directory, metadata, state, args.timeout)
        deleted = prune(directory, config, state, args.keep)
        return {"archive": str(directory / metadata["archive"]), "sequence": sequence,
                "verification": metadata["verification"], "deleted_count": len(deleted)}


def main():
    os.umask(0o077)
    def terminate(signum, _frame):
        raise BackupError(f"Операция остановлена сигналом {signum}")
    signal.signal(signal.SIGTERM, terminate)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("run", "verify"):
        action = sub.add_parser(name)
        action.add_argument("--backup-dir", type=Path, required=True)
        action.add_argument("--timeout", type=int, default=600)
        if name == "verify":
            action.add_argument("--backup-file", type=Path, required=True)
        else:
            action.add_argument("--project-directory", type=Path, default=SERVER)
            action.add_argument("--compose-file", action="append", type=Path)
            action.add_argument("--env-file", type=Path)
            action.add_argument("--project-name")
            action.add_argument("--service", default="postgres")
            action.add_argument("--container", help="Explicit Docker source container instead of Compose lookup")
            action.add_argument("--keep", type=int, default=30)
            action.add_argument("--verify-every", type=int, default=5)
    args = parser.parse_args()
    if args.timeout < 1 or (args.action == "run" and min(args.keep, args.verify_every) < 1):
        parser.error("timeout, keep и verify-every должны быть положительными")
    try:
        if args.action == "run":
            result = run_backup(args)
        else:
            with locked_store(args.backup_dir) as directory:
                config, state = store(directory)
                recover_store_operations(directory, config)
                requested = args.backup_file.expanduser().resolve()
                if requested.parent != directory:
                    raise BackupError("Архив находится вне выбранного хранилища")
                metadata = next((copy for copy in manifests(directory, config) if copy["archive"] == requested.name), None)
                if metadata is None:
                    raise BackupError("Не найдена собственная metadata выбранной копии")
                result = verify_and_record(directory, metadata, state, args.timeout)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except BusyError as exc:
        print(str(exc), file=sys.stderr)
        return 75
    except (BackupError, OSError, ValueError) as exc:
        print(f"Резервное копирование: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Invariants for the backup store (no Docker or PostgreSQL required)."""

from __future__ import annotations

import hashlib
import json
import multiprocessing
from argparse import Namespace
from pathlib import Path

import pytest

from scripts import backup


def source(identity=("project", "postgres", "tasks", "postgres")):
    return {
        "container": "postgres-1",
        "image_id": "postgres@sha256:test",
        "postgres_major": 16,
        "database": "tasks",
        "user": "postgres",
        "compose_project": "project",
        "service": "postgres",
        "identity": list(identity),
    }


def initialize(path: Path):
    with backup.locked_store(path) as directory:
        config, state = backup.store(directory, source())
    return config, state


def write_copy(directory: Path, config: dict, sequence: int, *, status="not_scheduled"):
    name = f"backup-{sequence:08d}-20261211T030000000000Z-{sequence:08x}.dump"
    archive = directory / name
    archive.write_bytes(f"archive-{sequence}".encode())
    metadata = {
        "application": backup.APP,
        "format": 1,
        "store_id": config["store_id"],
        "sequence": sequence,
        "archive": name,
        "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "created_at": backup.now(),
        "image_id": "postgres@sha256:test",
        "postgres_major": 16,
        "source": {"container": "postgres-1", "database": "tasks", "user": "postgres",
                   "compose_project": "project", "service": "postgres"},
        "verification": {"status": status},
    }
    backup.atomic_json(directory / f"{name}.json", metadata)
    return metadata


def run_args(path: Path, *, keep=30, verify_every=5):
    return Namespace(backup_dir=path, timeout=1, keep=keep, verify_every=verify_every)


def test_store_rejects_nonempty_unregistered_directory(tmp_path):
    path = tmp_path / "store"
    path.mkdir()
    (path / "foreign.txt").write_text("do not claim this directory")

    with backup.locked_store(path) as directory:
        with pytest.raises(backup.BackupError, match="пустым"):
            backup.store(directory, source())
    assert not (path / ".backup-store.json").exists()


def test_store_rejects_corrupt_state_and_does_not_silently_reset(tmp_path):
    path = tmp_path / "store"
    initialize(path)
    (path / "state.json").write_text('{"successful_copies":"5","verification_pending":false}')

    with backup.locked_store(path) as directory:
        with pytest.raises(backup.BackupError, match="счётчик"):
            backup.store(directory)


def test_store_rejects_corrupt_last_verified_reference(tmp_path):
    path = tmp_path / "store"
    _, state = initialize(path)
    state["last_verified"] = ["outside"]
    backup.atomic_json(path / "state.json", state)
    with pytest.raises(backup.BackupError, match="последнюю проверенную"):
        backup.store(path)


def test_manifests_rejects_traversal_and_symlink_archives(tmp_path):
    path = tmp_path / "store"
    config, _ = initialize(path)
    traversal = {
        "application": backup.APP, "format": 1, "store_id": config["store_id"],
        "sequence": 1, "archive": "../outside.dump",
    }
    backup.atomic_json(path / "backup-evil.dump.json", traversal)
    with pytest.raises(backup.BackupError, match="имя архива"):
        backup.manifests(path, config)

    (path / "backup-evil.dump.json").unlink()
    metadata = write_copy(path, config, 1)
    outside = tmp_path / "outside.dump"
    outside.write_bytes(b"outside")
    (path / metadata["archive"]).unlink()
    (path / metadata["archive"]).symlink_to(outside)
    with pytest.raises(backup.BackupError, match="файл архива"):
        backup.manifests(path, config)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda value: value.update(format=2),
        lambda value: value.update(sha256="not-a-sha256"),
        lambda value: value.update(verification={}),
        lambda value: value.update(verification={"status": "unknown"}),
    ],
)
def test_manifests_rejects_invalid_own_metadata(tmp_path, mutate):
    path = tmp_path / "store"
    config, _ = initialize(path)
    metadata = write_copy(path, config, 1)
    mutate(metadata)
    backup.atomic_json(path / f"{metadata['archive']}.json", metadata)
    with pytest.raises(backup.BackupError):
        backup.manifests(path, config)


def test_manifests_rejects_duplicate_sequences(tmp_path):
    path = tmp_path / "store"
    config, _ = initialize(path)
    first = write_copy(path, config, 1)
    second = write_copy(path, config, 2)
    second["sequence"] = first["sequence"]
    backup.atomic_json(path / f"{second['archive']}.json", second)
    with pytest.raises(backup.BackupError):
        backup.manifests(path, config)


def test_pending_intent_recovers_complete_archive_and_removes_orphan(tmp_path):
    path = tmp_path / "store"
    config, _ = initialize(path)

    complete = write_copy(path, config, 1)
    (path / f"{complete['archive']}.json").unlink()
    backup.atomic_json(path / f".pending-{complete['archive']}.json", complete)

    orphan = write_copy(path, config, 2)
    (path / orphan["archive"]).unlink()
    (path / f"{orphan['archive']}.json").unlink()
    backup.atomic_json(path / f".pending-{orphan['archive']}.json", orphan)

    backup.recover_store_operations(path, config)
    assert [m["sequence"] for m in backup.manifests(path, config)] == [1]
    assert (path / f".pending-{complete['archive']}.json").exists() is False
    assert (path / f".pending-{orphan['archive']}.json").exists() is False


def test_pending_intent_promotes_part_only_after_checksum_validation(tmp_path):
    path = tmp_path / "store"
    config, _ = initialize(path)
    metadata = write_copy(path, config, 1)
    archive = path / metadata["archive"]
    part = path / f".{metadata['archive']}.part"
    part.write_bytes(archive.read_bytes())
    archive.unlink()
    (path / f"{metadata['archive']}.json").unlink()
    backup.atomic_json(path / f".pending-{metadata['archive']}.json", metadata)

    backup.recover_store_operations(path, config)
    assert (path / metadata["archive"]).read_bytes() == b"archive-1"
    assert [m["sequence"] for m in backup.manifests(path, config)] == [1]
    assert not part.exists()


def test_prune_intent_never_loses_archive_across_crash_states(tmp_path):
    path = tmp_path / "store"
    config, _ = initialize(path)
    present = write_copy(path, config, 1)
    absent = write_copy(path, config, 2)
    (path / absent["archive"]).unlink()
    (path / f"{absent['archive']}.json").unlink()
    backup.atomic_json(path / f".prune-{present['archive']}.json", present)
    backup.atomic_json(path / f".prune-{absent['archive']}.json", absent)

    backup.recover_store_operations(path, config)
    assert (path / present["archive"]).exists()
    assert (path / f"{present['archive']}.json").exists()
    assert not (path / f".prune-{present['archive']}.json").exists()
    assert not (path / f".prune-{absent['archive']}.json").exists()


def test_prune_keeps_latest_thirty_last_verified_and_foreign_files(tmp_path):
    path = tmp_path / "store"
    config, state = initialize(path)
    for sequence in range(1, 36):
        write_copy(path, config, sequence)
    state["successful_copies"] = 35
    state["last_verified"] = next(
        m["archive"] for m in backup.manifests(path, config) if m["sequence"] == 2
    )
    foreign = write_copy(path, {**config, "store_id": "foreign-store"}, 100)
    (path / "unrelated.txt").write_text("keep me")

    deleted = backup.prune(path, config, state, keep=30)
    assert {int(name.split("-")[1]) for name in deleted} == {1, 3, 4, 5}
    assert (path / state["last_verified"]).exists()
    assert (path / foreign["archive"]).exists()
    assert (path / "unrelated.txt").exists()
    assert [m["sequence"] for m in backup.manifests(path, config)] == [2, *range(6, 36)]


def _hold_lock(path: str, ready, release):
    with backup.locked_store(Path(path)):
        ready.send(True)
        release.recv()


def test_locked_store_is_exclusive_across_processes(tmp_path):
    path = tmp_path / "store"
    context = multiprocessing.get_context("fork")
    ready_parent, ready_child = context.Pipe(False)
    release_child, release_parent = context.Pipe(False)
    process = context.Process(target=_hold_lock, args=(str(path), ready_child, release_child))
    process.start()
    assert ready_parent.poll(5)
    try:
        with pytest.raises(backup.BusyError):
            with backup.locked_store(path):
                pass
    finally:
        release_parent.send(True)
        process.join(5)
    assert process.exitcode == 0


def test_counter_persists_and_failed_fifth_check_blocks_retention_until_retry(tmp_path, monkeypatch):
    path = tmp_path / "store"
    monkeypatch.setattr(backup, "source_info", lambda args: source())

    def fake_create(directory, config, source_data, sequence, timeout):
        return write_copy(directory, config, sequence)

    monkeypatch.setattr(backup, "create_archive", fake_create)
    checked = []
    fail_once = {5}

    def fake_verify(directory, metadata, timeout):
        checked.append(metadata["sequence"])
        if metadata["sequence"] in fail_once:
            fail_once.remove(metadata["sequence"])
            raise backup.BackupError("simulated restore failure")
        return {"status": "passed", "checked_at": backup.now(), "table_counts": {}}

    monkeypatch.setattr(backup, "verify_archive", fake_verify)
    # Keep all five copies while the scheduled verification is failed.  The
    # retention pass is allowed again only after the next run verifies one.
    args = run_args(path, keep=30, verify_every=5)
    for _ in range(4):
        result = backup.run_backup(args)
        assert result["sequence"] in range(1, 5)
    with pytest.raises(backup.BackupError, match="не пройдена"):
        backup.run_backup(args)

    assert checked == [5]
    assert [m["sequence"] for m in backup.manifests(path, backup.store(path)[0])] == [1, 2, 3, 4, 5]
    state = json.loads((path / "state.json").read_text())
    assert state["successful_copies"] == 5
    assert state["verification_pending"] is True

    args.keep = 1
    result = backup.run_backup(args)
    assert result["sequence"] == 6
    assert checked == [5, 6]
    config, state = backup.store(path)
    assert state["successful_copies"] == 6
    assert state["verification_pending"] is False
    assert [m["sequence"] for m in backup.manifests(path, config)] == [6]


def test_failed_fifth_does_not_force_verification_on_every_later_run(tmp_path, monkeypatch):
    path = tmp_path / "store"
    monkeypatch.setattr(backup, "source_info", lambda args: source())
    monkeypatch.setattr(backup, "create_archive", lambda directory, config, source_data, sequence, timeout:
                        write_copy(directory, config, sequence))
    checked = []

    def verify(directory, metadata, timeout):
        checked.append(metadata["sequence"])
        if metadata["sequence"] == 5 and checked.count(5) == 1:
            raise backup.BackupError("first restore attempt failed")
        return {"status": "passed", "checked_at": backup.now(), "table_counts": {}}

    monkeypatch.setattr(backup, "verify_archive", verify)
    args = run_args(path, keep=30, verify_every=5)
    for _ in range(4):
        backup.run_backup(args)
    with pytest.raises(backup.BackupError):
        backup.run_backup(args)
    backup.run_backup(args)  # sequence 6 retries the pending check and passes
    for _ in range(3):
        backup.run_backup(args)  # 7, 8, 9 must not retry sequence 5
    backup.run_backup(args)  # sequence 10 is the next scheduled check

    assert checked == [5, 6, 10]
    config, state = backup.store(path)
    assert state["successful_copies"] == 10
    assert state["verification_pending"] is False
    copies = backup.manifests(path, config)
    assert [copy["sequence"] for copy in copies] == list(range(1, 11))
    assert next(copy for copy in copies if copy["sequence"] == 5)["verification"]["status"] == "failed"

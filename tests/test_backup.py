"""Backup/restore: verification, permissions, corrupt refusal."""

from __future__ import annotations

import os
import sqlite3
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from conftest import ACTOR, make, open_db
from voltline.backup import create_backup, restore_backup, verify_database
from voltline.errors import EnvironmentError_, ValidationError
from voltline.queries import list_records
from voltline.specs import get_entity


@contextmanager
def _seeded_db(tmp_path: Path) -> Iterator[tuple[sqlite3.Connection, Path]]:
    """A seeded main database, closed before any restore over it."""
    path = tmp_path / "main.db"
    with open_db(path) as conn:
        make(conn, "site", code="MAIN")
        yield conn, path


def _backup(conn: sqlite3.Connection, tmp_path: Path) -> Path:
    backup = tmp_path / "backup.db"
    create_backup(conn, backup)
    return backup


def test_backup_and_restore_roundtrip(tmp_path: Path) -> None:
    with _seeded_db(tmp_path) as (conn, path):
        backup = tmp_path / "backup.db"
        report = create_backup(conn, backup)
        assert report["ok"] is True
        assert report["created"] is True
        assert report["size_bytes"] > 0
        # Diverge the main database, then restore over it.
        make(conn, "site", code="EXTRA")
    restored = restore_backup(backup, path)
    assert restored["ok"] is True
    with open_db(path, initialise_db=False) as check:
        rows, total = list_records(check, get_entity("site"))
    assert total == 1
    assert rows[0]["code"] == "MAIN"


def test_backup_refuses_existing_destination(tmp_path: Path) -> None:
    with _seeded_db(tmp_path) as (conn, _path):
        backup = _backup(conn, tmp_path)
        with pytest.raises(ValidationError) as excinfo:
            create_backup(conn, backup)
        assert excinfo.value.code == "backup_exists"
        with pytest.raises(EnvironmentError_):
            create_backup(conn, tmp_path / "no-dir" / "b.db")


def test_verify_detects_garbage(tmp_path: Path) -> None:
    garbage = tmp_path / "garbage.db"
    garbage.write_bytes(b"this is not sqlite at all" * 10)
    report = verify_database(garbage)
    assert report["ok"] is False
    with pytest.raises(ValidationError) as excinfo:
        restore_backup(garbage, tmp_path / "target.db")
    assert excinfo.value.code == "bad_backup"
    with pytest.raises(EnvironmentError_):
        verify_database(tmp_path / "missing.db")


def test_database_and_backup_permissions_posix(tmp_path: Path) -> None:
    if os.name != "posix":
        pytest.skip("POSIX mode bits only; Windows uses ACLs")
    with _seeded_db(tmp_path) as (conn, path):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        backup = _backup(conn, tmp_path)
        assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    restore_backup(backup, path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_restore_removes_wal_sidecars(tmp_path: Path) -> None:
    with _seeded_db(tmp_path) as (conn, path):
        backup = _backup(conn, tmp_path)
    Path(str(path) + "-wal").write_bytes(b"stale")
    Path(str(path) + "-shm").write_bytes(b"stale")
    restore_backup(backup, path)
    assert not Path(str(path) + "-wal").exists()
    assert not Path(str(path) + "-shm").exists()


def test_actor_recorded_in_backup_audit(tmp_path: Path) -> None:
    with _seeded_db(tmp_path) as (conn, _path):
        backup = _backup(conn, tmp_path)
    with open_db(backup, initialise_db=False) as restored:
        rows = restored.execute(
            "SELECT actor, action FROM audit_log WHERE entity = 'site'"
        ).fetchall()
    assert [(row[0], row[1]) for row in rows] == [(ACTOR, "create")]


def test_restore_refuses_busy_destination(tmp_path: Path) -> None:
    with _seeded_db(tmp_path) as (conn, path):
        backup = _backup(conn, tmp_path)
    holder = sqlite3.connect(str(path), timeout=0, isolation_level=None)
    try:
        holder.execute("BEGIN EXCLUSIVE")
        with pytest.raises(EnvironmentError_) as excinfo:
            restore_backup(backup, path)
        assert excinfo.value.code == "restore_destination_busy"
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    restored = restore_backup(backup, path)
    assert restored["ok"] is True


def test_restore_aborts_when_destination_probe_fails(tmp_path: Path) -> None:
    with _seeded_db(tmp_path) as (conn, _path):
        backup = _backup(conn, tmp_path)
    destination = tmp_path / "occupied"
    destination.mkdir()
    with pytest.raises(EnvironmentError_) as excinfo:
        restore_backup(backup, destination)
    assert excinfo.value.code == "restore_destination_unprobeable"
    assert destination.is_dir()

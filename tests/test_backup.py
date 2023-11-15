"""Backup/restore: verification, permissions, corrupt refusal."""

from __future__ import annotations

import os
import sqlite3
import stat
from pathlib import Path

import pytest

from conftest import ACTOR, make, open_db
from voltline.backup import create_backup, restore_backup, verify_database
from voltline.errors import EnvironmentError_, ValidationError
from voltline.queries import list_records
from voltline.specs import get_entity
from voltline.store import connect, initialise


def _seeded(tmp_path: Path) -> tuple[sqlite3.Connection, Path]:
    path = tmp_path / "main.db"
    conn = connect(path)
    initialise(conn)
    make(conn, "site", code="MAIN")
    return conn, path


def test_backup_and_restore_roundtrip(tmp_path: Path) -> None:
    conn, path = _seeded(tmp_path)
    backup = tmp_path / "backup.db"
    report = create_backup(conn, backup)
    assert report["ok"] is True
    assert report["created"] is True
    assert report["size_bytes"] > 0
    # Diverge the main database, then restore over it.
    make(conn, "site", code="EXTRA")
    conn.close()
    restored = restore_backup(backup, path)
    assert restored["ok"] is True
    with open_db(path, initialise_db=False) as check:
        rows, total = list_records(check, get_entity("site"))
    assert total == 1
    assert rows[0]["code"] == "MAIN"


def test_backup_refuses_existing_destination(tmp_path: Path) -> None:
    conn, _ = _seeded(tmp_path)
    backup = tmp_path / "backup.db"
    create_backup(conn, backup)
    with pytest.raises(ValidationError) as excinfo:
        create_backup(conn, backup)
    assert excinfo.value.code == "backup_exists"
    with pytest.raises(EnvironmentError_):
        create_backup(conn, tmp_path / "no-dir" / "b.db")
    conn.close()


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
    conn, path = _seeded(tmp_path)
    mode = stat.S_IMODE(path.stat().st_mode)
    assert mode == 0o600
    backup = tmp_path / "backup.db"
    create_backup(conn, backup)
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    conn.close()
    restore_backup(backup, path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_restore_removes_wal_sidecars(tmp_path: Path) -> None:
    conn, path = _seeded(tmp_path)
    backup = tmp_path / "backup.db"
    create_backup(conn, backup)
    conn.close()
    Path(str(path) + "-wal").write_bytes(b"stale")
    Path(str(path) + "-shm").write_bytes(b"stale")
    restore_backup(backup, path)
    assert not Path(str(path) + "-wal").exists()
    assert not Path(str(path) + "-shm").exists()


def test_actor_recorded_in_backup_audit(tmp_path: Path) -> None:
    conn, _ = _seeded(tmp_path)
    backup = tmp_path / "backup.db"
    create_backup(conn, backup)
    conn.close()
    with open_db(backup, initialise_db=False) as restored:
        rows = restored.execute(
            "SELECT actor, action FROM audit_log WHERE entity = 'site'"
        ).fetchall()
    assert [(row[0], row[1]) for row in rows] == [(ACTOR, "create")]

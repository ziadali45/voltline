"""Backup and restore via the SQLite online backup API.

Backups are exact database copies (unlike transfer exports), created
``0600`` on POSIX. Restore verifies integrity and schema version on a
scratch connection before touching the target, writes to a temporary
sibling file, and atomically replaces the target, so a corrupt backup
can never destroy a working database.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from voltline.errors import EnvironmentError_, ValidationError
from voltline.schema import SCHEMA_VERSION
from voltline.store import Record, connect, schema_version, secure_file


def _integrity(conn: sqlite3.Connection) -> str:
    row = conn.execute("PRAGMA integrity_check").fetchone()
    return str(row[0]) if row else "unknown"


def _foreign_key_violations(conn: sqlite3.Connection) -> int:
    return len(conn.execute("PRAGMA foreign_key_check").fetchall())


def verify_database(path: Path) -> Record:
    if not path.exists():
        raise EnvironmentError_(f"database file does not exist: {path}")
    try:
        conn = connect(path)
    except EnvironmentError_ as exc:
        return {
            "path": str(path),
            "ok": False,
            "integrity": f"unreadable: {exc.message}",
            "schema_version": None,
            "expected_schema_version": SCHEMA_VERSION,
            "foreign_key_violations": -1,
            "size_bytes": path.stat().st_size,
        }
    try:
        integrity = _integrity(conn)
        version = schema_version(conn)
        violations = _foreign_key_violations(conn)
    finally:
        conn.close()
    ok = integrity == "ok" and version == SCHEMA_VERSION and violations == 0
    return {
        "path": str(path),
        "ok": ok,
        "integrity": integrity,
        "schema_version": version,
        "expected_schema_version": SCHEMA_VERSION,
        "foreign_key_violations": violations,
        "size_bytes": path.stat().st_size,
    }


def create_backup(conn: sqlite3.Connection, destination: Path) -> Record:
    if destination.exists():
        raise ValidationError(
            f"backup destination already exists: {destination}", code="backup_exists"
        )
    if not destination.parent.exists():
        raise EnvironmentError_(f"backup directory does not exist: {destination.parent}")
    target = sqlite3.connect(str(destination))
    try:
        conn.backup(target)
    except sqlite3.Error as exc:
        target.close()
        destination.unlink(missing_ok=True)
        raise EnvironmentError_(f"backup failed: {exc}") from exc
    target.close()
    secure_file(destination)
    report = verify_database(destination)
    if not report["ok"]:
        raise EnvironmentError_(f"backup failed verification: {report}")
    return {**report, "created": True}


def restore_backup(source: Path, destination: Path) -> Record:
    """Replace ``destination`` with a verified copy of ``source``."""
    report = verify_database(source)
    if not report["ok"]:
        raise ValidationError(
            f"refusing to restore unverified backup: integrity={report['integrity']}"
            f" schema={report['schema_version']} fk={report['foreign_key_violations']}",
            code="bad_backup",
        )
    if not destination.parent.exists():
        raise EnvironmentError_(f"restore directory does not exist: {destination.parent}")
    if destination.exists():
        # Replacing the file under a live connection would strand
        # that process on the old inode while new readers see the
        # restore. Probe for an exclusive lock without waiting: a
        # busy destination is refused, never swapped underneath.
        try:
            probe = sqlite3.connect(str(destination), timeout=0,
                                    isolation_level=None)
        except sqlite3.OperationalError as exc:
            raise EnvironmentError_(
                f"restore destination probe failed: {destination}: {exc}",
                code="restore_destination_unprobeable",
            ) from exc
        try:
            probe.execute("BEGIN EXCLUSIVE")
            probe.execute("ROLLBACK")
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc):
                raise EnvironmentError_(
                    f"restore destination is in use: {destination}",
                    code="restore_destination_busy",
                ) from exc
            # Any other probe failure (corrupt header, I/O error,
            # read-only file) means the destination state is unknown;
            # replacing it anyway could destroy the only copy.
            raise EnvironmentError_(
                f"restore destination probe failed: {destination}: {exc}",
                code="restore_destination_unprobeable",
            ) from exc
        finally:
            probe.close()
    temporary = destination.with_suffix(destination.suffix + ".restore-tmp")
    source_conn = connect(source)
    target_conn = sqlite3.connect(str(temporary))
    try:
        source_conn.backup(target_conn)
    finally:
        target_conn.close()
        source_conn.close()
    secure_file(temporary)
    temporary.replace(destination)
    secure_file(destination)
    # WAL sidecars from the replaced database must not shadow the restore.
    for suffix in ("-wal", "-shm"):
        Path(str(destination) + suffix).unlink(missing_ok=True)
    return {**verify_database(destination), "restored_from": str(source)}

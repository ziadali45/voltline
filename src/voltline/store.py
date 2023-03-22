"""SQLite persistence: connections, transactions and record access.

Invariants enforced here, not by callers:

- ``PRAGMA foreign_keys = ON`` on every connection, from the start.
- Database files are created ``0600`` on POSIX (Windows has no POSIX
  mode bits; the chmod is platform-guarded and ACLs are the operator's
  responsibility there, as SECURITY.md states).
- Multi-row writes run inside one ``BEGIN IMMEDIATE`` transaction, so
  check-then-write rules re-read under the write lock and concurrent
  writers serialise instead of interleaving.
- Every mutation writes its audit row in the same transaction.
"""

from __future__ import annotations

import json
import os
import sqlite3
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from voltline.errors import ConflictError, EnvironmentError_, MissingActorError, NotFoundError
from voltline.errors import ReferenceError_
from voltline.schema import SCHEMA_VERSION, SYSTEM_DDL, create_table_sql, ident, index_sql
from voltline.spec import Entity
from voltline.specs import BY_NAME, ENTITIES
from voltline.timeutil import format_ts, now_utc
from voltline.validation import validate_record

Record = dict[str, object]


def secure_file(path: Path) -> None:
    """Restrict a file to owner read/write where the platform supports it."""
    if os.name == "posix":
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)


def connect(path: str | Path) -> sqlite3.Connection:
    db_path = Path(path)
    is_memory = str(path) == ":memory:"
    if not is_memory and db_path.parent != Path("") and not db_path.parent.exists():
        raise EnvironmentError_(f"database directory does not exist: {db_path.parent}")
    existed = is_memory or db_path.exists()
    try:
        conn = sqlite3.connect(str(path), timeout=30.0, isolation_level=None)
    except sqlite3.Error as exc:
        raise EnvironmentError_(f"cannot open database {path}: {exc}") from exc
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA journal_mode = WAL")
    if not existed:
        secure_file(db_path)
    return conn


def initialise(conn: sqlite3.Connection) -> None:
    """Create tables/indexes if absent and stamp the schema version."""
    with transaction(conn):
        for statement in SYSTEM_DDL:
            conn.execute(statement)
        for entity in ENTITIES:
            conn.execute(create_table_sql(entity))
            for statement in index_sql(entity):
                conn.execute(statement)
        conn.execute(
            "INSERT INTO schema_meta (key, value) VALUES ('schema_version', ?) "
            "ON CONFLICT(key) DO NOTHING",
            (str(SCHEMA_VERSION),),
        )


def schema_version(conn: sqlite3.Connection) -> int | None:
    try:
        row = conn.execute(
            "SELECT value FROM schema_meta WHERE key = 'schema_version'"
        ).fetchone()
    except sqlite3.Error:
        return None
    return int(row[0]) if row else None


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[None]:
    """One immediate write transaction; nested calls join the outer one."""
    if conn.in_transaction:
        yield
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def require_actor(actor: str | None) -> str:
    if actor is None or not actor.strip():
        raise MissingActorError("mutations require a non-blank --actor")
    return actor.strip()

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

from voltline.errors import (
    ConflictError,
    EnvironmentError_,
    MissingActorError,
    NotFoundError,
    ReferenceError_,
)
from voltline.schema import (
    SCHEMA_VERSION,
    SYSTEM_DDL,
    add_column_sql,
    create_table_sql,
    ident,
    index_sql,
)
from voltline.spec import Entity
from voltline.specs import BY_NAME, ENTITIES
from voltline.timeutil import format_ts, now_utc
from voltline.validation import validate_record

Record = dict[str, object]


def secure_file(path: Path) -> None:
    """Restrict a file to owner read/write where the platform supports it."""
    if os.name == "posix":
        path.chmod(stat.S_IRUSR | stat.S_IWUSR)


def connect(path: str | Path) -> sqlite3.Connection:
    db_path = Path(path)
    is_memory = str(path) == ":memory:"
    if not is_memory and db_path.parent != Path() and not db_path.parent.exists():
        raise EnvironmentError_(f"database directory does not exist: {db_path.parent}")
    existed = is_memory or db_path.exists()
    try:
        conn = sqlite3.connect(str(path), timeout=30.0, isolation_level=None)
    except sqlite3.Error as exc:
        raise EnvironmentError_(f"cannot open database {path}: {exc}") from exc
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 30000")
        conn.execute("PRAGMA journal_mode = WAL")
    except sqlite3.Error as exc:
        conn.close()
        raise EnvironmentError_(f"cannot open database {path}: {exc}") from exc
    if not existed:
        secure_file(db_path)
    return conn


def initialise(conn: sqlite3.Connection) -> None:
    """Create tables/indexes if absent and stamp the schema version.

    Fast path: an already-initialised database is recognised with a
    plain read, so read-only commands never take a write lock just to
    discover there is nothing to do. A version mismatch is refused
    loudly instead of being silently stamped over.
    """
    version = schema_version(conn)
    if version == SCHEMA_VERSION:
        return
    if version is not None and not 1 <= version < SCHEMA_VERSION:
        raise EnvironmentError_(
            f"unsupported schema version {version} (expected {SCHEMA_VERSION})",
            code="bad_schema_version",
        )
    # Fresh database (version None) or migration from an older stamp:
    # CREATE TABLE IF NOT EXISTS adds the tables the older version
    # lacked, then each existing table gains any spec column it does
    # not have yet (additive only — a column removal or type change
    # is a new schema version with its own step, never a silent
    # rewrite), then indexes. Existing rows are untouched; an added
    # column reads as its spec default, or NULL where the spec has
    # none and validation requires the field on the next write.
    with transaction(conn):
        for statement in SYSTEM_DDL:
            conn.execute(statement)
        for entity in ENTITIES:
            conn.execute(create_table_sql(entity))
        for entity in ENTITIES:
            existing = {row[1] for row in conn.execute(f"PRAGMA table_info({ident(entity.table)})")}
            for field in entity.fields:
                if field.name not in existing:
                    conn.execute(add_column_sql(entity, field))
        for entity in ENTITIES:
            for statement in index_sql(entity):
                conn.execute(statement)
        conn.execute(
            "INSERT INTO schema_meta (key, value) VALUES ('schema_version', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (str(SCHEMA_VERSION),),
        )


def schema_version(conn: sqlite3.Connection) -> int | None:
    """Stored schema version, or None only for a genuinely fresh file.

    A missing schema_meta table means initialise has not run yet.
    Any other read failure (corrupt file, unreadable page) and a
    non-integer stamp are environment errors: treating them as
    fresh would attempt DDL over a database we cannot read.
    """
    try:
        row = conn.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
    except sqlite3.OperationalError as exc:
        if "no such table: schema_meta" in str(exc):
            return None
        raise EnvironmentError_(
            f"cannot read database schema: {exc}", code="corrupt_database"
        ) from exc
    except sqlite3.Error as exc:
        raise EnvironmentError_(
            f"cannot read database schema: {exc}", code="corrupt_database"
        ) from exc
    if row is None:
        return None
    try:
        return int(row[0])
    except (TypeError, ValueError) as exc:
        raise EnvironmentError_(
            f"stored schema version is not an integer: {row[0]!r}",
            code="corrupt_database",
        ) from exc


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


def visible_record(entity: Entity, row: sqlite3.Row) -> Record:
    """Project a row to its public record: hidden fields never leave."""
    record: Record = {"id": row["id"]}
    for field in entity.visible_fields():
        record[field.name] = row[field.name]
    record["created_at"] = row["created_at"]
    record["updated_at"] = row["updated_at"]
    return record


def _audit(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    entity: Entity,
    entity_id: int | None,
    before: Record | None,
    after: Record | None,
) -> None:
    conn.execute(
        "INSERT INTO audit_log (recorded_at, actor, action, entity, entity_id,"
        " before_json, after_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            format_ts(now_utc()),
            actor,
            action,
            entity.name,
            entity_id,
            json.dumps(before, sort_keys=True) if before is not None else None,
            json.dumps(after, sort_keys=True) if after is not None else None,
        ),
    )


def get_record(conn: sqlite3.Connection, entity: Entity, record_id: int) -> Record:
    row = conn.execute(
        f"SELECT * FROM {ident(entity.table)} WHERE {ident('id')} = ?", (record_id,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"{entity.name} {record_id} does not exist")
    return visible_record(entity, row)


def _check_references(conn: sqlite3.Connection, entity: Entity, values: Record) -> None:
    """Batched reference existence checks: one query per referenced table."""
    wanted: dict[str, list[tuple[str, object]]] = {}
    for field in entity.references():
        target_id = values.get(field.name)
        if target_id is None or field.ref is None:
            continue
        wanted.setdefault(field.ref, []).append((field.name, target_id))
    for ref, checks in wanted.items():
        target = BY_NAME[ref]
        placeholders = ", ".join("?" for _ in checks)
        found = {
            row[0]
            for row in conn.execute(
                f"SELECT {ident('id')} FROM {ident(target.table)}"
                f" WHERE {ident('id')} IN ({placeholders})",
                [target_id for _name, target_id in checks],
            ).fetchall()
        }
        for field_name, target_id in checks:
            if target_id not in found:
                raise ReferenceError_(
                    f"{entity.name}.{field_name} references missing {ref} {target_id}"
                )


def _translate_integrity(entity: Entity, exc: sqlite3.IntegrityError) -> ConflictError:
    return ConflictError(f"{entity.name}: {exc}", code="integrity_conflict")


def create_record(
    conn: sqlite3.Connection,
    entity: Entity,
    values: dict[str, object],
    *,
    actor: str,
    allow_protected: bool = False,
    allow_hidden: bool = False,
) -> Record:
    """Insert one validated record and its audit row atomically."""
    actor = require_actor(actor)
    cleaned = validate_record(
        entity, values, allow_protected=allow_protected, allow_hidden=allow_hidden
    )
    now = format_ts(now_utc())
    columns = [field.name for field in entity.fields]
    placeholders = ", ".join("?" for _ in columns)
    column_sql = ", ".join(ident(name) for name in columns)
    with transaction(conn):
        _check_references(conn, entity, cleaned)
        try:
            cursor = conn.execute(
                f"INSERT INTO {ident(entity.table)} ({column_sql},"
                f" {ident('created_at')}, {ident('updated_at')})"
                f" VALUES ({placeholders}, ?, ?)",
                (*[cleaned[name] for name in columns], now, now),
            )
        except sqlite3.IntegrityError as exc:
            raise _translate_integrity(entity, exc) from exc
        record_id = int(cursor.lastrowid or 0)
        record = get_record(conn, entity, record_id)
        _audit(conn, actor, "create", entity, record_id, None, record)
    return record


def update_record(
    conn: sqlite3.Connection,
    entity: Entity,
    record_id: int,
    values: dict[str, object],
    *,
    actor: str,
    allow_protected: bool = False,
    allow_hidden: bool = False,
) -> Record:
    """Apply a partial update; protected fields need the domain layer."""
    actor = require_actor(actor)
    if not values:
        raise ConflictError(f"{entity.name} update carries no fields", code="empty_update")
    cleaned = validate_record(
        entity,
        values,
        partial=True,
        allow_protected=allow_protected,
        allow_hidden=allow_hidden,
    )
    assignments = ", ".join(f"{ident(name)} = ?" for name in cleaned)
    with transaction(conn):
        before = get_record(conn, entity, record_id)
        merged = {**before, **cleaned}
        _check_references(conn, entity, merged)
        try:
            conn.execute(
                f"UPDATE {ident(entity.table)} SET {assignments},"
                f" {ident('updated_at')} = ? WHERE {ident('id')} = ?",
                (*cleaned.values(), format_ts(now_utc()), record_id),
            )
        except sqlite3.IntegrityError as exc:
            raise _translate_integrity(entity, exc) from exc
        after = get_record(conn, entity, record_id)
        _audit(conn, actor, "update", entity, record_id, before, after)
    return after


def bulk_update(
    conn: sqlite3.Connection,
    entity: Entity,
    record_ids: list[int],
    values: dict[str, object],
    *,
    actor: str,
    allow_protected: bool = False,
) -> list[int]:
    """Apply one update to many records set-wise, auditing each.

    Sweeps move every due record to the same status; doing that
    record by record costs a load, update and audit query per
    row. Here the before-images load in one query, the update is
    one statement, and audit rows go in with executemany, all in
    the caller's transaction boundary.
    """
    actor = require_actor(actor)
    if not record_ids:
        return []
    if not values:
        raise ConflictError(f"{entity.name} update carries no fields", code="empty_update")
    cleaned = validate_record(entity, values, partial=True, allow_protected=allow_protected)
    assignments = ", ".join(f"{ident(name)} = ?" for name in cleaned)
    marks = ", ".join("?" for _ in record_ids)
    with transaction(conn):
        rows = conn.execute(
            f"SELECT * FROM {ident(entity.table)}"
            f" WHERE {ident('id')} IN ({marks}) ORDER BY {ident('id')}",
            record_ids,
        ).fetchall()
        before = [visible_record(entity, row) for row in rows]
        now = format_ts(now_utc())
        try:
            conn.execute(
                f"UPDATE {ident(entity.table)} SET {assignments},"
                f" {ident('updated_at')} = ?"
                f" WHERE {ident('id')} IN ({marks})",
                (*cleaned.values(), now, *record_ids),
            )
        except sqlite3.IntegrityError as exc:
            raise _translate_integrity(entity, exc) from exc
        # Read the after-images back inside the transaction: the
        # audit trail must record what the database actually holds
        # (defaults, triggers, normalisation), not a synthesised
        # merge of the before-image with the requested values.
        after_rows = conn.execute(
            f"SELECT * FROM {ident(entity.table)}"
            f" WHERE {ident('id')} IN ({marks}) ORDER BY {ident('id')}",
            record_ids,
        ).fetchall()
        after = {
            record["id"]: record for record in (visible_record(entity, row) for row in after_rows)
        }
        conn.executemany(
            "INSERT INTO audit_log (recorded_at, actor, action, entity,"
            " entity_id, before_json, after_json)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    now,
                    actor,
                    "update",
                    entity.name,
                    record["id"],
                    json.dumps(record, sort_keys=True),
                    json.dumps(after[record["id"]], sort_keys=True),
                )
                for record in before
            ],
        )
    return [rid(record) for record in before]


def delete_record(
    conn: sqlite3.Connection, entity: Entity, record_id: int, *, actor: str
) -> Record:
    """Delete a record; foreign keys refuse while dependents exist."""
    actor = require_actor(actor)
    with transaction(conn):
        before = get_record(conn, entity, record_id)
        try:
            conn.execute(f"DELETE FROM {ident(entity.table)} WHERE {ident('id')} = ?", (record_id,))
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                f"{entity.name} {record_id} is still referenced: {exc}",
                code="still_referenced",
            ) from exc
        _audit(conn, actor, "delete", entity, record_id, before, None)
    return before


def rid(record: Record) -> int:
    """The integer id of a record, checked instead of cast at call sites."""
    value = record["id"]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConflictError(f"record id is not an integer: {value!r}", code="bad_record")
    return value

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


def _visible(entity: Entity, row: sqlite3.Row) -> Record:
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
    return _visible(entity, row)


def find_record(conn: sqlite3.Connection, entity: Entity, record_id: int) -> Record | None:
    row = conn.execute(
        f"SELECT * FROM {ident(entity.table)} WHERE {ident('id')} = ?", (record_id,)
    ).fetchone()
    return _visible(entity, row) if row is not None else None


def _check_references(conn: sqlite3.Connection, entity: Entity, values: Record) -> None:
    """Batched reference existence checks: one query per referenced table."""
    for field in entity.references():
        target_id = values.get(field.name)
        if target_id is None or field.ref is None:
            continue
        target = BY_NAME[field.ref]
        row = conn.execute(
            f"SELECT {ident('id')} FROM {ident(target.table)} WHERE {ident('id')} = ?",
            (target_id,),
        ).fetchone()
        if row is None:
            raise ReferenceError_(
                f"{entity.name}.{field.name} references missing {field.ref} {target_id}"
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
        entity, values, partial=True,
        allow_protected=allow_protected, allow_hidden=allow_hidden,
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


def delete_record(
    conn: sqlite3.Connection, entity: Entity, record_id: int, *, actor: str
) -> Record:
    """Delete a record; foreign keys refuse while dependents exist."""
    actor = require_actor(actor)
    with transaction(conn):
        before = get_record(conn, entity, record_id)
        try:
            conn.execute(
                f"DELETE FROM {ident(entity.table)} WHERE {ident('id')} = ?", (record_id,)
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                f"{entity.name} {record_id} is still referenced: {exc}",
                code="still_referenced",
            ) from exc
        _audit(conn, actor, "delete", entity, record_id, before, None)
    return before


def escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_records(
    conn: sqlite3.Connection,
    entity: Entity,
    *,
    filters: dict[str, object] | None = None,
    search: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Record], int]:
    """Filtered, paged listing returning (page, total) — never truncated silently."""
    if limit < 1 or limit > 10_000:
        raise ConflictError("limit must be between 1 and 10000", code="bad_limit")
    if offset < 0:
        raise ConflictError("offset must not be negative", code="bad_offset")
    clauses: list[str] = []
    params: list[object] = []
    for name, value in (filters or {}).items():
        field = entity.field(name)
        if field is None or field.hidden:
            raise ConflictError(f"cannot filter {entity.name} by {name!r}", code="bad_filter")
        clauses.append(f"{ident(name)} = ?")
        params.append(validate_record(entity, {name: value}, partial=True)[name])
    if search:
        text_fields = [f.name for f in entity.visible_fields() if f.kind in {"text", "enum"}]
        if text_fields:
            likes = " OR ".join(
                f"{ident(name)} LIKE ? ESCAPE '\\'" for name in text_fields
            )
            clauses.append(f"({likes})")
            params.extend(f"%{escape_like(search)}%" for _ in text_fields)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    total = int(
        conn.execute(
            f"SELECT COUNT(*) FROM {ident(entity.table)}{where}", params
        ).fetchone()[0]
    )
    rows = conn.execute(
        f"SELECT * FROM {ident(entity.table)}{where}"
        f" ORDER BY {ident('id')} LIMIT ? OFFSET ?",
        (*params, limit, offset),
    ).fetchall()
    return [_visible(entity, row) for row in rows], total


def list_audit(
    conn: sqlite3.Connection,
    *,
    entity: str | None = None,
    actor: str | None = None,
    limit: int = 100,
) -> list[Record]:
    clauses: list[str] = []
    params: list[object] = []
    if entity is not None:
        clauses.append("entity = ?")
        params.append(entity)
    if actor is not None:
        clauses.append("actor = ?")
        params.append(actor)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        "SELECT id, recorded_at, actor, action, entity, entity_id,"
        f" before_json, after_json FROM audit_log{where}"
        " ORDER BY id DESC LIMIT ?",
        (*params, limit),
    ).fetchall()
    return [
        {
            "id": row["id"],
            "recorded_at": row["recorded_at"],
            "actor": row["actor"],
            "action": row["action"],
            "entity": row["entity"],
            "entity_id": row["entity_id"],
            "before": json.loads(row["before_json"]) if row["before_json"] else None,
            "after": json.loads(row["after_json"]) if row["after_json"] else None,
        }
        for row in rows
    ]


def counts_by_entity(conn: sqlite3.Connection) -> dict[str, int]:
    """Row counts for every entity in one UNION query, not 21 round trips."""
    union = " UNION ALL ".join(
        f"SELECT '{entity.name}' AS name, COUNT(*) AS n FROM {ident(entity.table)}"
        for entity in ENTITIES
    )
    return {str(row[0]): int(row[1]) for row in conn.execute(union).fetchall()}


def rid(record: Record) -> int:
    """The integer id of a record, checked instead of cast at call sites."""
    value = record["id"]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConflictError(f"record id is not an integer: {value!r}", code="bad_record")
    return value

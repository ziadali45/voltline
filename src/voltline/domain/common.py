"""Shared domain helpers: typed record access and status transitions."""

from __future__ import annotations

import sqlite3

from voltline.errors import StateError
from voltline.specs import get_entity
from voltline.store import Record, create_record, get_record, update_record


def load(conn: sqlite3.Connection, entity_name: str, record_id: int) -> Record:
    return get_record(conn, get_entity(entity_name), record_id)


def as_int(record: Record, name: str) -> int:
    value = record[name]
    if isinstance(value, bool) or not isinstance(value, int):
        raise StateError(f"record field {name} is not an integer: {value!r}", code="bad_record")
    return value


def as_opt_int(record: Record, name: str) -> int | None:
    value = record.get(name)
    if value is None:
        return None
    return as_int(record, name)


def as_str(record: Record, name: str) -> str:
    value = record[name]
    if not isinstance(value, str):
        raise StateError(f"record field {name} is not text: {value!r}", code="bad_record")
    return value


def as_opt_str(record: Record, name: str) -> str | None:
    value = record.get(name)
    if value is None:
        return None
    return as_str(record, name)


def require_status(record: Record, entity_name: str, allowed: tuple[str, ...], verb: str) -> str:
    status = as_str(record, "status")
    if status not in allowed:
        raise StateError(
            f"cannot {verb} {entity_name} {record['id']} while it is {status}"
            f" (allowed: {', '.join(allowed)})"
        )
    return status


def transition(
    current: str, allowed_from: tuple[str, ...], target: str, entity_name: str, record_id: int
) -> None:
    if current not in allowed_from:
        raise StateError(
            f"{entity_name} {record_id} cannot move from {current} to {target}"
            f" (allowed from: {', '.join(allowed_from)})"
        )


def apply(
    conn: sqlite3.Connection,
    entity_name: str,
    record_id: int,
    values: dict[str, object],
    *,
    actor: str,
    protected: bool = False,
) -> Record:
    """Update a record by entity name: the one home for this call shape."""
    return update_record(
        conn, get_entity(entity_name), record_id, values,
        actor=actor, allow_protected=protected,
    )


def insert(
    conn: sqlite3.Connection,
    entity_name: str,
    values: dict[str, object],
    *,
    actor: str,
    protected: bool = False,
    hidden: bool = False,
) -> Record:
    """Create a record by entity name, mirroring :func:`apply`."""
    return create_record(
        conn, get_entity(entity_name), values,
        actor=actor, allow_protected=protected, allow_hidden=hidden,
    )

"""Shared domain helpers: typed record access and status guards."""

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


def apply(
    conn: sqlite3.Connection, entity_name: str, record_id: int, actor: str,
    **values: object,
) -> Record:
    """Update a record by entity name with computed field values.

    The domain layer is the one writer allowed to set protected
    fields (amounts, balances, operation timestamps): generic CLI
    writes and JSON import still refuse them in validation. Callers
    pass values they computed, never a user-supplied mapping.
    """
    return update_record(
        conn, get_entity(entity_name), record_id, values,
        actor=actor, allow_protected=True,
    )


def insert(
    conn: sqlite3.Connection, entity_name: str, actor: str,
    *, hidden: bool = False, **values: object,
) -> Record:
    """Create a record by entity name, mirroring :func:`apply`.

    ``hidden`` additionally permits hidden fields (the API-key hash);
    it exists for that one caller and stays explicit at the call site.
    """
    return create_record(
        conn, get_entity(entity_name), values,
        actor=actor, allow_protected=True, allow_hidden=hidden,
    )

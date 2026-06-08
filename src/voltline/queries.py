"""Read-side queries: filtered listing, audit reads, entity counts.

Split from ``store`` (which owns connections, transactions and audited
writes) so each module stays under the size cap at a real seam: writes
and their invariants there, reads and paging here.
"""

from __future__ import annotations

import json
import sqlite3

from voltline.errors import ConflictError
from voltline.schema import ident
from voltline.spec import Entity
from voltline.specs import BY_NAME, ENTITIES
from voltline.store import Record, visible_record
from voltline.validation import validate_record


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
    return [visible_record(entity, row) for row in rows], total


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


def reference_orphans(conn: sqlite3.Connection) -> list[Record]:
    """Orphan count per declared reference, in one UNION query.

    Identifiers come only from entity specs through ``ident`` (the
    closed allowlist); there are no caller-supplied values to bind.
    """
    selects: list[str] = []
    for entity in ENTITIES:
        for field in entity.references():
            if field.ref is None:
                raise ConflictError(
                    f"reference {entity.name}.{field.name} has no target",
                    code="bad_reference")
            parent = BY_NAME[field.ref]
            selects.append(
                f"SELECT '{entity.name}' AS entity, '{field.name}' AS field,"
                f" '{parent.name}' AS parent, COUNT(*) AS orphans"
                f" FROM {ident(entity.table)} child"
                f" LEFT JOIN {ident(parent.table)} parent_row"
                f" ON parent_row.id = child.{ident(field.name)}"
                f" WHERE child.{ident(field.name)} IS NOT NULL"
                " AND parent_row.id IS NULL")
    return [dict(row) for row in
            conn.execute(" UNION ALL ".join(selects)).fetchall()]


def counts_by_entity(conn: sqlite3.Connection) -> dict[str, int]:
    """Row counts for every entity in one UNION query, not 21 round trips."""
    union = " UNION ALL ".join(
        f"SELECT '{entity.name}' AS name, COUNT(*) AS n FROM {ident(entity.table)}"
        for entity in ENTITIES
    )
    return {str(row[0]): int(row[1]) for row in conn.execute(union).fetchall()}


def due_ids(conn: sqlite3.Connection, entity: Entity, *,
            date_field: str, before: str,
            from_statuses: tuple[str, ...]) -> list[int]:
    """Ids in a status whose date field is before the anchor day.

    Identifiers pass through the schema allowlist; the date and
    statuses are bound parameters.
    """
    marks = ", ".join("?" for _ in from_statuses)
    rows = conn.execute(
        f"SELECT {ident('id')} FROM {ident(entity.table)}"
        f" WHERE {ident('status')} IN ({marks})"
        f" AND {ident(date_field)} < ? ORDER BY {ident('id')}",
        (*from_statuses, before)).fetchall()
    return [int(row["id"]) for row in rows]


def grouped_rows(conn: sqlite3.Connection, entity_name: str,
                 group: str, *, date_field: str | None = None,
                 period: tuple[str, ...] | list[str] | None = None,
                 sums: tuple[str, ...] = (),
                 filters: dict[str, object] | None = None) -> list[sqlite3.Row]:
    """Grouped count rows for one entity, optionally in a period.

    Report families all tally one entity by a status/kind column,
    sometimes summing measure columns over a date period; this is
    that query in one home. Identifiers pass through the schema
    allowlist and the entity must be declared; period bounds are
    bound parameters. Sum columns come back under their own names
    with COALESCE so an empty group reads zero, not NULL.
    """
    entity = BY_NAME[entity_name]
    columns = [ident(group), "COUNT(*) AS n"]
    columns += [f"COALESCE(SUM({ident(name)}), 0) AS {ident(name)}"
                for name in sums]
    clauses, bound = _filter_clauses(entity, filters or {})
    params: list[object] = list(bound)
    if date_field is not None and period is not None:
        clauses.append(f"{ident(date_field)} >= ?")
        clauses.append(f"{ident(date_field)} <= ?")
        params.extend(period)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = (f"SELECT {', '.join(columns)} FROM {ident(entity.table)}"
           f"{where} GROUP BY {ident(group)}")
    return conn.execute(sql, params).fetchall()


def _declared(entity: Entity, field: str) -> str:
    """Quoted identifier for a field the entity spec declares."""
    if entity.field(field) is None:
        raise ConflictError(f"{entity.name} has no field {field!r}",
                            code="bad_filter")
    return ident(field)


def _filter_clauses(entity: Entity, filters: dict[str, object],
                    ) -> tuple[list[str], list[object]]:
    """Equality/IN clauses for declared fields, values bound.

    A tuple value means IN (status sets); anything else is one
    equality. Field names must be declared on the entity, so a
    caller cannot smuggle a column the spec does not own.
    """
    clauses: list[str] = []
    params: list[object] = []
    for name, value in filters.items():
        if isinstance(value, tuple):
            marks = ", ".join("?" for _ in value)
            clauses.append(f"{_declared(entity, name)} IN ({marks})")
            params.extend(value)
        else:
            clauses.append(f"{_declared(entity, name)} = ?")
            params.append(value)
    return clauses, params


def _where(entity: Entity, filters: dict[str, object],
           ) -> tuple[str, list[object]]:
    clauses, params = _filter_clauses(entity, filters)
    return (f" WHERE {' AND '.join(clauses)}" if clauses else ""), params


def child_rows(conn: sqlite3.Connection, entity_name: str,
               filters: dict[str, object], *,
               order_by: str | None = None) -> list[sqlite3.Row]:
    """Rows of one entity matching declared-field filters.

    The ``SELECT * FROM child WHERE parent_id = ?`` read every
    family spelled out; identifiers pass the schema allowlist and
    every value is a bound parameter.
    """
    entity = BY_NAME[entity_name]
    where, params = _where(entity, filters)
    sql = f"SELECT * FROM {ident(entity.table)}{where}"
    if order_by is not None:
        sql += f" ORDER BY {_declared(entity, order_by)}"
    return conn.execute(sql, params).fetchall()


def find_row(conn: sqlite3.Connection, entity_name: str,
             **filters: object) -> sqlite3.Row | None:
    """The first row matching the filters, or None (uniqueness probes)."""
    rows = child_rows(conn, entity_name, filters)
    return rows[0] if rows else None


def _scalar(conn: sqlite3.Connection, entity_name: str, expression: str,
            filters: dict[str, object]) -> int:
    entity = BY_NAME[entity_name]
    where, params = _where(entity, filters)
    sql = f"SELECT {expression} AS n FROM {ident(entity.table)}{where}"
    return int(conn.execute(sql, params).fetchone()["n"])


def column_total(conn: sqlite3.Connection, entity_name: str, column: str,
                 **filters: object) -> int:
    """Sum of one declared column over filtered rows, zero when empty."""
    declared = _declared(BY_NAME[entity_name], column)
    return _scalar(conn, entity_name, f"COALESCE(SUM({declared}), 0)", filters)


def count_rows(conn: sqlite3.Connection, entity_name: str,
               **filters: object) -> int:
    """Count of rows matching declared-field filters."""
    return _scalar(conn, entity_name, "COUNT(*)", filters)


def due_rows(conn: sqlite3.Connection, entity_name: str, *,
             statuses: tuple[str, ...], date_field: str, horizon: str,
             priority: tuple[str, str] | None = None) -> list[sqlite3.Row]:
    """Open rows due on/before ``horizon``, soonest first.

    ``priority`` sorts one (field, value) slice first. Identifiers
    are declared fields through the allowlist; statuses, horizon
    and the priority value are bound parameters.
    """
    entity = BY_NAME[entity_name]
    marks = ", ".join("?" for _ in statuses)
    order = _declared(entity, date_field)
    params: list[object] = [*statuses, horizon]
    if priority is not None:
        order = f"{_declared(entity, priority[0])} = ? DESC, {order}"
        params.append(priority[1])
    return conn.execute(
        f"SELECT * FROM {ident(entity.table)} WHERE {ident('status')}"
        f" IN ({marks}) AND {_declared(entity, date_field)} <= ?"
        f" ORDER BY {order}", params).fetchall()

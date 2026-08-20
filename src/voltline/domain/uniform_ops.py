"""Uniform operations: stock, issue, return, inspection.

Stock decrements on issue and returns on return, in the same
transaction as the issue row.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    grouped_counts,
    insert,
    load,
    require_choice,
    require_text,
    rows_total,
)
from voltline.domain.family import create_child, load_in_status, refuse_when
from voltline.errors import ValidationError
from voltline.queries import find_row, grouped_rows
from voltline.specs_uniform import ITEM_KINDS
from voltline.store import Record, transaction


def stock_item(
    conn: sqlite3.Connection,
    *,
    actor: str,
    kind: str,
    size: str,
    quantity: int,
    expires_on: date | None = None,
) -> Record:
    """Add PPE stock of a kind and size."""
    require_choice(kind, ITEM_KINDS, "item kind", code="bad_item_kind")
    refuse_when(
        quantity < 1,
        "stock quantity is at least one",
        code="bad_stock_quantity",
        error=ValidationError,
    )
    item_size = require_text(size, "an item states its size", code="blank_size")
    with transaction(conn):
        existing = find_row(conn, "ppe_item", kind=kind, size=item_size)
        if existing is not None:
            return apply(
                conn,
                "ppe_item",
                int(existing["id"]),
                actor,
                stock=int(existing["stock"]) + quantity,
            )
        return insert(
            conn,
            "ppe_item",
            actor,
            kind=kind,
            size=item_size,
            stock=quantity,
            expires_on=expires_on.isoformat() if expires_on else None,
        )


def issue_ppe(
    conn: sqlite3.Connection, item_id: int, *, actor: str, staff_name: str, issued_on: date
) -> Record:
    """Issue PPE to a staff member from stock."""
    named_staff = require_text(
        staff_name, "an issue names its staff member", code="blank_staff_name"
    )
    with transaction(conn):
        item = load(conn, "ppe_item", item_id)
        refuse_when(as_int(item, "stock") < 1, "item out of stock", code="out_of_stock")
        return create_child(
            conn,
            actor,
            "ppe_issue",
            "ppe_item",
            item_id,
            "ppe_item_id",
            {"stock": as_int(item, "stock") - 1},
            status="issued",
            staff_name=named_staff,
            issued_on=issued_on.isoformat(),
        )


def return_ppe(
    conn: sqlite3.Connection, issue_id: int, *, actor: str, returned_on: date, lost: bool = False
) -> Record:
    """Return issued PPE to stock, or mark it lost."""
    with transaction(conn):
        issue = load_in_status(
            conn,
            "ppe_issue",
            issue_id,
            ("issued",),
            f"cannot return ppe_issue {issue_id} while it is {{status}} (allowed: issued)",
            code="invalid_state",
        )
        returned = apply(
            conn,
            "ppe_issue",
            issue_id,
            actor,
            status="lost" if lost else "returned",
            returned_on=returned_on.isoformat(),
        )
        if not lost:
            item = load(conn, "ppe_item", as_int(issue, "ppe_item_id"))
            apply(conn, "ppe_item", as_int(item, "id"), actor, stock=as_int(item, "stock") + 1)
        return returned


def inspect_ppe(
    conn: sqlite3.Connection,
    issue_id: int,
    *,
    actor: str,
    inspector: str,
    inspected_on: date,
    passed: bool = True,
    notes: str | None = None,
) -> Record:
    """Inspect issued PPE; failure marks it for replacement."""
    named_inspector = require_text(
        inspector, "an inspection names inspector", code="blank_inspector"
    )
    with transaction(conn):
        load_in_status(
            conn,
            "ppe_issue",
            issue_id,
            ("issued",),
            f"cannot inspect ppe_issue {issue_id} while it is {{status}} (allowed: issued)",
            code="invalid_state",
        )
        updates: dict[str, object] | None = None if passed else {"status": "replaced"}
        return create_child(
            conn,
            actor,
            "ppe_inspection",
            "ppe_issue",
            issue_id,
            "ppe_issue_id",
            updates,
            status="passed" if passed else "failed",
            inspector=named_inspector,
            inspected_on=inspected_on.isoformat(),
            notes=notes,
        )


def uniform_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """PPE issued, returned and inspected in a period."""
    uniform_period = checked_period(start, end)
    issues = grouped_rows(
        conn, "ppe_issue", "status", date_field="issued_on", period=uniform_period
    )
    inspections = grouped_rows(
        conn, "ppe_inspection", "status", date_field="inspected_on", period=uniform_period
    )
    stock = conn.execute("SELECT COALESCE(SUM(stock), 0) AS total FROM ppe_items").fetchone()
    return {
        "period": uniform_period,
        "issue_count": rows_total(issues),
        "issues_by_status": grouped_counts(issues),
        "inspections_by_status": grouped_counts(inspections),
        "stock_total": int(stock["total"]),
    }


def expired_stock(conn: sqlite3.Connection, today: date) -> Record:
    """PPE stock past its expiry date, by kind."""
    rows = conn.execute(
        "SELECT kind, stock FROM ppe_items WHERE expires_on IS NOT NULL AND expires_on < ?"
        " AND stock > 0 ORDER BY kind",
        (today.isoformat(),),
    ).fetchall()
    return {
        "today": today.isoformat(),
        "expired_units": sum(int(row["stock"]) for row in rows),
        "by_kind": {row["kind"]: int(row["stock"]) for row in rows},
    }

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
    count_by,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

ITEM_KINDS = ("helmet", "gloves", "boots", "jacket", "hi_vis",
              "eye_protection")


def stock_item(conn: sqlite3.Connection, *, actor: str, kind: str,
               size: str, quantity: int,
               expires_on: date | None = None) -> Record:
    """Add PPE stock of a kind and size."""
    if kind not in ITEM_KINDS:
        raise ValidationError(f"unknown item kind {kind!r}",
                              code="bad_item_kind")
    if quantity < 1:
        raise ValidationError("stock quantity is at least one",
                              code="bad_stock_quantity")
    item_size = require_text(size, "an item states its size",
                             code="blank_size")
    with transaction(conn):
        existing = conn.execute(
            "SELECT id, stock FROM ppe_items WHERE kind = ?"
            " AND size = ?", (kind, item_size)).fetchone()
        if existing is not None:
            return apply(conn, "ppe_item", int(existing["id"]), actor,
                         stock=int(existing["stock"]) + quantity)
        return insert(conn, "ppe_item", actor, kind=kind,
                      size=item_size, stock=quantity,
                      expires_on=expires_on.isoformat()
                      if expires_on else None)


def issue_ppe(conn: sqlite3.Connection, item_id: int, *,
              actor: str, staff_name: str,
              issued_on: date) -> Record:
    """Issue PPE to a staff member from stock."""
    named_staff = require_text(staff_name,
                               "an issue names its staff member",
                               code="blank_staff_name")
    with transaction(conn):
        item = load(conn, "ppe_item", item_id)
        if as_int(item, "stock") < 1:
            raise StateError("item out of stock", code="out_of_stock")
        issue = insert(conn, "ppe_issue", actor, ppe_item_id=item_id,
                       status="issued", staff_name=named_staff,
                       issued_on=issued_on.isoformat())
        apply(conn, "ppe_item", item_id, actor,
              stock=as_int(item, "stock") - 1)
        return issue


def return_ppe(conn: sqlite3.Connection, issue_id: int, *,
               actor: str, returned_on: date,
               lost: bool = False) -> Record:
    """Return issued PPE to stock, or mark it lost."""
    with transaction(conn):
        issue = load(conn, "ppe_issue", issue_id)
        require_status(issue, "ppe_issue", ("issued",), "return")
        returned = apply(conn, "ppe_issue", issue_id, actor,
                         status="lost" if lost else "returned",
                         returned_on=returned_on.isoformat())
        if not lost:
            item = load(conn, "ppe_item", as_int(issue, "ppe_item_id"))
            apply(conn, "ppe_item", as_int(item, "id"), actor,
                  stock=as_int(item, "stock") + 1)
        return returned


def inspect_ppe(conn: sqlite3.Connection, issue_id: int, *,
                actor: str, inspector: str, inspected_on: date,
                passed: bool = True,
                notes: str | None = None) -> Record:
    """Inspect issued PPE; failure marks it for replacement."""
    named_inspector = require_text(inspector,
                                   "an inspection names inspector",
                                   code="blank_inspector")
    with transaction(conn):
        issue = load(conn, "ppe_issue", issue_id)
        require_status(issue, "ppe_issue", ("issued",), "inspect")
        inspection = insert(conn, "ppe_inspection", actor,
                            ppe_issue_id=issue_id,
                            status="passed" if passed else "failed",
                            inspector=named_inspector,
                            inspected_on=inspected_on.isoformat(),
                            notes=notes)
        if not passed:
            apply(conn, "ppe_issue", issue_id, actor,
                  status="replaced")
        return inspection


def uniform_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """PPE issued, returned and inspected in a period."""
    uniform_period = checked_period(start, end)
    issues = conn.execute(
        "SELECT status FROM ppe_issues WHERE issued_on >= ?"
        " AND issued_on <= ?",
        (uniform_period[0], uniform_period[1])).fetchall()
    inspections = conn.execute(
        "SELECT status FROM ppe_inspections"
        " WHERE inspected_on >= ? AND inspected_on <= ?",
        (uniform_period[0], uniform_period[1])).fetchall()
    stock = conn.execute(
        "SELECT kind, stock FROM ppe_items").fetchall()
    return {"period": uniform_period, "issue_count": len(issues),
            "issues_by_status": count_by(row["status"]
                                         for row in issues),
            "inspections_by_status": count_by(row["status"]
                                              for row in inspections),
            "stock_total": sum(int(row["stock"]) for row in stock)}


def expired_stock(conn: sqlite3.Connection, today: date) -> Record:
    """PPE stock past its expiry date, by kind."""
    rows = conn.execute(
        "SELECT kind, stock FROM ppe_items"
        " WHERE expires_on IS NOT NULL AND expires_on < ?"
        " AND stock > 0 ORDER BY kind", (today.isoformat(),)).fetchall()
    return {"today": today.isoformat(),
            "expired_units": sum(int(row["stock"]) for row in rows),
            "by_kind": {row["kind"]: int(row["stock"])
                        for row in rows}}

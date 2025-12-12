"""Grounds operations: visits, tree inspections, costs."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import ValidationError
from voltline.specs_grounds import TREE_STATUSES, WORK_KINDS
from voltline.store import Record, transaction

TREE_INSPECTION_DAYS = 365


def schedule_visit(conn: sqlite3.Connection, *, actor: str,
                   site_id: int, kind: str,
                   visit_on: date) -> Record:
    """Schedule a grounds maintenance visit."""
    if kind not in WORK_KINDS:
        raise ValidationError(f"unknown work kind {kind!r}",
                              code="bad_work_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "grounds_visit", actor,
                      site_id=as_int(site, "id"), kind=kind,
                      status="scheduled",
                      visit_on=visit_on.isoformat(), cost_cents=0)


def complete_visit(conn: sqlite3.Connection, visit_id: int, *,
                   actor: str, cost_cents: int) -> Record:
    """Complete a grounds visit with its cost."""
    if cost_cents < 0:
        raise ValidationError("cost must not be negative",
                              code="bad_visit_cost")
    with transaction(conn):
        visit = load(conn, "grounds_visit", visit_id)
        require_status(visit, "grounds_visit",
                       ("scheduled",), "complete")
        return apply(conn, "grounds_visit", visit_id, actor,
                     status="done", cost_cents=cost_cents)


def inspect_tree(conn: sqlite3.Connection, *, actor: str,
                 site_id: int, tree_ref: str, status: str,
                 inspected_on: date) -> Record:
    """Inspect a tree and set its next due date."""
    if status not in TREE_STATUSES:
        raise ValidationError(f"unknown tree status {status!r}",
                              code="bad_tree_status")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "tree_inspection", actor,
                      site_id=as_int(site, "id"),
                      tree_ref=require_text(
                          tree_ref, "an inspection names its tree",
                          code="blank_tree_ref"),
                      status=status,
                      inspected_on=inspected_on.isoformat(),
                      next_due_on=(inspected_on + timedelta(
                          days=TREE_INSPECTION_DAYS)).isoformat())


def grounds_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Visits, costs and tree states in a period."""
    grounds_period = checked_period(start, end)
    visits = conn.execute(
        "SELECT kind, status, COUNT(*) AS n,"
        " SUM(cost_cents) AS cents FROM grounds_visits"
        " WHERE visit_on >= ? AND visit_on <= ?"
        " GROUP BY kind, status",
        (grounds_period[0], grounds_period[1])).fetchall()
    trees = conn.execute(
        "SELECT status, COUNT(*) AS n FROM tree_inspections"
        " WHERE inspected_on >= ? AND inspected_on <= ?"
        " GROUP BY status",
        (grounds_period[0], grounds_period[1])).fetchall()
    total = sum(int(row["n"]) for row in visits)
    done = sum(int(row["n"]) for row in visits
               if row["status"] == "done")
    return {"period": grounds_period, "visit_count": total,
            "completion_permille": permille_of(done, total),
            "cost_cents": sum(int(row["cents"]) for row in visits
                              if row["status"] == "done"),
            "trees_by_status": {row["status"]: int(row["n"])
                                for row in trees}}

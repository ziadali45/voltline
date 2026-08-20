"""Grounds operations: visits, tree inspections, costs."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    checked_period,
    grouped_counts,
    permille_of,
    require_choice,
    require_non_negative,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, move_record, period_trend
from voltline.queries import grouped_rows
from voltline.specs_grounds import TREE_STATUSES, WORK_KINDS
from voltline.store import Record

TREE_INSPECTION_DAYS = 365


def schedule_visit(
    conn: sqlite3.Connection, *, actor: str, site_id: int, kind: str, visit_on: date
) -> Record:
    """Schedule a grounds maintenance visit."""
    require_choice(kind, WORK_KINDS, "work kind", code="bad_work_kind")
    return create_child(
        conn,
        actor,
        "grounds_visit",
        "site",
        site_id,
        "site_id",
        kind=kind,
        status="scheduled",
        visit_on=visit_on.isoformat(),
        cost_cents=0,
    )


def complete_visit(
    conn: sqlite3.Connection, visit_id: int, *, actor: str, cost_cents: int
) -> Record:
    """Complete a grounds visit with its cost."""
    require_non_negative(cost_cents, "cost must not be negative", code="bad_visit_cost")
    return move_record(
        conn,
        "grounds_visit",
        visit_id,
        actor,
        ("scheduled",),
        "done",
        verb="complete",
        cost_cents=cost_cents,
    )


def inspect_tree(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    tree_ref: str,
    status: str,
    inspected_on: date,
) -> Record:
    """Inspect a tree and set its next due date."""
    require_choice(status, TREE_STATUSES, "tree status", code="bad_tree_status")
    return create_child(
        conn,
        actor,
        "tree_inspection",
        "site",
        site_id,
        "site_id",
        tree_ref=require_text(tree_ref, "an inspection names its tree", code="blank_tree_ref"),
        status=status,
        inspected_on=inspected_on.isoformat(),
        next_due_on=(inspected_on + timedelta(days=TREE_INSPECTION_DAYS)).isoformat(),
    )


def grounds_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Visits, costs and tree states in a period."""
    grounds_period = checked_period(start, end)
    visits = grouped_rows(
        conn,
        "grounds_visit",
        "status",
        date_field="visit_on",
        period=grounds_period,
        sums=("cost_cents",),
    )
    trees = grouped_rows(
        conn, "tree_inspection", "status", date_field="inspected_on", period=grounds_period
    )
    total = rows_total(visits)
    done_rows = [row for row in visits if row["status"] == "done"]
    return {
        "period": grounds_period,
        "visit_count": total,
        "completion_permille": permille_of(rows_share(visits, "status", "done"), total),
        "cost_cents": rows_sum(done_rows, "cost_cents"),
        "trees_by_status": grouped_counts(trees),
    }


def grounds_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Grounds trend against the previous equal period.

    The grounds metrics for ``start``..``end`` beside the equal
    window before it, one delta per grounds metric.
    """
    return period_trend(conn, start, end, grounds_report)

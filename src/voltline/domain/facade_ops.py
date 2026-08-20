"""Facade operations: visits, defects, repairs."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    checked_period,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, move_record, period_trend
from voltline.queries import grouped_rows
from voltline.specs_facade import DEFECT_SEVERITIES, ELEVATIONS, VISIT_KINDS
from voltline.store import Record


def schedule_visit(
    conn: sqlite3.Connection, *, actor: str, site_id: int, kind: str, visit_on: date
) -> Record:
    """Schedule a facade service visit."""
    require_choice(kind, VISIT_KINDS, "visit kind", code="bad_visit_kind")
    return create_child(
        conn,
        actor,
        "facade_visit",
        "site",
        site_id,
        "site_id",
        kind=kind,
        status="scheduled",
        visit_on=visit_on.isoformat(),
        panels_cleaned=0,
    )


def complete_visit(
    conn: sqlite3.Connection, visit_id: int, *, actor: str, panels_cleaned: int
) -> Record:
    """Complete a facade visit."""
    return move_record(
        conn,
        "facade_visit",
        visit_id,
        actor,
        ("scheduled",),
        "done",
        verb="complete",
        panels_cleaned=panels_cleaned,
    )


def log_defect(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    elevation: str,
    description: str,
    severity: str,
    found_on: date,
) -> Record:
    """Log a facade defect."""
    require_choice(elevation, ELEVATIONS, "elevation", code="bad_elevation")
    require_choice(severity, DEFECT_SEVERITIES, "severity", code="bad_severity")
    return create_child(
        conn,
        actor,
        "facade_defect",
        "site",
        site_id,
        "site_id",
        elevation=elevation,
        description=require_text(
            description, "a defect describes the damage", code="blank_defect_description"
        ),
        severity=severity,
        status="open",
        found_on=found_on.isoformat(),
    )


def repair_defect(conn: sqlite3.Connection, defect_id: int, *, actor: str) -> Record:
    """Mark a facade defect repaired."""
    return move_record(
        conn, "facade_defect", defect_id, actor, ("open",), "repaired", verb="repair"
    )


def facade_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Visits, panels and defects in a period."""
    facade_period = checked_period(start, end)
    visits = grouped_rows(
        conn,
        "facade_visit",
        "status",
        date_field="visit_on",
        period=facade_period,
        sums=("panels_cleaned",),
    )
    defects = grouped_rows(
        conn, "facade_defect", "status", date_field="found_on", period=facade_period
    )
    urgent = grouped_rows(
        conn,
        "facade_defect",
        "severity",
        date_field="found_on",
        period=facade_period,
        filters={"status": "open"},
    )
    return {
        "period": facade_period,
        "visit_count": rows_total(visits),
        "done_permille": permille_of(rows_share(visits, "status", "done"), rows_total(visits)),
        "panels_cleaned": rows_sum(visits, "panels_cleaned"),
        "defect_count": rows_total(defects),
        "urgent_open": rows_share(urgent, "severity", "urgent"),
    }


def facade_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Facade trend against the previous equal period.

    The facade metrics for ``start``..``end`` beside the equal
    window before it, one delta per facade metric.
    """
    return period_trend(conn, start, end, facade_report)

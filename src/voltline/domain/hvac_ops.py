"""HVAC operations: plant units, visits, faults."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import apply, as_int, load, require_choice, require_status, require_text
from voltline.domain.family import create_child, family_report, move_record, period_trend
from voltline.specs_hvac import UNIT_KINDS, VISIT_KINDS
from voltline.store import Record, transaction


def register_unit(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    label: str,
    kind: str,
    capacity_kw: int,
    installed_on: date,
) -> Record:
    """Register an HVAC plant unit."""
    require_choice(kind, UNIT_KINDS, "unit kind", code="bad_unit_kind")
    return create_child(
        conn,
        actor,
        "hvac_unit",
        "site",
        site_id,
        "site_id",
        label=require_text(label, "a unit carries a label", code="blank_unit_label"),
        kind=kind,
        status="running",
        capacity_kw=capacity_kw,
        installed_on=installed_on.isoformat(),
    )


def report_fault(conn: sqlite3.Connection, unit_id: int, *, actor: str) -> Record:
    """Mark a unit as faulted."""
    return move_record(
        conn, "hvac_unit", unit_id, actor, ("running",), "fault", verb="report a fault on"
    )


def schedule_visit(
    conn: sqlite3.Connection, unit_id: int, *, actor: str, kind: str, visit_on: date
) -> Record:
    """Schedule an HVAC visit."""
    require_choice(kind, VISIT_KINDS, "visit kind", code="bad_visit_kind")
    return create_child(
        conn,
        actor,
        "hvac_visit",
        "hvac_unit",
        unit_id,
        "hvac_unit_id",
        kind=kind,
        status="scheduled",
        visit_on=visit_on.isoformat(),
    )


def complete_visit(conn: sqlite3.Connection, visit_id: int, *, actor: str, engineer: str) -> Record:
    """Complete a visit and return its unit to running."""
    with transaction(conn):
        visit = load(conn, "hvac_visit", visit_id)
        require_status(visit, "hvac_visit", ("scheduled",), "complete")
        done = apply(
            conn,
            "hvac_visit",
            visit_id,
            actor,
            status="done",
            engineer=require_text(engineer, "a visit names its engineer", code="blank_engineer"),
        )
        unit = load(conn, "hvac_unit", as_int(visit, "hvac_unit_id"))
        if unit["status"] == "fault":
            apply(conn, "hvac_unit", as_int(unit, "id"), actor, status="running")
        return done


def hvac_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Units, faults and visits in a period."""
    return family_report(
        conn,
        start,
        end,
        "hvac_unit",
        "hvac_visit",
        child_group="status",
        child_date="visit_on",
        count_key="unit_count",
        good_status="running",
        permille_key="running_permille",
        child_count_key="visit_count",
        parent_sums=(("capacity_kw", "capacity_kw"),),
    )


def hvac_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Hvac trend against the previous equal period.

    The hvac metrics for ``start``..``end`` beside the equal
    window before it, one delta per hvac metric.
    """
    return period_trend(conn, start, end, hvac_report)

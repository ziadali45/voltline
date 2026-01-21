"""HVAC operations: plant units, visits, faults."""

from __future__ import annotations

import sqlite3
from datetime import date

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
from voltline.specs_hvac import UNIT_KINDS, VISIT_KINDS
from voltline.store import Record, transaction


def register_unit(conn: sqlite3.Connection, *, actor: str,
                  site_id: int, label: str, kind: str,
                  capacity_kw: int, installed_on: date) -> Record:
    """Register an HVAC plant unit."""
    if kind not in UNIT_KINDS:
        raise ValidationError(f"unknown unit kind {kind!r}",
                              code="bad_unit_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "hvac_unit", actor,
                      site_id=as_int(site, "id"),
                      label=require_text(
                          label, "a unit carries a label",
                          code="blank_unit_label"),
                      kind=kind, status="running",
                      capacity_kw=capacity_kw,
                      installed_on=installed_on.isoformat())


def report_fault(conn: sqlite3.Connection, unit_id: int, *,
                 actor: str) -> Record:
    """Mark a unit as faulted."""
    with transaction(conn):
        unit = load(conn, "hvac_unit", unit_id)
        require_status(unit, "hvac_unit", ("running",),
                       "report a fault on")
        return apply(conn, "hvac_unit", unit_id, actor,
                     status="fault")


def schedule_visit(conn: sqlite3.Connection, unit_id: int, *,
                   actor: str, kind: str,
                   visit_on: date) -> Record:
    """Schedule an HVAC visit."""
    if kind not in VISIT_KINDS:
        raise ValidationError(f"unknown visit kind {kind!r}",
                              code="bad_visit_kind")
    with transaction(conn):
        load(conn, "hvac_unit", unit_id)
        return insert(conn, "hvac_visit", actor,
                      hvac_unit_id=unit_id, kind=kind,
                      status="scheduled",
                      visit_on=visit_on.isoformat())


def complete_visit(conn: sqlite3.Connection, visit_id: int, *,
                   actor: str, engineer: str) -> Record:
    """Complete a visit and return its unit to running."""
    with transaction(conn):
        visit = load(conn, "hvac_visit", visit_id)
        require_status(visit, "hvac_visit", ("scheduled",),
                       "complete")
        done = apply(conn, "hvac_visit", visit_id, actor,
                     status="done",
                     engineer=require_text(
                         engineer, "a visit names its engineer",
                         code="blank_engineer"))
        unit = load(conn, "hvac_unit", as_int(visit, "hvac_unit"))
        if unit["status"] == "fault":
            apply(conn, "hvac_unit", as_int(unit, "id"), actor,
                  status="running")
        return done


def hvac_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Units, faults and visits in a period."""
    hvac_period = checked_period(start, end)
    units = conn.execute(
        "SELECT status, COUNT(*) AS n,"
        " COALESCE(SUM(capacity_kw), 0) AS capacity"
        " FROM hvac_units GROUP BY status").fetchall()
    visits = conn.execute(
        "SELECT status, COUNT(*) AS n FROM hvac_visits"
        " WHERE visit_on >= ? AND visit_on <= ? GROUP BY status",
        (hvac_period[0], hvac_period[1])).fetchall()
    total_units = sum(int(row["n"]) for row in units)
    return {"period": hvac_period, "unit_count": total_units,
            "running_permille": permille_of(
                sum(int(row["n"]) for row in units
                    if row["status"] == "running"), total_units),
            "capacity_kw": sum(int(row["capacity"])
                               for row in units),
            "visit_count": sum(int(row["n"]) for row in visits)}

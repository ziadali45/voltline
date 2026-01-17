"""Facade operations: visits, defects, repairs."""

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
from voltline.specs_facade import DEFECT_SEVERITIES, ELEVATIONS, VISIT_KINDS
from voltline.store import Record, transaction


def schedule_visit(conn: sqlite3.Connection, *, actor: str,
                   site_id: int, kind: str,
                   visit_on: date) -> Record:
    """Schedule a facade service visit."""
    if kind not in VISIT_KINDS:
        raise ValidationError(f"unknown visit kind {kind!r}",
                              code="bad_visit_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "facade_visit", actor,
                      site_id=as_int(site, "id"), kind=kind,
                      status="scheduled",
                      visit_on=visit_on.isoformat(),
                      panels_cleaned=0)


def complete_visit(conn: sqlite3.Connection, visit_id: int, *,
                   actor: str, panels_cleaned: int) -> Record:
    """Complete a facade visit."""
    with transaction(conn):
        visit = load(conn, "facade_visit", visit_id)
        require_status(visit, "facade_visit",
                       ("scheduled",), "complete")
        return apply(conn, "facade_visit", visit_id, actor,
                     status="done", panels_cleaned=panels_cleaned)


def log_defect(conn: sqlite3.Connection, *, actor: str,
               site_id: int, elevation: str, description: str,
               severity: str, found_on: date) -> Record:
    """Log a facade defect."""
    if elevation not in ELEVATIONS:
        raise ValidationError(f"unknown elevation {elevation!r}",
                              code="bad_elevation")
    if severity not in DEFECT_SEVERITIES:
        raise ValidationError(f"unknown severity {severity!r}",
                              code="bad_severity")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "facade_defect", actor,
                      site_id=as_int(site, "id"),
                      elevation=elevation,
                      description=require_text(
                          description,
                          "a defect describes the damage",
                          code="blank_defect_description"),
                      severity=severity, status="open",
                      found_on=found_on.isoformat())


def repair_defect(conn: sqlite3.Connection, defect_id: int, *,
                  actor: str) -> Record:
    """Mark a facade defect repaired."""
    with transaction(conn):
        defect = load(conn, "facade_defect", defect_id)
        require_status(defect, "facade_defect", ("open",),
                       "repair")
        return apply(conn, "facade_defect", defect_id, actor,
                     status="repaired")


def facade_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Visits, panels and defects in a period."""
    facade_period = checked_period(start, end)
    visits = conn.execute(
        "SELECT status, COUNT(*) AS n,"
        " COALESCE(SUM(panels_cleaned), 0) AS panels"
        " FROM facade_visits WHERE visit_on >= ?"
        " AND visit_on <= ? GROUP BY status",
        (facade_period[0], facade_period[1])).fetchall()
    defects = conn.execute(
        "SELECT severity, status, COUNT(*) AS n"
        " FROM facade_defects WHERE found_on >= ?"
        " AND found_on <= ? GROUP BY severity, status",
        (facade_period[0], facade_period[1])).fetchall()
    total_visits = sum(int(row["n"]) for row in visits)
    return {"period": facade_period, "visit_count": total_visits,
            "done_permille": permille_of(
                sum(int(row["n"]) for row in visits
                    if row["status"] == "done"), total_visits),
            "panels_cleaned": sum(int(row["panels"])
                                  for row in visits),
            "defect_count": sum(int(row["n"]) for row in defects),
            "urgent_open": sum(
                int(row["n"]) for row in defects
                if row["severity"] == "urgent"
                and row["status"] == "open")}

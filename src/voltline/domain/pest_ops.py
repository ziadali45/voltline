"""Pest operations: visits, findings, clearance."""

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
from voltline.specs_pest import PEST_KINDS
from voltline.store import Record, transaction


def schedule_visit(conn: sqlite3.Connection, *, actor: str,
                   site_id: int, provider: str,
                   visit_on: date) -> Record:
    """Schedule a pest control visit."""
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "pest_visit", actor,
                      site_id=as_int(site, "id"),
                      provider=require_text(
                          provider, "a visit names its provider",
                          code="blank_provider"),
                      status="scheduled",
                      visit_on=visit_on.isoformat(),
                      stations_checked=0)


def complete_visit(conn: sqlite3.Connection, visit_id: int, *,
                   actor: str, stations_checked: int) -> Record:
    """Complete a pest visit with stations checked."""
    with transaction(conn):
        visit = load(conn, "pest_visit", visit_id)
        require_status(visit, "pest_visit",
                       ("scheduled",), "complete")
        return apply(conn, "pest_visit", visit_id, actor,
                     status="done",
                     stations_checked=stations_checked)


def log_finding(conn: sqlite3.Connection, *, actor: str,
                site_id: int, kind: str, found_on: date) -> Record:
    """Log a pest finding at a site."""
    if kind not in PEST_KINDS:
        raise ValidationError(f"unknown pest kind {kind!r}",
                              code="bad_pest_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "pest_finding", actor,
                      site_id=as_int(site, "id"), kind=kind,
                      status="open", found_on=found_on.isoformat())


def clear_finding(conn: sqlite3.Connection, finding_id: int, *,
                  actor: str, cleared_on: date) -> Record:
    """Clear a pest finding after treatment."""
    with transaction(conn):
        finding = load(conn, "pest_finding", finding_id)
        require_status(finding, "pest_finding",
                       ("open", "treated"), "clear")
        return apply(conn, "pest_finding", finding_id, actor,
                     status="cleared",
                     cleared_on=cleared_on.isoformat())


def pest_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Visits and finding clearance in a period."""
    pest_period = checked_period(start, end)
    visits = conn.execute(
        "SELECT status, COUNT(*) AS n,"
        " SUM(stations_checked) AS stations FROM pest_visits"
        " WHERE visit_on >= ? AND visit_on <= ? GROUP BY status",
        (pest_period[0], pest_period[1])).fetchall()
    findings = conn.execute(
        "SELECT kind, status, COUNT(*) AS n FROM pest_findings"
        " WHERE found_on >= ? AND found_on <= ?"
        " GROUP BY kind, status",
        (pest_period[0], pest_period[1])).fetchall()
    total = sum(int(row["n"]) for row in findings)
    return {"period": pest_period,
            "visit_count": sum(int(row["n"]) for row in visits),
            "stations_checked": sum(int(row["stations"])
                                    for row in visits
                                    if row["status"] == "done"),
            "finding_count": total,
            "cleared_permille": permille_of(
                sum(int(row["n"]) for row in findings
                    if row["status"] == "cleared"), total)}

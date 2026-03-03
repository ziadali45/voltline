"""Roof operations: inspections and leak repairs."""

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
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import ValidationError
from voltline.specs_roof import INSPECTION_RESULTS, ROOF_KINDS
from voltline.store import Record, transaction


def inspect_roof(conn: sqlite3.Connection, *, actor: str,
                 site_id: int, roof_kind: str, result: str,
                 inspector: str, inspected_on: date) -> Record:
    """Record a roof inspection."""
    if roof_kind not in ROOF_KINDS:
        raise ValidationError(f"unknown roof kind {roof_kind!r}",
                              code="bad_roof_kind")
    if result not in INSPECTION_RESULTS:
        raise ValidationError(f"unknown result {result!r}",
                              code="bad_inspection_result")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "roof_inspection", actor,
                      site_id=as_int(site, "id"),
                      roof_kind=roof_kind, result=result,
                      inspector=require_text(
                          inspector,
                          "an inspection names its inspector",
                          code="blank_inspector"),
                      inspected_on=inspected_on.isoformat())


def report_leak(conn: sqlite3.Connection, *, actor: str,
                site_id: int, location: str,
                reported_on: date) -> Record:
    """Report a roof leak."""
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "roof_leak", actor,
                      site_id=as_int(site, "id"),
                      location=require_text(
                          location, "a leak names its location",
                          code="blank_leak_location"),
                      status="open",
                      reported_on=reported_on.isoformat(),
                      repair_cost_cents=0)


def repair_leak(conn: sqlite3.Connection, leak_id: int, *,
                actor: str, repair_cost_cents: int) -> Record:
    """Repair a roof leak."""
    with transaction(conn):
        leak = load(conn, "roof_leak", leak_id)
        require_status(leak, "roof_leak", ("open", "patched"),
                       "repair")
        return apply(conn, "roof_leak", leak_id, actor,
                     status="repaired",
                     repair_cost_cents=repair_cost_cents)


def roof_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspections, leaks and repair cost in a period."""
    roof_period = checked_period(start, end)
    inspections = conn.execute(
        "SELECT result AS status, COUNT(*) AS n"
        " FROM roof_inspections WHERE inspected_on >= ?"
        " AND inspected_on <= ? GROUP BY result",
        (roof_period[0], roof_period[1])).fetchall()
    leaks = conn.execute(
        "SELECT status, COUNT(*) AS n,"
        " SUM(repair_cost_cents) AS cost FROM roof_leaks"
        " WHERE reported_on >= ? AND reported_on <= ?"
        " GROUP BY status",
        (roof_period[0], roof_period[1])).fetchall()
    total_leaks = sum(int(row["n"]) for row in leaks)
    return {"period": roof_period,
            "inspection_count": sum(int(row["n"])
                                    for row in inspections),
            "sound_permille": permille_of(
                sum(int(row["n"]) for row in inspections
                    if row["status"] == "sound"),
                sum(int(row["n"]) for row in inspections)),
            "leak_count": total_leaks,
            "leaks_by_status": grouped_counts(leaks),
            "repair_cost_cents": sum(int(row["cost"])
                                     for row in leaks)}

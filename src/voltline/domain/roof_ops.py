"""Roof operations: inspections and leak repairs."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    checked_period,
    grouped_counts,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, move_record
from voltline.queries import grouped_rows
from voltline.specs_roof import INSPECTION_RESULTS, ROOF_KINDS
from voltline.store import Record


def inspect_roof(conn: sqlite3.Connection, *, actor: str, site_id: int, roof_kind: str,
                 result: str, inspector: str, inspected_on: date) -> Record:
    """Record a roof inspection."""
    require_choice(roof_kind, ROOF_KINDS, "roof kind", code="bad_roof_kind")
    require_choice(result, INSPECTION_RESULTS, "result", code="bad_inspection_result")
    return create_child(conn, actor, "roof_inspection", "site", site_id, "site_id",
                        roof_kind=roof_kind, result=result,
                        inspector=require_text(inspector, "an inspection names its inspector",
                                               code="blank_inspector"),
                        inspected_on=inspected_on.isoformat())


def report_leak(conn: sqlite3.Connection, *, actor: str, site_id: int, location: str,
                reported_on: date) -> Record:
    """Report a roof leak."""
    return create_child(conn, actor, "roof_leak", "site", site_id, "site_id",
                        location=require_text(location, "a leak names its location",
                                              code="blank_leak_location"),
                        status="open", reported_on=reported_on.isoformat(),
                        repair_cost_cents=0)


def repair_leak(conn: sqlite3.Connection, leak_id: int, *, actor: str,
                repair_cost_cents: int) -> Record:
    """Repair a roof leak."""
    return move_record(conn, "roof_leak", leak_id, actor, ("open", "patched"), "repaired",
                       f"cannot repair roof_leak {leak_id} while it is"
                       " {status} (allowed: open, patched)", code="invalid_state",
                       repair_cost_cents=repair_cost_cents)


def roof_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspections, leaks and repair cost in a period."""
    roof_period = checked_period(start, end)
    inspections = grouped_rows(conn, "roof_inspection", "result",
                               date_field="inspected_on", period=roof_period)
    leaks = grouped_rows(conn, "roof_leak", "status", date_field="reported_on",
                         period=roof_period, sums=("repair_cost_cents",))
    return {"period": roof_period, "inspection_count": rows_total(inspections),
            "sound_permille": permille_of(rows_share(inspections, "result", "sound"),
                                          rows_total(inspections)),
            "leak_count": rows_total(leaks), "leaks_by_status": grouped_counts(leaks),
            "repair_cost_cents": rows_sum(leaks, "repair_cost_cents")}

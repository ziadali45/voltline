"""Surfacing operations: areas, defects, patching."""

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
from voltline.domain.family import create_child, move_record
from voltline.queries import column_total, count_rows, grouped_rows
from voltline.specs_surfacing import DEFECT_KINDS, DEFECT_PRIORITIES, SURFACE_KINDS
from voltline.store import Record


def register_area(
    conn: sqlite3.Connection, *, actor: str, site_id: int, label: str, kind: str, area_sqm: int
) -> Record:
    """Register a surfaced area."""
    require_choice(kind, SURFACE_KINDS, "surface kind", code="bad_surface_kind")
    return create_child(
        conn,
        actor,
        "surface_area",
        "site",
        site_id,
        "site_id",
        label=require_text(label, "an area carries a label", code="blank_area_label"),
        kind=kind,
        area_sqm=area_sqm,
    )


def report_defect(
    conn: sqlite3.Connection,
    area_id: int,
    *,
    actor: str,
    kind: str,
    priority: str,
    reported_on: date,
) -> Record:
    """Report a surfacing defect."""
    require_choice(kind, DEFECT_KINDS, "defect kind", code="bad_defect_kind")
    require_choice(priority, DEFECT_PRIORITIES, "priority", code="bad_priority")
    return create_child(
        conn,
        actor,
        "surface_defect",
        "surface_area",
        area_id,
        "surface_area_id",
        kind=kind,
        priority=priority,
        status="open",
        reported_on=reported_on.isoformat(),
        repair_cost_cents=0,
    )


def patch_defect(
    conn: sqlite3.Connection, defect_id: int, *, actor: str, repair_cost_cents: int
) -> Record:
    """Patch a surfacing defect."""
    return move_record(
        conn,
        "surface_defect",
        defect_id,
        actor,
        ("open",),
        "patched",
        f"cannot patch surface_defect {defect_id} while it is {{status}} (allowed: open)",
        code="invalid_state",
        repair_cost_cents=repair_cost_cents,
    )


def surfacing_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Areas, defects and patch cost in a period."""
    surfacing_period = checked_period(start, end)
    defects = grouped_rows(
        conn,
        "surface_defect",
        "status",
        date_field="reported_on",
        period=surfacing_period,
        sums=("repair_cost_cents",),
    )
    urgent = grouped_rows(
        conn,
        "surface_defect",
        "priority",
        date_field="reported_on",
        period=surfacing_period,
        filters={"status": "open"},
    )
    total = rows_total(defects)
    return {
        "period": surfacing_period,
        "area_count": count_rows(conn, "surface_area"),
        "area_sqm": column_total(conn, "surface_area", "area_sqm"),
        "defect_count": total,
        "patched_permille": permille_of(total - rows_share(defects, "status", "open"), total),
        "urgent_open": rows_share(urgent, "priority", "urgent"),
        "repair_cost_cents": rows_sum(defects, "repair_cost_cents"),
    }

"""Surfacing operations: areas, defects, patching."""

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
from voltline.specs_surfacing import (
    DEFECT_KINDS,
    DEFECT_PRIORITIES,
    SURFACE_KINDS,
)
from voltline.store import Record, transaction


def register_area(conn: sqlite3.Connection, *, actor: str,
                  site_id: int, label: str, kind: str,
                  area_sqm: int) -> Record:
    """Register a surfaced area."""
    if kind not in SURFACE_KINDS:
        raise ValidationError(f"unknown surface kind {kind!r}",
                              code="bad_surface_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "surface_area", actor,
                      site_id=as_int(site, "id"),
                      label=require_text(
                          label, "an area carries a label",
                          code="blank_area_label"),
                      kind=kind, area_sqm=area_sqm)


def report_defect(conn: sqlite3.Connection, area_id: int, *,
                  actor: str, kind: str, priority: str,
                  reported_on: date) -> Record:
    """Report a surfacing defect."""
    if kind not in DEFECT_KINDS:
        raise ValidationError(f"unknown defect kind {kind!r}",
                              code="bad_defect_kind")
    if priority not in DEFECT_PRIORITIES:
        raise ValidationError(f"unknown priority {priority!r}",
                              code="bad_priority")
    with transaction(conn):
        load(conn, "surface_area", area_id)
        return insert(conn, "surface_defect", actor,
                      surface_area_id=area_id, kind=kind,
                      priority=priority, status="open",
                      reported_on=reported_on.isoformat(),
                      repair_cost_cents=0)


def patch_defect(conn: sqlite3.Connection, defect_id: int, *,
                 actor: str, repair_cost_cents: int) -> Record:
    """Patch a surfacing defect."""
    with transaction(conn):
        defect = load(conn, "surface_defect", defect_id)
        require_status(defect, "surface_defect", ("open",),
                       "patch")
        return apply(conn, "surface_defect", defect_id, actor,
                     status="patched",
                     repair_cost_cents=repair_cost_cents)


def surfacing_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Areas, defects and patch cost in a period."""
    surfacing_period = checked_period(start, end)
    areas = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(area_sqm), 0) AS sqm"
        " FROM surface_areas").fetchone()
    defects = conn.execute(
        "SELECT status, priority, COUNT(*) AS n,"
        " SUM(repair_cost_cents) AS cost FROM surface_defects"
        " WHERE reported_on >= ? AND reported_on <= ?"
        " GROUP BY status, priority",
        (surfacing_period[0], surfacing_period[1])).fetchall()
    total = sum(int(row["n"]) for row in defects)
    return {"period": surfacing_period,
            "area_count": int(areas["n"]),
            "area_sqm": int(areas["sqm"]),
            "defect_count": total,
            "patched_permille": permille_of(
                sum(int(row["n"]) for row in defects
                    if row["status"] != "open"), total),
            "urgent_open": sum(
                int(row["n"]) for row in defects
                if row["priority"] == "urgent"
                and row["status"] == "open"),
            "repair_cost_cents": sum(int(row["cost"])
                                     for row in defects)}

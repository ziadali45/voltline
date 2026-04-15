"""Canopy operations: canopies and inspections."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_text,
)
from voltline.errors import ValidationError
from voltline.specs_canopy import CANOPY_KINDS, INSPECTION_RESULTS
from voltline.store import Record, transaction

INSPECTION_INTERVAL_DAYS = 365


def register_canopy(conn: sqlite3.Connection, *, actor: str,
                    site_id: int, label: str, kind: str,
                    bays_covered: int,
                    next_inspection_on: date) -> Record:
    """Register a charging canopy."""
    if kind not in CANOPY_KINDS:
        raise ValidationError(f"unknown canopy kind {kind!r}",
                              code="bad_canopy_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "charging_canopy", actor,
                      site_id=as_int(site, "id"),
                      label=require_text(
                          label, "a canopy carries a label",
                          code="blank_canopy_label"),
                      kind=kind, status="sound",
                      bays_covered=bays_covered,
                      next_inspection_on=(
                          next_inspection_on.isoformat()))


def inspect_canopy(conn: sqlite3.Connection, canopy_id: int, *,
                   actor: str, result: str, inspector: str,
                   inspected_on: date) -> Record:
    """Inspect a canopy; major defects close it."""
    if result not in INSPECTION_RESULTS:
        raise ValidationError(f"unknown result {result!r}",
                              code="bad_inspection_result")
    with transaction(conn):
        load(conn, "charging_canopy", canopy_id)
        inspection = insert(conn, "canopy_inspection", actor,
                            charging_canopy_id=canopy_id,
                            result=result,
                            inspector=require_text(
                                inspector,
                                "an inspection names its inspector",
                                code="blank_inspector"),
                            inspected_on=inspected_on.isoformat())
        apply(conn, "charging_canopy", canopy_id, actor,
              status={"sound": "sound", "minor": "defects",
                      "major": "closed"}[result],
              next_inspection_on=(inspected_on + timedelta(
                  days=INSPECTION_INTERVAL_DAYS)).isoformat())
        return inspection


def canopy_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Canopies sound, bays covered, inspections in a period."""
    canopy_period = checked_period(start, end)
    canopies = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(bays_covered) AS bays"
        " FROM charging_canopies GROUP BY status").fetchall()
    inspections = conn.execute(
        "SELECT result, COUNT(*) AS n FROM canopy_inspections"
        " WHERE inspected_on >= ? AND inspected_on <= ?"
        " GROUP BY result",
        (canopy_period[0], canopy_period[1])).fetchall()
    total = sum(int(row["n"]) for row in canopies)
    return {"period": canopy_period, "canopy_count": total,
            "sound_permille": permille_of(
                sum(int(row["n"]) for row in canopies
                    if row["status"] == "sound"), total),
            "bays_covered": sum(int(row["bays"])
                                for row in canopies),
            "inspection_count": sum(int(row["n"])
                                    for row in inspections)}

"""Cycle rack operations: racks, lockers, occupancy."""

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
from voltline.specs_cyclerack import RACK_KINDS
from voltline.store import Record, transaction


def register_rack(conn: sqlite3.Connection, *, actor: str,
                  site_id: int, kind: str, spaces: int) -> Record:
    """Register a cycle rack."""
    if kind not in RACK_KINDS:
        raise ValidationError(f"unknown rack kind {kind!r}",
                              code="bad_rack_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "cycle_rack", actor,
                      site_id=as_int(site, "id"), kind=kind,
                      status="available", spaces=spaces,
                      occupied=0)


def count_rack(conn: sqlite3.Connection, rack_id: int, *,
               actor: str, occupied: int) -> Record:
    """Count occupied spaces on a rack."""
    with transaction(conn):
        rack = load(conn, "cycle_rack", rack_id)
        if occupied > as_int(rack, "spaces"):
            raise ValidationError(
                "occupied spaces exceed rack capacity",
                code="rack_overfull")
        return apply(conn, "cycle_rack", rack_id, actor,
                     occupied=occupied,
                     status="full" if occupied
                     == as_int(rack, "spaces") else "available")


def register_locker(conn: sqlite3.Connection, *, actor: str,
                    site_id: int, label: str) -> Record:
    """Register a bike locker."""
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "bike_locker", actor,
                      site_id=as_int(site, "id"),
                      label=require_text(
                          label, "a locker carries a label",
                          code="blank_locker_label"),
                      status="free")


def allocate_locker(conn: sqlite3.Connection, locker_id: int, *,
                    actor: str, holder: str,
                    allocated_on: date) -> Record:
    """Allocate a free locker to a holder."""
    with transaction(conn):
        locker = load(conn, "bike_locker", locker_id)
        require_status(locker, "bike_locker", ("free",),
                       "allocate")
        return apply(conn, "bike_locker", locker_id, actor,
                     status="allocated",
                     holder=require_text(
                         holder, "a locker names its holder",
                         code="blank_locker_holder"),
                     allocated_on=allocated_on.isoformat())


def cyclerack_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Rack occupancy and locker use."""
    cyclerack_period = checked_period(start, end)
    racks = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(spaces), 0) AS spaces,"
        " COALESCE(SUM(occupied), 0) AS occupied"
        " FROM cycle_racks").fetchone()
    lockers = conn.execute(
        "SELECT status, COUNT(*) AS n FROM bike_lockers"
        " GROUP BY status").fetchall()
    return {"period": cyclerack_period,
            "rack_count": int(racks["n"]),
            "occupancy_permille": permille_of(
                int(racks["occupied"]), int(racks["spaces"])),
            "locker_count": sum(int(row["n"])
                                for row in lockers),
            "allocated_lockers": sum(
                int(row["n"]) for row in lockers
                if row["status"] == "allocated")}

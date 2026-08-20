"""Cycle rack operations: racks, lockers, occupancy."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    load,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import (
    create_child,
    move_record,
    period_trend,
    refuse_invalid,
)
from voltline.queries import grouped_rows
from voltline.specs_cyclerack import RACK_KINDS
from voltline.store import Record, transaction


def register_rack(
    conn: sqlite3.Connection, *, actor: str, site_id: int, kind: str, spaces: int
) -> Record:
    """Register a cycle rack."""
    require_choice(kind, RACK_KINDS, "rack kind", code="bad_rack_kind")
    return create_child(
        conn,
        actor,
        "cycle_rack",
        "site",
        site_id,
        "site_id",
        kind=kind,
        status="available",
        spaces=spaces,
        occupied=0,
    )


def count_rack(conn: sqlite3.Connection, rack_id: int, *, actor: str, occupied: int) -> Record:
    """Count occupied spaces on a rack."""
    with transaction(conn):
        rack = load(conn, "cycle_rack", rack_id)
        refuse_invalid(
            occupied > as_int(rack, "spaces"),
            "occupied spaces exceed rack capacity",
            code="rack_overfull",
        )
        return apply(
            conn,
            "cycle_rack",
            rack_id,
            actor,
            occupied=occupied,
            status="full" if occupied == as_int(rack, "spaces") else "available",
        )


def register_locker(conn: sqlite3.Connection, *, actor: str, site_id: int, label: str) -> Record:
    """Register a bike locker."""
    return create_child(
        conn,
        actor,
        "bike_locker",
        "site",
        site_id,
        "site_id",
        label=require_text(label, "a locker carries a label", code="blank_locker_label"),
        status="free",
    )


def allocate_locker(
    conn: sqlite3.Connection, locker_id: int, *, actor: str, holder: str, allocated_on: date
) -> Record:
    """Allocate a free locker to a holder."""
    return move_record(
        conn,
        "bike_locker",
        locker_id,
        actor,
        ("free",),
        "allocated",
        verb="allocate",
        holder=require_text(holder, "a locker names its holder", code="blank_locker_holder"),
        allocated_on=allocated_on.isoformat(),
    )


def cyclerack_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Rack occupancy and locker use."""
    cyclerack_period = checked_period(start, end)
    racks = grouped_rows(conn, "cycle_rack", "status", sums=("spaces", "occupied"))
    lockers = grouped_rows(conn, "bike_locker", "status")
    return {
        "period": cyclerack_period,
        "rack_count": rows_total(racks),
        "occupancy_permille": permille_of(rows_sum(racks, "occupied"), rows_sum(racks, "spaces")),
        "locker_count": rows_total(lockers),
        "allocated_lockers": rows_share(lockers, "status", "allocated"),
    }


def cyclerack_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Cyclerack trend against the previous equal period.

    The cyclerack metrics for ``start``..``end`` beside the equal
    window before it, one delta per cyclerack metric.
    """
    return period_trend(conn, start, end, cyclerack_report)

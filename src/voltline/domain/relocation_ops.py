"""Relocation operations: planning, transport, installation.

Installing a relocated charger moves its site in the same
transaction, so the network never shows it in two places.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    grouped_counts,
    load,
    require_text,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, load_in_status, move_record, refuse_when
from voltline.errors import ValidationError
from voltline.queries import grouped_rows
from voltline.store import Record, transaction


def plan_relocation(
    conn: sqlite3.Connection,
    *,
    actor: str,
    charge_point_id: int,
    site_id: int,
    reason: str,
    planned_on: date,
    cost_cents: int = 0,
) -> Record:
    """Plan moving a charger to another site."""
    refuse_when(
        cost_cents < 0,
        "cost must not be negative",
        code="bad_relocation_cost",
        error=ValidationError,
    )
    stated_reason = require_text(reason, "a move states its reason", code="blank_relocation_reason")
    with transaction(conn):
        charger = load(conn, "charge_point", charge_point_id)
        destination = load(conn, "site", site_id)
        refuse_when(
            as_int(charger, "site_id") == site_id,
            "charger already at that site",
            code="charger_already_there",
        )
        live = conn.execute(
            "SELECT id FROM charger_relocations WHERE charge_point_id = ?"
            " AND status IN ('planned', 'in_transit')",
            (charge_point_id,),
        ).fetchone()
        refuse_when(
            live is not None, "charger already has a live move", code="relocation_in_progress"
        )
        return create_child(
            conn,
            actor,
            "charger_relocation",
            "charge_point",
            charge_point_id,
            "charge_point_id",
            site_id=as_int(destination, "id"),
            status="planned",
            reason=stated_reason,
            planned_on=planned_on.isoformat(),
            cost_cents=cost_cents,
        )


def book_transport(
    conn: sqlite3.Connection,
    relocation_id: int,
    *,
    actor: str,
    carrier: str,
    collect_on: date,
    deliver_on: date,
) -> Record:
    """Book transport for a planned relocation."""
    refuse_when(
        deliver_on < collect_on,
        "delivery before collection",
        code="deliver_before_collect",
        error=ValidationError,
    )
    named_carrier = require_text(carrier, "transport names its carrier", code="blank_carrier")
    with transaction(conn):
        load_in_status(
            conn,
            "charger_relocation",
            relocation_id,
            ("planned",),
            f"cannot book transport for charger_relocation {relocation_id}"
            " while it is {status} (allowed: planned)",
            code="invalid_state",
        )
        return create_child(
            conn,
            actor,
            "relocation_transport",
            "charger_relocation",
            relocation_id,
            "charger_relocation_id",
            status="booked",
            carrier=named_carrier,
            collect_on=collect_on.isoformat(),
            deliver_on=deliver_on.isoformat(),
        )


def collect_charger(conn: sqlite3.Connection, relocation_id: int, *, actor: str) -> Record:
    """Mark a charger collected and in transit."""
    return move_record(
        conn,
        "charger_relocation",
        relocation_id,
        actor,
        ("planned",),
        "in_transit",
        f"cannot collect charger_relocation {relocation_id} while it is"
        " {status} (allowed: planned)",
        code="invalid_state",
    )


def install_charger(
    conn: sqlite3.Connection, relocation_id: int, *, actor: str, installed_on: date
) -> Record:
    """Install the charger at its destination site."""
    with transaction(conn):
        relocation = load_in_status(
            conn,
            "charger_relocation",
            relocation_id,
            ("in_transit",),
            f"cannot install charger_relocation {relocation_id}"
            " while it is {status} (allowed: in_transit)",
            code="invalid_state",
        )
        apply(
            conn,
            "charge_point",
            as_int(relocation, "charge_point_id"),
            actor,
            site_id=as_int(relocation, "site_id"),
        )
        return apply(
            conn,
            "charger_relocation",
            relocation_id,
            actor,
            status="installed",
            installed_on=installed_on.isoformat(),
        )


def relocation_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Relocations planned and their cost in a period."""
    period = checked_period(start, end)
    moves = grouped_rows(
        conn,
        "charger_relocation",
        "status",
        date_field="planned_on",
        period=period,
        sums=("cost_cents",),
    )
    return {
        "period": period,
        "move_count": rows_total(moves),
        "moves_by_status": grouped_counts(moves),
        "cost_cents": rows_sum(moves, "cost_cents"),
    }

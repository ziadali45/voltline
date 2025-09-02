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
    count_by,
    insert,
    load,
    require_status,
    require_text,
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def plan_relocation(conn: sqlite3.Connection, *, actor: str,
                    charge_point_id: int, site_id: int, reason: str,
                    planned_on: date,
                    cost_cents: int = 0) -> Record:
    """Plan moving a charger to another site."""
    if cost_cents < 0:
        raise ValidationError("cost must not be negative",
                              code="bad_relocation_cost")
    stated_reason = require_text(reason, "a move states its reason",
                                 code="blank_relocation_reason")
    with transaction(conn):
        charger = load(conn, "charge_point", charge_point_id)
        destination = load(conn, "site", site_id)
        if as_int(charger, "site_id") == site_id:
            raise StateError("charger already at that site",
                             code="charger_already_there")
        live = conn.execute(
            "SELECT id FROM charger_relocations"
            " WHERE charge_point_id = ?"
            " AND status IN ('planned', 'in_transit')",
            (charge_point_id,)).fetchone()
        if live is not None:
            raise StateError("charger already has a live move",
                             code="relocation_in_progress")
        return insert(conn, "charger_relocation", actor,
                      charge_point_id=charge_point_id,
                      site_id=as_int(destination, "id"),
                      status="planned", reason=stated_reason,
                      planned_on=planned_on.isoformat(),
                      cost_cents=cost_cents)


def book_transport(conn: sqlite3.Connection, relocation_id: int, *,
                   actor: str, carrier: str, collect_on: date,
                   deliver_on: date) -> Record:
    """Book transport for a planned relocation."""
    if deliver_on < collect_on:
        raise ValidationError("delivery before collection",
                              code="deliver_before_collect")
    named_carrier = require_text(carrier,
                                 "transport names its carrier",
                                 code="blank_carrier")
    with transaction(conn):
        relocation = load(conn, "charger_relocation", relocation_id)
        require_status(relocation, "charger_relocation",
                       ("planned",), "book transport for")
        return insert(conn, "relocation_transport", actor,
                      charger_relocation_id=relocation_id,
                      status="booked", carrier=named_carrier,
                      collect_on=collect_on.isoformat(),
                      deliver_on=deliver_on.isoformat())


def collect_charger(conn: sqlite3.Connection, relocation_id: int, *,
                    actor: str) -> Record:
    """Mark a charger collected and in transit."""
    return transition(conn, "charger_relocation", relocation_id,
                      actor=actor, allowed=("planned",),
                      target="in_transit", verb="collect")


def install_charger(conn: sqlite3.Connection, relocation_id: int, *,
                    actor: str, installed_on: date) -> Record:
    """Install the charger at its destination site."""
    with transaction(conn):
        relocation = load(conn, "charger_relocation", relocation_id)
        require_status(relocation, "charger_relocation",
                       ("in_transit",), "install")
        apply(conn, "charge_point",
              as_int(relocation, "charge_point_id"), actor,
              site_id=as_int(relocation, "site_id"))
        return apply(conn, "charger_relocation", relocation_id, actor,
                     status="installed",
                     installed_on=installed_on.isoformat())


def relocation_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Relocations planned and their cost in a period."""
    move_period = checked_period(start, end)
    moves = conn.execute(
        "SELECT status, cost_cents FROM charger_relocations"
        " WHERE planned_on >= ? AND planned_on <= ?",
        (move_period[0], move_period[1])).fetchall()
    return {"period": move_period, "move_count": len(moves),
            "moves_by_status": count_by(row["status"] for row in moves),
            "cost_cents": sum(int(row["cost_cents"]) for row in moves)}

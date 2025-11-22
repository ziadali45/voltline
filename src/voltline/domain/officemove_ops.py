"""Office move operations: moves, crates, desks, budget."""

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
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def plan_move(conn: sqlite3.Connection, *, actor: str,
              from_location: str, to_location: str,
              move_on: date, budget_cents: int) -> Record:
    """Plan an office relocation."""
    if budget_cents < 0:
        raise ValidationError("budget must not be negative",
                              code="bad_move_budget")
    with transaction(conn):
        return insert(conn, "office_move", actor,
                      from_location=require_text(
                          from_location, "a move names its origin",
                          code="blank_from_location"),
                      to_location=require_text(
                          to_location, "a move names its destination",
                          code="blank_to_location"),
                      status="planned",
                      move_on=move_on.isoformat(),
                      budget_cents=budget_cents, spent_cents=0)


def record_spend(conn: sqlite3.Connection, move_id: int, *,
                 actor: str, amount_cents: int) -> Record:
    """Record move spend against budget."""
    if amount_cents <= 0:
        raise ValidationError("spend must be positive",
                              code="bad_move_spend")
    with transaction(conn):
        move = load(conn, "office_move", move_id)
        require_status(move, "office_move",
                       ("planned", "packing", "moved"), "spend on")
        spent = as_int(move, "spent_cents") + amount_cents
        if spent > as_int(move, "budget_cents"):
            raise StateError("move budget exceeded",
                             code="move_budget_exceeded")
        return apply(conn, "office_move", move_id, actor,
                     spent_cents=spent)


def pack_crate(conn: sqlite3.Connection, *, actor: str,
               crate_code: str, contents: str,
               packed_on: date) -> Record:
    """Pack a moving crate."""
    named_crate = require_text(crate_code, "a crate needs its code",
                               code="blank_crate_code")
    with transaction(conn):
        clash = conn.execute(
            "SELECT id FROM move_crates WHERE crate_code = ?",
            (named_crate,)).fetchone()
        if clash is not None:
            raise StateError("crate code already used",
                             code="crate_code_taken")
        return insert(conn, "move_crate", actor,
                      crate_code=named_crate,
                      contents=require_text(
                          contents, "a crate lists its contents",
                          code="blank_crate_contents"),
                      status="packed",
                      packed_on=packed_on.isoformat())


def deliver_crate(conn: sqlite3.Connection, crate_id: int, *,
                  actor: str) -> Record:
    """Mark a crate delivered."""
    with transaction(conn):
        crate = load(conn, "move_crate", crate_id)
        require_status(crate, "move_crate",
                       ("packed", "in_transit"), "deliver")
        return apply(conn, "move_crate", crate_id, actor,
                     status="delivered")


def assign_desk(conn: sqlite3.Connection, *, actor: str,
                staff_name: str, desk_code: str,
                assigned_on: date) -> Record:
    """Assign a desk, refusing double assignment."""
    named_desk = require_text(desk_code, "a desk needs its code",
                              code="blank_desk_code")
    with transaction(conn):
        clash = conn.execute(
            "SELECT id FROM desk_assignments WHERE desk_code = ?",
            (named_desk,)).fetchone()
        if clash is not None:
            raise StateError("desk already assigned",
                             code="desk_taken")
        return insert(conn, "desk_assignment", actor,
                      staff_name=require_text(
                          staff_name, "a desk names its occupant",
                          code="blank_staff_name"),
                      desk_code=named_desk,
                      assigned_on=assigned_on.isoformat())


def officemove_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Moves, crate delivery and budget use in a period."""
    move_period = checked_period(start, end)
    moves = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(budget_cents) AS budget,"
        " SUM(spent_cents) AS spent FROM office_moves"
        " WHERE move_on >= ? AND move_on <= ? GROUP BY status",
        (move_period[0], move_period[1])).fetchall()
    crates = conn.execute(
        "SELECT status, COUNT(*) AS n FROM move_crates"
        " WHERE packed_on >= ? AND packed_on <= ? GROUP BY status",
        (move_period[0], move_period[1])).fetchall()
    budget = sum(int(row["budget"]) for row in moves)
    spent = sum(int(row["spent"]) for row in moves)
    crate_count = sum(int(row["n"]) for row in crates)
    return {"period": move_period,
            "move_count": sum(int(row["n"]) for row in moves),
            "budget_used_permille": permille_of(spent, budget),
            "crate_count": crate_count,
            "delivered_permille": permille_of(
                sum(int(row["n"]) for row in crates
                    if row["status"] == "delivered"), crate_count)}

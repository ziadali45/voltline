"""Office move operations: moves, crates, desks, budget."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    permille_of,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import load_in_status, move_record, refuse_when, require_unique
from voltline.errors import ValidationError
from voltline.queries import grouped_rows
from voltline.store import Record, transaction


def plan_move(conn: sqlite3.Connection, *, actor: str, from_location: str, to_location: str,
              move_on: date, budget_cents: int) -> Record:
    """Plan an office relocation."""
    refuse_when(budget_cents < 0, "budget must not be negative", code="bad_move_budget",
                error=ValidationError)
    with transaction(conn):
        return insert(conn, "office_move", actor,
                      from_location=require_text(from_location, "a move names its origin",
                                                 code="blank_from_location"),
                      to_location=require_text(to_location, "a move names its destination",
                                               code="blank_to_location"),
                      status="planned", move_on=move_on.isoformat(),
                      budget_cents=budget_cents, spent_cents=0)


def record_spend(conn: sqlite3.Connection, move_id: int, *, actor: str,
                 amount_cents: int) -> Record:
    """Record move spend against budget."""
    refuse_when(amount_cents <= 0, "spend must be positive", code="bad_move_spend",
                error=ValidationError)
    with transaction(conn):
        move = load_in_status(conn, "office_move", move_id, ("planned", "packing", "moved"),
                              f"cannot spend on office_move {move_id} while it is"
                              " {status} (allowed: planned, packing, moved)",
                              code="invalid_state")
        spent = as_int(move, "spent_cents") + amount_cents
        refuse_when(spent > as_int(move, "budget_cents"), "move budget exceeded",
                    code="move_budget_exceeded")
        return apply(conn, "office_move", move_id, actor, spent_cents=spent)


def pack_crate(conn: sqlite3.Connection, *, actor: str, crate_code: str, contents: str,
               packed_on: date) -> Record:
    """Pack a moving crate."""
    named_crate = require_text(crate_code, "a crate needs its code", code="blank_crate_code")
    with transaction(conn):
        require_unique(conn, "move_crate", "crate code already used", code="crate_code_taken",
                       crate_code=named_crate)
        return insert(conn, "move_crate", actor, crate_code=named_crate,
                      contents=require_text(contents, "a crate lists its contents",
                                            code="blank_crate_contents"),
                      status="packed", packed_on=packed_on.isoformat())


def deliver_crate(conn: sqlite3.Connection, crate_id: int, *, actor: str) -> Record:
    """Mark a crate delivered."""
    return move_record(conn, "move_crate", crate_id, actor, ("packed", "in_transit"),
                       "delivered",
                       f"cannot deliver move_crate {crate_id} while it is"
                       " {status} (allowed: packed, in_transit)", code="invalid_state")


def assign_desk(conn: sqlite3.Connection, *, actor: str, staff_name: str, desk_code: str,
                assigned_on: date) -> Record:
    """Assign a desk, refusing double assignment."""
    named_desk = require_text(desk_code, "a desk needs its code", code="blank_desk_code")
    with transaction(conn):
        require_unique(conn, "desk_assignment", "desk already assigned", code="desk_taken",
                       desk_code=named_desk)
        return insert(conn, "desk_assignment", actor,
                      staff_name=require_text(staff_name, "a desk names its occupant",
                                              code="blank_staff_name"),
                      desk_code=named_desk, assigned_on=assigned_on.isoformat())


def officemove_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Moves, crate delivery and budget use in a period."""
    move_period = checked_period(start, end)
    moves = grouped_rows(conn, "office_move", "status", date_field="move_on", period=move_period,
                         sums=("budget_cents", "spent_cents"))
    crates = grouped_rows(conn, "move_crate", "status", date_field="packed_on", period=move_period)
    crate_count = rows_total(crates)
    return {"period": move_period, "move_count": rows_total(moves),
            "budget_used_permille": permille_of(rows_sum(moves, "spent_cents"),
                                                rows_sum(moves, "budget_cents")),
            "crate_count": crate_count,
            "delivered_permille": permille_of(rows_share(crates, "status", "delivered"),
                                              crate_count)}

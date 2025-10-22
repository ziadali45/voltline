"""Staff operations: rosters, appraisals, exit themes."""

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
from voltline.specs_staff import EXIT_THEMES, RATINGS, SHIFT_KINDS
from voltline.store import Record, transaction


def roster_shift(conn: sqlite3.Connection, *, actor: str,
                 site_id: int, staff_name: str, kind: str,
                 shift_on: date, hours: int) -> Record:
    """Roster a staff shift, refusing double-booking."""
    if kind not in SHIFT_KINDS:
        raise ValidationError(f"unknown shift kind {kind!r}",
                              code="bad_shift_kind")
    if not 1 <= hours <= 16:
        raise ValidationError("shift hours must be 1 to 16",
                              code="bad_shift_hours")
    named_staff = require_text(staff_name,
                               "a shift names its staff member",
                               code="blank_staff_name")
    with transaction(conn):
        site = load(conn, "site", site_id)
        clash = conn.execute(
            "SELECT id FROM shifts WHERE staff_name = ?"
            " AND shift_on = ? AND status = 'rostered'",
            (named_staff, shift_on.isoformat())).fetchone()
        if clash is not None:
            raise StateError("staff member already rostered that day",
                             code="shift_clash")
        return insert(conn, "shift", actor,
                      site_id=as_int(site, "id"),
                      staff_name=named_staff, kind=kind,
                      status="rostered",
                      shift_on=shift_on.isoformat(), hours=hours)


def record_shift_outcome(conn: sqlite3.Connection, shift_id: int, *,
                         actor: str, outcome: str) -> Record:
    """Mark a shift worked or absent."""
    if outcome not in ("worked", "absent"):
        raise ValidationError(f"unknown outcome {outcome!r}",
                              code="bad_shift_outcome")
    with transaction(conn):
        shift = load(conn, "shift", shift_id)
        require_status(shift, "shift", ("rostered",), "record")
        return apply(conn, "shift", shift_id, actor, status=outcome)


def hold_appraisal(conn: sqlite3.Connection, *, actor: str,
                   staff_name: str, reviewer: str, rating: str,
                   scheduled_on: date, held_on: date) -> Record:
    """Record a held appraisal with its rating."""
    if rating not in RATINGS:
        raise ValidationError(f"unknown rating {rating!r}",
                              code="bad_rating")
    with transaction(conn):
        return insert(conn, "appraisal", actor,
                      staff_name=require_text(
                          staff_name, "an appraisal names staff",
                          code="blank_staff_name"),
                      reviewer=require_text(
                          reviewer, "an appraisal names its reviewer",
                          code="blank_reviewer"),
                      status="held", rating=rating,
                      scheduled_on=scheduled_on.isoformat(),
                      held_on=held_on.isoformat())


def record_exit(conn: sqlite3.Connection, *, actor: str,
                staff_name: str, theme: str,
                interviewed_on: date,
                would_return: bool = False) -> Record:
    """Record an exit interview theme."""
    if theme not in EXIT_THEMES:
        raise ValidationError(f"unknown exit theme {theme!r}",
                              code="bad_exit_theme")
    with transaction(conn):
        return insert(conn, "exit_interview", actor,
                      staff_name=require_text(
                          staff_name, "an exit interview names staff",
                          code="blank_staff_name"),
                      theme=theme,
                      interviewed_on=interviewed_on.isoformat(),
                      would_return=1 if would_return else 0)


def staff_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Shift attendance, ratings and exit themes in a period."""
    roster_period = checked_period(start, end)
    shifts = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(hours) AS hours"
        " FROM shifts WHERE shift_on >= ? AND shift_on <= ?"
        " GROUP BY status",
        (roster_period[0], roster_period[1])).fetchall()
    exits = conn.execute(
        "SELECT theme, COUNT(*) AS n, SUM(would_return) AS returns"
        " FROM exit_interviews WHERE interviewed_on >= ?"
        " AND interviewed_on <= ? GROUP BY theme",
        (roster_period[0], roster_period[1])).fetchall()
    worked = sum(int(row["n"]) for row in shifts
                 if row["status"] == "worked")
    decided = worked + sum(int(row["n"]) for row in shifts
                           if row["status"] == "absent")
    exit_count = sum(int(row["n"]) for row in exits)
    return {"period": roster_period,
            "shift_count": sum(int(row["n"]) for row in shifts),
            "attendance_permille": permille_of(worked, decided),
            "exit_count": exit_count,
            "would_return_permille": permille_of(
                sum(int(row["returns"]) for row in exits), exit_count)}

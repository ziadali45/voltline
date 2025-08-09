"""Timesheet operations: submission, overtime, leave.

Approved overtime adds to the week's overtime minutes in the
same transaction; leave cannot be taken beyond entitlement.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    insert,
    require_text,
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

LEAVE_KINDS = ("annual", "sick", "parental", "unpaid")
MAX_WEEK_MINUTES = 7 * 24 * 60


def open_timesheet(conn: sqlite3.Connection, *, actor: str,
                   staff_name: str, week_starting: date,
                   regular_minutes: int = 0) -> Record:
    """Open a weekly timesheet for a staff member."""
    if not 0 <= regular_minutes <= MAX_WEEK_MINUTES:
        raise ValidationError("regular minutes outside a week",
                              code="bad_regular_minutes")
    named_staff = require_text(staff_name,
                               "a timesheet names its staff member",
                               code="blank_staff_name")
    with transaction(conn):
        clash = conn.execute(
            "SELECT id FROM timesheets WHERE staff_name = ?"
            " AND week_starting = ?",
            (named_staff, week_starting.isoformat())).fetchone()
        if clash is not None:
            raise StateError("timesheet already exists that week",
                             code="timesheet_exists")
        return insert(conn, "timesheet", actor, status="draft",
                      staff_name=named_staff,
                      week_starting=week_starting.isoformat(),
                      regular_minutes=regular_minutes)


def submit_timesheet(conn: sqlite3.Connection, timesheet_id: int, *,
                     actor: str) -> Record:
    """Submit a draft timesheet for approval."""
    return transition(conn, "timesheet", timesheet_id, actor=actor,
                      allowed=("draft", "rejected"),
                      target="submitted", verb="submit")


def approve_timesheet(conn: sqlite3.Connection, timesheet_id: int, *,
                      actor: str, approved: bool = True) -> Record:
    """Approve or reject a submitted timesheet."""
    return transition(conn, "timesheet", timesheet_id, actor=actor,
                      allowed=("submitted",),
                      target="approved" if approved else "rejected",
                      verb="approve")


def request_overtime(conn: sqlite3.Connection, *, actor: str,
                     staff_name: str, worked_on: date, minutes: int,
                     reason: str) -> Record:
    """Request approval for overtime worked."""
    if minutes < 1:
        raise ValidationError("overtime is at least a minute",
                              code="bad_overtime_minutes")
    named_staff = require_text(staff_name,
                               "overtime names its staff member",
                               code="blank_staff_name")
    stated_reason = require_text(reason, "overtime states its reason",
                                 code="blank_overtime_reason")
    with transaction(conn):
        return insert(conn, "overtime_request", actor,
                      status="requested", staff_name=named_staff,
                      worked_on=worked_on.isoformat(),
                      minutes=minutes, reason=stated_reason)

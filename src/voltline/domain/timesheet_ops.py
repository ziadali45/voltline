"""Timesheet operations: submission, overtime, leave.

Approved overtime adds to the week's overtime minutes in the
same transaction; leave cannot be taken beyond entitlement.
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


def decide_overtime(conn: sqlite3.Connection, request_id: int, *,
                    actor: str, approved: bool) -> Record:
    """Approve overtime, adding it to that week's timesheet."""
    with transaction(conn):
        request = load(conn, "overtime_request", request_id)
        require_status(request, "overtime_request", ("requested",),
                       "decide")
        decided = apply(conn, "overtime_request", request_id, actor,
                        status="approved" if approved else "declined")
        if approved:
            sheet = conn.execute(
                "SELECT id, overtime_minutes FROM timesheets"
                " WHERE staff_name = ? AND week_starting <= ?"
                " ORDER BY week_starting DESC LIMIT 1",
                (request["staff_name"],
                 request["worked_on"])).fetchone()
            if sheet is not None:
                apply(conn, "timesheet", int(sheet["id"]), actor,
                      overtime_minutes=int(sheet["overtime_minutes"])
                      + as_int(request, "minutes"))
        return decided


def set_leave(conn: sqlite3.Connection, *, actor: str,
              staff_name: str, kind: str, year: int,
              entitlement_days: int) -> Record:
    """Set a leave entitlement for a person and year."""
    if kind not in LEAVE_KINDS:
        raise ValidationError(f"unknown leave kind {kind!r}",
                              code="bad_leave_kind")
    if entitlement_days < 0:
        raise ValidationError("entitlement must not be negative",
                              code="bad_entitlement")
    named_staff = require_text(staff_name,
                               "leave names its staff member",
                               code="blank_staff_name")
    with transaction(conn):
        clash = conn.execute(
            "SELECT id FROM leave_balances WHERE staff_name = ?"
            " AND kind = ? AND year = ?",
            (named_staff, kind, year)).fetchone()
        if clash is not None:
            raise StateError("leave balance already set",
                             code="leave_balance_exists")
        return insert(conn, "leave_balance", actor,
                      staff_name=named_staff, kind=kind, year=year,
                      entitlement_days=entitlement_days)


def take_leave(conn: sqlite3.Connection, balance_id: int, *,
               actor: str, days: int) -> Record:
    """Take leave against a balance, refusing over-entitlement."""
    if days < 1:
        raise ValidationError("leave is at least a day",
                              code="bad_leave_days")
    with transaction(conn):
        balance = load(conn, "leave_balance", balance_id)
        remaining = (as_int(balance, "entitlement_days")
                     - as_int(balance, "taken_days"))
        if days > remaining:
            raise StateError(f"only {remaining} days remain",
                             code="leave_exceeds_entitlement")
        return apply(conn, "leave_balance", balance_id, actor,
                     taken_days=as_int(balance, "taken_days") + days)


def timesheet_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Hours and overtime approvals in a period."""
    sheet_period = checked_period(start, end)
    sheets = conn.execute(
        "SELECT status, regular_minutes, overtime_minutes"
        " FROM timesheets WHERE week_starting >= ?"
        " AND week_starting <= ?",
        (sheet_period[0], sheet_period[1])).fetchall()
    overtime = conn.execute(
        "SELECT status, minutes FROM overtime_requests"
        " WHERE worked_on >= ? AND worked_on <= ?",
        (sheet_period[0], sheet_period[1])).fetchall()
    return {"period": sheet_period, "sheet_count": len(sheets),
            "sheets_by_status": count_by(row["status"]
                                         for row in sheets),
            "regular_minutes": sum(int(row["regular_minutes"])
                                   for row in sheets),
            "overtime_minutes": sum(int(row["minutes"])
                                    for row in overtime
                                    if row["status"] == "approved")}

"""Timesheet specs: staff time, overtime and leave balances.

Field and support staff log time against work; overtime is
approved separately and leave balances are tracked per person.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, status, text

TIMESHEET_STATUSES = ("draft", "submitted", "approved", "rejected")
OVERTIME_STATUSES = ("requested", "approved", "declined", "paid")
LEAVE_KINDS = ("annual", "sick", "parental", "unpaid")

TIMESHEET = entity(
    "timesheet",
    "timesheets",
    "A week of staff time.",
    status(TIMESHEET_STATUSES, "draft"),
    text("staff_name", required=True, max_length=120, indexed=True),
    day("week_starting", required=True, indexed=True),
    integer("regular_minutes", default=0, minimum=0),
    integer("overtime_minutes", default=0, minimum=0, protected=True),
)

OVERTIME_REQUEST = entity(
    "overtime_request",
    "overtime_requests",
    "Overtime worked beyond contracted hours.",
    status(OVERTIME_STATUSES, "requested"),
    text("staff_name", required=True, max_length=120, indexed=True),
    day("worked_on", required=True, indexed=True),
    integer("minutes", required=True, minimum=1),
    text("reason", required=True, max_length=500),
)

LEAVE_BALANCE = entity(
    "leave_balance",
    "leave_balances",
    "Leave entitlement and usage for a person and year.",
    text("staff_name", required=True, max_length=120, indexed=True),
    enum("kind", LEAVE_KINDS, required=True, indexed=True),
    integer("year", required=True, minimum=2000, maximum=2100),
    integer("entitlement_days", required=True, minimum=0),
    integer("taken_days", default=0, minimum=0, protected=True),
)

TIMESHEET_ENTITIES = (TIMESHEET, OVERTIME_REQUEST, LEAVE_BALANCE)

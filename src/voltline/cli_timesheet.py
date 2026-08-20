"""Timesheet CLI verbs: sheets, overtime and leave."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, bool_arg, date_arg, period_verb
from voltline.domain import timesheet_ops
from voltline.specs_timesheet import LEAVE_KINDS

TIMESHEET_VERBS: tuple[Verb, ...] = (
    Verb(
        "timesheet",
        "open",
        "open a timesheet",
        timesheet_ops.open_timesheet,
        args=(
            arg("--staff-name", required=True),
            arg("--week-starting", date_arg, required=True),
            arg("--regular-minutes", int, default=0),
        ),
    ),
    Verb("timesheet", "submit", "submit a timesheet", timesheet_ops.submit_timesheet, with_id=True),
    Verb(
        "timesheet",
        "approve",
        "approve or reject a sheet",
        timesheet_ops.approve_timesheet,
        with_id=True,
        args=(arg("--approved", bool_arg, default=True),),
    ),
    Verb(
        "overtime-request",
        "request",
        "request overtime",
        timesheet_ops.request_overtime,
        args=(
            arg("--staff-name", required=True),
            arg("--worked-on", date_arg, required=True),
            arg("--minutes", int, required=True),
            arg("--reason", required=True),
        ),
    ),
    Verb(
        "overtime-request",
        "decide",
        "decide overtime",
        timesheet_ops.decide_overtime,
        with_id=True,
        args=(arg("--approved", bool_arg, required=True),),
    ),
    Verb(
        "leave-balance",
        "set",
        "set leave entitlement",
        timesheet_ops.set_leave,
        args=(
            arg("--staff-name", required=True),
            arg("--kind", required=True, choices=LEAVE_KINDS),
            arg("--year", int, required=True),
            arg("--entitlement-days", int, required=True),
        ),
    ),
    Verb(
        "leave-balance",
        "take",
        "take leave days",
        timesheet_ops.take_leave,
        with_id=True,
        args=(arg("--days", int, required=True),),
    ),
    period_verb("timesheet", "report", "hours in a period", timesheet_ops.timesheet_report),
)

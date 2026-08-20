"""Workplace CLI verbs: schemes, enrolments, allowance periods."""

from __future__ import annotations

from voltline.cli_common import (
    CUSTOMER_ID_ARG,
    PERIOD_END_ARG,
    PERIOD_START_ARG,
    SITE_ID_ARG,
    STARTS_ON_ARG,
    WITHIN_DAYS_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    today_verb,
)
from voltline.domain import workplace_ops

WORKPLACE_VERBS: tuple[Verb, ...] = (
    Verb(
        "workplace-scheme",
        "open",
        "open a workplace scheme",
        workplace_ops.create_scheme,
        args=(
            SITE_ID_ARG,
            arg("--employer-name", required=True),
            arg("--monthly-allowance-mwh", int, required=True),
            STARTS_ON_ARG,
            arg("--overage-cents-per-kwh", int, default=0),
            arg("--ends-on", date_arg),
        ),
    ),
    Verb(
        "workplace-scheme",
        "set-status",
        "activate, suspend or end a scheme",
        workplace_ops.set_scheme_status,
        with_id=True,
        args=(
            arg("--status", required=True, choices=("active", "suspended", "ended")),
            arg("--reason"),
        ),
    ),
    Verb(
        "workplace-scheme",
        "enrol",
        "enrol an employee in a scheme",
        workplace_ops.enrol_employee,
        with_id=True,
        args=(
            CUSTOMER_ID_ARG,
            arg("--employee-ref", required=True),
            arg("--enrolled-on", date_arg, required=True),
        ),
    ),
    Verb(
        "workplace-enrolment",
        "set-status",
        "activate, pause or end an enrolment",
        workplace_ops.set_enrolment_status,
        with_id=True,
        args=(
            arg("--status", required=True, choices=("active", "paused", "left")),
            arg("--on", date_arg),
            arg("--reason"),
        ),
    ),
    Verb(
        "workplace-enrolment",
        "open-period",
        "open an allowance month for an enrolment",
        workplace_ops.open_period,
        with_id=True,
        args=(PERIOD_START_ARG, PERIOD_END_ARG),
    ),
    Verb(
        "allowance-period",
        "preview",
        "live usage of an allowance period",
        workplace_ops.preview_period,
        with_id=True,
        actor=False,
    ),
    Verb(
        "allowance-period",
        "close",
        "close an allowance month and freeze overage",
        workplace_ops.close_period,
        with_id=True,
    ),
    today_verb(
        "workplace-scheme",
        "summary",
        "enrolments and overage for one scheme",
        workplace_ops.scheme_summary,
        with_id=True,
    ),
    today_verb(
        "allowance-period",
        "closing",
        "open periods ending inside the horizon",
        workplace_ops.periods_closing,
        extra=(WITHIN_DAYS_ARG,),
    ),
    period_verb(
        "allowance-period",
        "report",
        "allowance use and overage in a period",
        workplace_ops.workplace_report,
    ),
)

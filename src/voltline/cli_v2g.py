"""V2G CLI verbs: enrolments, dispatches, earnings payout."""

from __future__ import annotations

from voltline.cli_common import (
    CUSTOMER_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    reason_verb,
    today_verb,
    ts_arg,
)
from voltline.domain import v2g_ops

V2G_VERBS: tuple[Verb, ...] = (
    Verb(
        "v2g-enrolment",
        "enrol",
        "enrol a vehicle for discharge",
        v2g_ops.enrol_vehicle,
        args=(
            CUSTOMER_ID_ARG,
            arg("--vehicle-id", int, required=True),
            arg("--min-soc-percent", int, required=True),
            arg("--max-discharge-kw", int, required=True),
            arg("--price-cents-per-kwh", int, required=True),
            arg("--enrolled-on", date_arg, required=True),
        ),
    ),
    Verb(
        "v2g-enrolment",
        "activate",
        "activate a V2G enrolment",
        v2g_ops.activate_enrolment,
        with_id=True,
    ),
    reason_verb(
        "v2g-enrolment",
        "pause",
        "pause dispatch for an enrolment with grounds",
        v2g_ops.pause_enrolment,
    ),
    Verb(
        "v2g-enrolment",
        "withdraw",
        "withdraw a vehicle from V2G",
        v2g_ops.withdraw_enrolment,
        with_id=True,
        args=(arg("--withdrawn-on", date_arg, required=True),),
    ),
    Verb(
        "v2g-enrolment",
        "schedule",
        "schedule a discharge window",
        v2g_ops.schedule_dispatch,
        with_id=True,
        args=(
            arg("--starts-at", ts_arg, required=True),
            arg("--ends-at", ts_arg, required=True),
            arg("--target-kw", int, required=True),
        ),
    ),
    Verb(
        "v2g-dispatch",
        "start",
        "begin discharging a dispatch",
        v2g_ops.start_dispatch,
        with_id=True,
        args=(arg("--start-soc-percent", int, required=True),),
    ),
    Verb(
        "v2g-dispatch",
        "complete",
        "complete a dispatch and accrue earnings",
        v2g_ops.complete_dispatch,
        with_id=True,
        args=(
            arg("--end-soc-percent", int, required=True),
            arg("--discharged-mwh", int, required=True),
            arg("--completed-on", date_arg, required=True),
        ),
    ),
    reason_verb(
        "v2g-dispatch", "fail", "mark a dispatch failed with grounds", v2g_ops.fail_dispatch
    ),
    Verb(
        "v2g-dispatch",
        "cancel",
        "cancel a scheduled dispatch",
        v2g_ops.cancel_dispatch,
        with_id=True,
    ),
    Verb(
        "customer",
        "pay-v2g-earnings",
        "pay all accrued V2G earnings for a customer",
        v2g_ops.pay_earnings,
        with_id=True,
        args=(arg("--paid-on", date_arg, required=True), arg("--payout-reference", required=True)),
    ),
    Verb("v2g-earning", "void", "void an accrued V2G earning", v2g_ops.void_earning, with_id=True),
    today_verb(
        "v2g-enrolment",
        "summary",
        "dispatches, energy and earnings for an enrolment",
        v2g_ops.enrolment_summary,
        with_id=True,
    ),
    today_verb(
        "v2g-dispatch",
        "upcoming",
        "scheduled dispatches inside the horizon",
        v2g_ops.upcoming_dispatches,
        extra=(arg("--within-days", int, default=7),),
    ),
    period_verb(
        "v2g-dispatch",
        "report",
        "dispatch reliability and earnings in a period",
        v2g_ops.v2g_report,
    ),
)

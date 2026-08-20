"""Parking CLI verbs: permits, fines and bay obstructions."""

from __future__ import annotations

from voltline.cli_common import (
    AMOUNT_CENTS_ARG,
    EXPIRES_ON_ARG,
    ISSUED_ON_ARG,
    PAID_ON_ARG,
    SITE_ID_ARG,
    STARTS_ON_ARG,
    Verb,
    arg,
    bool_arg,
    date_arg,
    period_verb,
    sweep_verb,
    today_verb,
)
from voltline.domain import parking_ops
from voltline.specs_parking import FINE_REASONS, PERMIT_TYPES

PARKING_VERBS: tuple[Verb, ...] = (
    Verb(
        "parking-permit",
        "issue",
        "issue a parking permit",
        parking_ops.issue_permit,
        args=(
            SITE_ID_ARG,
            arg("--plate", required=True),
            arg("--permit-type", required=True, choices=PERMIT_TYPES),
            STARTS_ON_ARG,
            EXPIRES_ON_ARG,
            arg("--fee-cents", int, default=0),
            arg("--customer-id", int),
        ),
    ),
    Verb(
        "parking-permit",
        "revoke",
        "revoke a parking permit",
        parking_ops.revoke_permit,
        with_id=True,
    ),
    sweep_verb(
        "parking-permit",
        "sweep-expired",
        "expire permits past their last day",
        parking_ops.sweep_permits,
    ),
    today_verb(
        "parking-permit",
        "expiring",
        "permits expiring inside the horizon",
        parking_ops.permits_expiring,
        extra=(arg("--within-days", int, default=30),),
    ),
    Verb(
        "parking-fine",
        "issue",
        "fine a plate",
        parking_ops.issue_fine,
        args=(
            SITE_ID_ARG,
            arg("--plate", required=True),
            arg("--reason", required=True, choices=FINE_REASONS),
            AMOUNT_CENTS_ARG,
            ISSUED_ON_ARG,
            arg("--customer-id", int),
        ),
    ),
    Verb(
        "parking-fine",
        "pay",
        "settle a fine in full",
        parking_ops.pay_fine,
        with_id=True,
        args=(PAID_ON_ARG,),
    ),
    Verb(
        "parking-fine",
        "appeal",
        "appeal an open fine",
        parking_ops.appeal_fine,
        with_id=True,
        args=(arg("--appeal-note", required=True),),
    ),
    Verb(
        "parking-fine",
        "decide-appeal",
        "waive or reopen an appeal",
        parking_ops.decide_appeal,
        with_id=True,
        args=(arg("--upheld", bool_arg, required=True),),
    ),
    sweep_verb(
        "parking-fine",
        "sweep-overdue",
        "escalate fines past their due date",
        parking_ops.sweep_fines,
    ),
    Verb(
        "bay-obstruction",
        "report",
        "report a blocked bay",
        parking_ops.report_obstruction,
        args=(
            SITE_ID_ARG,
            arg("--plate", required=True),
            arg("--reporter", required=True),
            arg("--reported-on", date_arg, required=True),
            arg("--charge-point-id", int),
        ),
    ),
    Verb(
        "bay-obstruction",
        "clear",
        "clear a blocked bay",
        parking_ops.clear_obstruction,
        with_id=True,
        args=(
            arg("--cleared-on", date_arg, required=True),
            arg("--towed", bool_arg, default=False),
        ),
    ),
    Verb(
        "bay-obstruction",
        "repeat-blockers",
        "plates reported blocking bays repeatedly",
        parking_ops.repeat_blockers,
        actor=False,
        args=(arg("--minimum", int, default=2),),
    ),
    period_verb(
        "parking-fine",
        "report",
        "permits, fines and obstructions in a period",
        parking_ops.parking_report,
    ),
)

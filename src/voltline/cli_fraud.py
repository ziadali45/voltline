"""Fraud CLI verbs: cases, signals, holds, risk view."""

from __future__ import annotations

from voltline.cli_common import (
    CUSTOMER_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    reason_verb,
    sweep_verb,
    today_verb,
    ts_arg,
)
from voltline.domain import fraud_ops
from voltline.specs_fraud import HOLD_KINDS, SIGNAL_KINDS, SIGNAL_SOURCES

FRAUD_VERBS: tuple[Verb, ...] = (
    Verb(
        "fraud-case",
        "open",
        "open a fraud case for a customer",
        fraud_ops.open_case,
        args=(
            CUSTOMER_ID_ARG,
            arg("--summary", required=True),
            arg("--opened-on", date_arg, required=True),
            arg("--exposure-cents", int, default=0),
            arg("--assigned-to"),
        ),
    ),
    Verb(
        "fraud-case",
        "assign",
        "assign a case to an investigator",
        fraud_ops.assign_case,
        with_id=True,
        args=(arg("--assigned-to", required=True),),
    ),
    Verb(
        "fraud-case",
        "add-signal",
        "add scored evidence to a case",
        fraud_ops.add_signal,
        with_id=True,
        args=(
            arg("--kind", required=True, choices=SIGNAL_KINDS),
            arg("--source", required=True, choices=SIGNAL_SOURCES),
            arg("--score", int, required=True),
            arg("--observed-at", ts_arg, required=True),
            arg("--detail", required=True),
        ),
    ),
    reason_verb(
        "fraud-signal",
        "dismiss",
        "dismiss a signal as explained with grounds",
        fraud_ops.dismiss_signal,
    ),
    Verb(
        "fraud-case",
        "close",
        "close a case with an outcome",
        fraud_ops.close_case,
        with_id=True,
        args=(
            arg("--outcome", required=True, choices=("confirmed", "cleared", "inconclusive")),
            arg("--closed-on", date_arg, required=True),
            arg("--outcome-note", required=True),
        ),
    ),
    Verb(
        "account-hold",
        "place",
        "place a time-boxed account hold",
        fraud_ops.place_hold,
        args=(
            CUSTOMER_ID_ARG,
            arg("--kind", required=True, choices=HOLD_KINDS),
            arg("--reason", required=True),
            arg("--placed-on", date_arg, required=True),
            arg("--expires-on", date_arg, required=True),
            arg("--fraud-case-id", int),
        ),
    ),
    Verb(
        "account-hold",
        "release",
        "release a hold early with grounds",
        fraud_ops.release_hold,
        with_id=True,
        args=(arg("--released-on", date_arg, required=True), arg("--reason", required=True)),
    ),
    sweep_verb(
        "account-hold", "sweep", "expire holds whose expiry has passed", fraud_ops.sweep_holds
    ),
    today_verb(
        "customer",
        "fraud-risk",
        "live fraud score and holds for a customer",
        fraud_ops.customer_risk,
        with_id=True,
    ),
    today_verb(
        "account-hold",
        "expiring",
        "active holds expiring inside the horizon",
        fraud_ops.holds_expiring,
        extra=(arg("--within-days", int, default=14),),
    ),
    period_verb(
        "fraud-case", "report", "case outcomes and signal mix in a period", fraud_ops.fraud_report
    ),
    period_verb("fraud-case", "trend", "fraud trend vs previous period", fraud_ops.fraud_trend),
)

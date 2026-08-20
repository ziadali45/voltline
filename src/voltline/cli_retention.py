"""Retention CLI verbs: risk, offers and win-backs."""

from __future__ import annotations

from voltline.cli_common import (
    CUSTOMER_ID_ARG,
    Verb,
    arg,
    bool_arg,
    date_arg,
    period_verb,
    sweep_verb,
)
from voltline.domain import retention_ops

RETENTION_VERBS: tuple[Verb, ...] = (
    Verb(
        "churn-risk",
        "flag",
        "flag a churn risk",
        retention_ops.flag_risk,
        args=(
            CUSTOMER_ID_ARG,
            arg("--risk-score", int, required=True),
            arg("--signal", required=True),
            arg("--flagged-on", date_arg, required=True),
        ),
    ),
    Verb(
        "churn-risk",
        "offer",
        "make a save offer",
        retention_ops.make_offer,
        with_id=True,
        args=(
            arg("--discount-cents", int, required=True),
            arg("--valid-days", int, required=True),
            arg("--offered-on", date_arg, required=True),
        ),
    ),
    Verb(
        "save-offer",
        "decide",
        "accept or decline an offer",
        retention_ops.decide_offer,
        with_id=True,
        args=(arg("--accepted", bool_arg, required=True),),
    ),
    sweep_verb("save-offer", "expire", "expire stale offers", retention_ops.expire_offers),
    Verb(
        "winback-campaign",
        "plan",
        "plan a win-back",
        retention_ops.plan_winback,
        args=(
            arg("--name", required=True),
            arg("--starts-on", date_arg, required=True),
            arg("--ends-on", date_arg, required=True),
        ),
    ),
    Verb(
        "winback-campaign",
        "record",
        "record win-back results",
        retention_ops.record_winback,
        with_id=True,
        args=(arg("--targeted", int, required=True), arg("--returned", int, required=True)),
    ),
    period_verb(
        "churn-risk", "report", "retention outcomes in a period", retention_ops.retention_report
    ),
)

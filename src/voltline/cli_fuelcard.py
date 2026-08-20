"""Fuel card CLI verbs."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import fuelcard_ops

FUELCARD_VERBS: tuple[Verb, ...] = (
    Verb(
        "fuel-card",
        "issue",
        "issue a fuel card",
        fuelcard_ops.issue_card,
        args=(
            arg("--card-code", required=True),
            arg("--holder", required=True),
            arg("--monthly-limit-cents", int, required=True),
            arg("--issued-on", date_arg, required=True),
        ),
    ),
    Verb(
        "fuel-card",
        "transact",
        "record a transaction",
        fuelcard_ops.transact,
        with_id=True,
        args=(
            arg("--merchant", required=True),
            arg("--amount-cents", int, required=True),
            arg("--litres", int, required=True),
            arg("--transacted-on", date_arg, required=True),
        ),
    ),
    period_verb(
        "fuel-card", "report", "fuel transactions in a period", fuelcard_ops.fuelcard_report
    ),
    period_verb(
        "fuel-card", "trend", "fuelcard trend vs previous period", fuelcard_ops.fuelcard_trend
    ),
)

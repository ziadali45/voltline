"""Split-report CLI verbs (cli_splits_c)."""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, period_verb, register_verbs
from voltline.domain import (
    splits_billing_d,
)

CLI_SPLITS_C_VERBS: tuple[Verb, ...] = (
    period_verb("invoice", "customer-status-split",
                "invoice records by customer status in a period",
                splits_billing_d.invoice_customer_status_split),
    period_verb("invoice", "month-split", "invoice records by month in a period",
                splits_billing_d.invoice_month_split),
    period_verb("invoice", "weekday-split", "invoice records by weekday in a period",
                splits_billing_d.invoice_weekday_split),
)


def register_cli_splits_c_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, CLI_SPLITS_C_VERBS)

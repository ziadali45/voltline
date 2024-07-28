"""Split-report CLI verbs (cli_splits_e)."""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, period_verb, register_verbs
from voltline.domain import (
    splits_operations,
)

CLI_SPLITS_E_VERBS: tuple[Verb, ...] = (
    period_verb("fault", "status-split", "fault records by status in a period",
                splits_operations.fault_status_split),
    period_verb("fault", "severity-split", "fault records by severity in a period",
                splits_operations.fault_severity_split),
    period_verb("fault", "source-split", "fault records by source in a period",
                splits_operations.fault_source_split),
    period_verb("fault", "charge-point-status-split",
                "fault records by charge point status in a period",
                splits_operations.fault_charge_point_status_split),
    period_verb("fault", "month-split", "fault records by month in a period",
                splits_operations.fault_month_split),
    period_verb("fault", "weekday-split", "fault records by weekday in a period",
                splits_operations.fault_weekday_split),
)


def register_cli_splits_e_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, CLI_SPLITS_E_VERBS)

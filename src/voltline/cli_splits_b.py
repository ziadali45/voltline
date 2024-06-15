"""Split-report CLI verbs (cli_splits_b)."""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, period_verb, register_verbs
from voltline.domain import (
    splits_energy_c,
)

CLI_SPLITS_B_VERBS: tuple[Verb, ...] = (
    period_verb("storage-dispatch", "planned-energy-mwh-band-split",
                "storage dispatch records by planned energy mwh band in a period",
                splits_energy_c.storage_dispatch_planned_energy_mwh_band_split),
    period_verb("storage-dispatch", "storage-unit-chemistry-split",
                "storage dispatch records by storage unit chemistry in a period",
                splits_energy_c.storage_dispatch_storage_unit_chemistry_split),
    period_verb("storage-dispatch", "month-split", "storage dispatch records by month in a period",
                splits_energy_c.storage_dispatch_month_split),
)


def register_cli_splits_b_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, CLI_SPLITS_B_VERBS)

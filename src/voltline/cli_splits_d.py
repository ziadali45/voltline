"""Split-report CLI verbs (cli_splits_d)."""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, register_verbs
from voltline.domain import (
    splits_people_b,
)

CLI_SPLITS_D_VERBS: tuple[Verb, ...] = (
    Verb("vehicle", "connector-standard-split",
                "vehicle records by connector standard across the estate",
                splits_people_b.vehicle_connector_standard_split, actor=False),
    Verb("vehicle", "make-split", "vehicle records by make across the estate",
                splits_people_b.vehicle_make_split, actor=False),
    Verb("vehicle", "battery-capacity-kwh-band-split",
                "vehicle records by battery capacity kwh band across the estate",
                splits_people_b.vehicle_battery_capacity_kwh_band_split, actor=False),
)


def register_cli_splits_d_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, CLI_SPLITS_D_VERBS)

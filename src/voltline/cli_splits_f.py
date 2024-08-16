"""Split-report CLI verbs (cli_splits_f)."""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, period_verb, register_verbs, today_verb
from voltline.domain import (
    splits_booking_b,
    splits_booking_c,
)

CLI_SPLITS_F_VERBS: tuple[Verb, ...] = (
    today_verb("reservation", "age-band-split", "reservation records by age band as of a date",
                splits_booking_b.reservation_age_band_split),
    period_verb("meter-reading", "meter-mwh-band-split",
                "meter reading records by meter mwh band in a period",
                splits_booking_b.meter_reading_meter_mwh_band_split),
    period_verb("meter-reading", "power-kw-milli-band-split",
                "meter reading records by power kw milli band in a period",
                splits_booking_b.meter_reading_power_kw_milli_band_split),
    period_verb("meter-reading", "month-split", "meter reading records by month in a period",
                splits_booking_b.meter_reading_month_split),
    period_verb("meter-reading", "weekday-split", "meter reading records by weekday in a period",
                splits_booking_b.meter_reading_weekday_split),
    period_verb("meter-reading", "day-part-split", "meter reading records by day part in a period",
                splits_booking_b.meter_reading_day_part_split),
    today_verb("meter-reading", "age-band-split", "meter reading records by age band as of a date",
                splits_booking_c.meter_reading_age_band_split),
)


def register_cli_splits_f_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, CLI_SPLITS_F_VERBS)

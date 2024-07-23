"""Split-report CLI verbs (cli_splits_d)."""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, period_verb, register_verbs, today_verb
from voltline.domain import (
    splits_people_b,
    splits_people_c,
    splits_people_d,
    splits_pricing,
    splits_pricing_b,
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
    Verb("vehicle", "max-charge-kw-band-split",
                "vehicle records by max charge kw band across the estate",
                splits_people_b.vehicle_max_charge_kw_band_split, actor=False),
    Verb("vehicle", "customer-status-split", "vehicle records by customer status across the estate",
                splits_people_b.vehicle_customer_status_split, actor=False),
    Verb("notification", "status-split", "notification records by status across the estate",
                splits_people_b.notification_status_split, actor=False),
    Verb("notification", "channel-split", "notification records by channel across the estate",
                splits_people_c.notification_channel_split, actor=False),
    Verb("notification", "template-split", "notification records by template across the estate",
                splits_people_c.notification_template_split, actor=False),
    Verb("notification", "customer-status-split",
                "notification records by customer status across the estate",
                splits_people_c.notification_customer_status_split, actor=False),
    period_verb("api-key", "status-split", "api key records by status in a period",
                splits_people_c.api_key_status_split),
    period_verb("api-key", "scopes-split", "api key records by scopes in a period",
                splits_people_c.api_key_scopes_split),
    period_verb("api-key", "customer-status-split",
                "api key records by customer status in a period",
                splits_people_c.api_key_customer_status_split),
    period_verb("api-key", "month-split", "api key records by month in a period",
                splits_people_d.api_key_month_split),
    period_verb("api-key", "weekday-split", "api key records by weekday in a period",
                splits_people_d.api_key_weekday_split),
    period_verb("api-key", "day-part-split", "api key records by day part in a period",
                splits_people_d.api_key_day_part_split),
    today_verb("api-key", "age-band-split", "api key records by age band as of a date",
                splits_people_d.api_key_age_band_split),
    Verb("tariff", "status-split", "tariff records by status across the estate",
                splits_pricing.tariff_status_split, actor=False),
    Verb("tariff", "currency-split", "tariff records by currency across the estate",
                splits_pricing.tariff_currency_split, actor=False),
    Verb("tariff", "energy-rate-cents-per-kwh-band-split",
                "tariff records by energy rate cents per kwh band across the estate",
                splits_pricing.tariff_energy_rate_cents_per_kwh_band_split, actor=False),
    Verb("tariff", "session-fee-cents-band-split",
                "tariff records by session fee cents band across the estate",
                splits_pricing.tariff_session_fee_cents_band_split, actor=False),
    Verb("tariff-band", "rate-cents-per-kwh-band-split",
                "tariff band records by rate cents per kwh band across the estate",
                splits_pricing.tariff_band_rate_cents_per_kwh_band_split, actor=False),
    Verb("tariff-band", "start-minute-band-split",
                "tariff band records by start minute band across the estate",
                splits_pricing.tariff_band_start_minute_band_split, actor=False),
    Verb("tariff-band", "tariff-status-split",
                "tariff band records by tariff status across the estate",
                splits_pricing_b.tariff_band_tariff_status_split, actor=False),
    Verb("roaming-partner", "status-split", "roaming partner records by status across the estate",
                splits_pricing_b.roaming_partner_status_split, actor=False),
    Verb("roaming-partner", "settlement-currency-split",
                "roaming partner records by settlement currency across the estate",
                splits_pricing_b.roaming_partner_settlement_currency_split, actor=False),
)


def register_cli_splits_d_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, CLI_SPLITS_D_VERBS)

"""Split-report CLI verbs (cli_splits_c)."""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, period_verb, register_verbs, today_verb
from voltline.domain import (
    splits_billing_d,
    splits_billing_e,
    splits_estate,
    splits_estate_b,
    splits_estate_c,
)

CLI_SPLITS_C_VERBS: tuple[Verb, ...] = (
    period_verb("invoice", "customer-status-split",
                "invoice records by customer status in a period",
                splits_billing_d.invoice_customer_status_split),
    period_verb("invoice", "month-split", "invoice records by month in a period",
                splits_billing_d.invoice_month_split),
    period_verb("invoice", "weekday-split", "invoice records by weekday in a period",
                splits_billing_d.invoice_weekday_split),
    today_verb("invoice", "age-band-split", "invoice records by age band as of a date",
                splits_billing_d.invoice_age_band_split),
    period_verb("payment", "status-split", "payment records by status in a period",
                splits_billing_d.payment_status_split),
    period_verb("payment", "method-split", "payment records by method in a period",
                splits_billing_d.payment_method_split),
    period_verb("payment", "amount-cents-band-split",
                "payment records by amount cents band in a period",
                splits_billing_e.payment_amount_cents_band_split),
    period_verb("payment", "customer-status-split",
                "payment records by customer status in a period",
                splits_billing_e.payment_customer_status_split),
    period_verb("payment", "month-split", "payment records by month in a period",
                splits_billing_e.payment_month_split),
    period_verb("payment", "weekday-split", "payment records by weekday in a period",
                splits_billing_e.payment_weekday_split),
    period_verb("payment", "day-part-split", "payment records by day part in a period",
                splits_billing_e.payment_day_part_split),
    today_verb("payment", "age-band-split", "payment records by age band as of a date",
                splits_billing_e.payment_age_band_split),
    Verb("site", "status-split", "site records by status across the estate",
                splits_estate.site_status_split, actor=False),
    Verb("site", "city-split", "site records by city across the estate",
                splits_estate.site_city_split, actor=False),
    Verb("site", "grid-capacity-kw-band-split",
                "site records by grid capacity kw band across the estate",
                splits_estate.site_grid_capacity_kw_band_split, actor=False),
    period_verb("charge-point", "status-split", "charge point records by status in a period",
                splits_estate.charge_point_status_split),
    period_verb("charge-point", "vendor-split", "charge point records by vendor in a period",
                splits_estate.charge_point_vendor_split),
    period_verb("charge-point", "max-power-kw-band-split",
                "charge point records by max power kw band in a period",
                splits_estate.charge_point_max_power_kw_band_split),
    period_verb("charge-point", "site-status-split",
                "charge point records by site status in a period",
                splits_estate_b.charge_point_site_status_split),
    period_verb("charge-point", "month-split", "charge point records by month in a period",
                splits_estate_b.charge_point_month_split),
    period_verb("charge-point", "weekday-split", "charge point records by weekday in a period",
                splits_estate_b.charge_point_weekday_split),
    today_verb("charge-point", "age-band-split", "charge point records by age band as of a date",
                splits_estate_b.charge_point_age_band_split),
    Verb("connector", "status-split", "connector records by status across the estate",
                splits_estate_b.connector_status_split, actor=False),
    Verb("connector", "standard-split", "connector records by standard across the estate",
                splits_estate_b.connector_standard_split, actor=False),
    Verb("connector", "max-power-kw-band-split",
                "connector records by max power kw band across the estate",
                splits_estate_c.connector_max_power_kw_band_split, actor=False),
    Verb("connector", "cable-length-m-band-split",
                "connector records by cable length m band across the estate",
                splits_estate_c.connector_cable_length_m_band_split, actor=False),
    Verb("connector", "charge-point-status-split",
                "connector records by charge point status across the estate",
                splits_estate_c.connector_charge_point_status_split, actor=False),
)


def register_cli_splits_c_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, CLI_SPLITS_C_VERBS)

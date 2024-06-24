"""Split-report CLI verbs (cli_splits_b)."""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, period_verb, register_verbs, today_verb
from voltline.domain import (
    splits_billing,
    splits_billing_b,
    splits_energy_c,
    splits_energy_d,
    splits_energy_e,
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
    period_verb("storage-dispatch", "weekday-split",
                "storage dispatch records by weekday in a period",
                splits_energy_c.storage_dispatch_weekday_split),
    period_verb("storage-dispatch", "day-part-split",
                "storage dispatch records by day part in a period",
                splits_energy_c.storage_dispatch_day_part_split),
    today_verb("storage-dispatch", "age-band-split",
                "storage dispatch records by age band as of a date",
                splits_energy_c.storage_dispatch_age_band_split),
    period_verb("renewable-certificate", "status-split",
                "renewable certificate records by status in a period",
                splits_energy_d.renewable_certificate_status_split),
    period_verb("renewable-certificate", "source-split",
                "renewable certificate records by source in a period",
                splits_energy_d.renewable_certificate_source_split),
    period_verb("renewable-certificate", "registry-split",
                "renewable certificate records by registry in a period",
                splits_energy_d.renewable_certificate_registry_split),
    period_verb("renewable-certificate", "energy-mwh-band-split",
                "renewable certificate records by energy mwh band in a period",
                splits_energy_d.renewable_certificate_energy_mwh_band_split),
    period_verb("renewable-certificate", "site-status-split",
                "renewable certificate records by site status in a period",
                splits_energy_d.renewable_certificate_site_status_split),
    period_verb("renewable-certificate", "month-split",
                "renewable certificate records by month in a period",
                splits_energy_d.renewable_certificate_month_split),
    period_verb("renewable-certificate", "weekday-split",
                "renewable certificate records by weekday in a period",
                splits_energy_e.renewable_certificate_weekday_split),
    today_verb("renewable-certificate", "age-band-split",
                "renewable certificate records by age band as of a date",
                splits_energy_e.renewable_certificate_age_band_split),
    period_verb("credit-note", "status-split", "credit note records by status in a period",
                splits_billing.credit_note_status_split),
    period_verb("credit-note", "reason-split", "credit note records by reason in a period",
                splits_billing.credit_note_reason_split),
    period_verb("credit-note", "amount-cents-band-split",
                "credit note records by amount cents band in a period",
                splits_billing.credit_note_amount_cents_band_split),
    period_verb("credit-note", "customer-status-split",
                "credit note records by customer status in a period",
                splits_billing.credit_note_customer_status_split),
    period_verb("credit-note", "month-split", "credit note records by month in a period",
                splits_billing.credit_note_month_split),
    period_verb("credit-note", "weekday-split", "credit note records by weekday in a period",
                splits_billing.credit_note_weekday_split),
    today_verb("credit-note", "age-band-split", "credit note records by age band as of a date",
                splits_billing_b.credit_note_age_band_split),
    period_verb("refund", "status-split", "refund records by status in a period",
                splits_billing_b.refund_status_split),
    period_verb("refund", "method-split", "refund records by method in a period",
                splits_billing_b.refund_method_split),
)


def register_cli_splits_b_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, CLI_SPLITS_B_VERBS)

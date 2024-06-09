"""Split-report CLI verbs (cli_splits)."""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, period_verb, register_verbs, today_verb
from voltline.domain import (
    splits_energy,
    splits_service,
    splits_service_b,
    splits_service_c,
    splits_service_d,
)

CLI_SPLITS_VERBS: tuple[Verb, ...] = (
    period_verb("service-contract", "status-split",
                "service contract records by status in a period",
                splits_service.service_contract_status_split),
    period_verb("service-contract", "tier-split", "service contract records by tier in a period",
                splits_service.service_contract_tier_split),
    period_verb("service-contract", "vendor-split",
                "service contract records by vendor in a period",
                splits_service.service_contract_vendor_split),
    period_verb("service-contract", "monthly-fee-cents-band-split",
                "service contract records by monthly fee cents band in a period",
                splits_service.service_contract_monthly_fee_cents_band_split),
    period_verb("service-contract", "response-hours-band-split",
                "service contract records by response hours band in a period",
                splits_service.service_contract_response_hours_band_split),
    period_verb("service-contract", "site-status-split",
                "service contract records by site status in a period",
                splits_service.service_contract_site_status_split),
    period_verb("service-contract", "month-split", "service contract records by month in a period",
                splits_service_b.service_contract_month_split),
    period_verb("service-contract", "weekday-split",
                "service contract records by weekday in a period",
                splits_service_b.service_contract_weekday_split),
    today_verb("service-contract", "age-band-split",
                "service contract records by age band as of a date",
                splits_service_b.service_contract_age_band_split),
    period_verb("inspection", "status-split", "inspection records by status in a period",
                splits_service_b.inspection_status_split),
    period_verb("inspection", "kind-split", "inspection records by kind in a period",
                splits_service_b.inspection_kind_split),
    period_verb("inspection", "inspector-split", "inspection records by inspector in a period",
                splits_service_b.inspection_inspector_split),
    period_verb("inspection", "charge-point-status-split",
                "inspection records by charge point status in a period",
                splits_service_c.inspection_charge_point_status_split),
    period_verb("inspection", "month-split", "inspection records by month in a period",
                splits_service_c.inspection_month_split),
    period_verb("inspection", "weekday-split", "inspection records by weekday in a period",
                splits_service_c.inspection_weekday_split),
    today_verb("inspection", "age-band-split", "inspection records by age band as of a date",
                splits_service_c.inspection_age_band_split),
    period_verb("warranty-claim", "status-split", "warranty claim records by status in a period",
                splits_service_c.warranty_claim_status_split),
    period_verb("warranty-claim", "vendor-split", "warranty claim records by vendor in a period",
                splits_service_c.warranty_claim_vendor_split),
    period_verb("warranty-claim", "amount-cents-band-split",
                "warranty claim records by amount cents band in a period",
                splits_service_d.warranty_claim_amount_cents_band_split),
    period_verb("warranty-claim", "charge-point-status-split",
                "warranty claim records by charge point status in a period",
                splits_service_d.warranty_claim_charge_point_status_split),
    period_verb("warranty-claim", "month-split", "warranty claim records by month in a period",
                splits_service_d.warranty_claim_month_split),
    period_verb("warranty-claim", "weekday-split", "warranty claim records by weekday in a period",
                splits_service_d.warranty_claim_weekday_split),
    today_verb("warranty-claim", "age-band-split",
                "warranty claim records by age band as of a date",
                splits_service_d.warranty_claim_age_band_split),
    period_verb("storage-unit", "status-split", "storage unit records by status in a period",
                splits_energy.storage_unit_status_split),
    period_verb("storage-unit", "chemistry-split", "storage unit records by chemistry in a period",
                splits_energy.storage_unit_chemistry_split),
    period_verb("storage-unit", "name-split", "storage unit records by name in a period",
                splits_energy.storage_unit_name_split),
)


def register_cli_splits_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, CLI_SPLITS_VERBS)

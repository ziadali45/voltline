"""Split-report CLI verbs (cli_splits)."""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, period_verb, register_verbs
from voltline.domain import (
    splits_service,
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
)


def register_cli_splits_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, CLI_SPLITS_VERBS)

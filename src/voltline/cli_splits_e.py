"""Split-report CLI verbs (cli_splits_e)."""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, period_verb, register_verbs, today_verb
from voltline.domain import (
    splits_operations,
    splits_operations_b,
    splits_operations_c,
    splits_operations_d,
    splits_operations_e,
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
    period_verb("fault", "day-part-split", "fault records by day part in a period",
                splits_operations_b.fault_day_part_split),
    today_verb("fault", "age-band-split", "fault records by age band as of a date",
                splits_operations_b.fault_age_band_split),
    period_verb("maintenance-job", "status-split", "maintenance job records by status in a period",
                splits_operations_b.maintenance_job_status_split),
    period_verb("maintenance-job", "technician-split",
                "maintenance job records by technician in a period",
                splits_operations_b.maintenance_job_technician_split),
    period_verb("maintenance-job", "estimated-cost-cents-band-split",
                "maintenance job records by estimated cost cents band in a period",
                splits_operations_b.maintenance_job_estimated_cost_cents_band_split),
    period_verb("maintenance-job", "charge-point-status-split",
                "maintenance job records by charge point status in a period",
                splits_operations_b.maintenance_job_charge_point_status_split),
    period_verb("maintenance-job", "month-split", "maintenance job records by month in a period",
                splits_operations_c.maintenance_job_month_split),
    period_verb("maintenance-job", "weekday-split",
                "maintenance job records by weekday in a period",
                splits_operations_c.maintenance_job_weekday_split),
    today_verb("maintenance-job", "age-band-split",
                "maintenance job records by age band as of a date",
                splits_operations_c.maintenance_job_age_band_split),
    period_verb("load-event", "status-split", "load event records by status in a period",
                splits_operations_c.load_event_status_split),
    period_verb("load-event", "reason-split", "load event records by reason in a period",
                splits_operations_c.load_event_reason_split),
    period_verb("load-event", "cap-kw-band-split", "load event records by cap kw band in a period",
                splits_operations_c.load_event_cap_kw_band_split),
    period_verb("load-event", "site-status-split", "load event records by site status in a period",
                splits_operations_d.load_event_site_status_split),
    period_verb("load-event", "month-split", "load event records by month in a period",
                splits_operations_d.load_event_month_split),
    period_verb("load-event", "weekday-split", "load event records by weekday in a period",
                splits_operations_d.load_event_weekday_split),
    period_verb("load-event", "day-part-split", "load event records by day part in a period",
                splits_operations_d.load_event_day_part_split),
    today_verb("load-event", "age-band-split", "load event records by age band as of a date",
                splits_operations_d.load_event_age_band_split),
    period_verb("firmware-campaign", "status-split",
                "firmware campaign records by status in a period",
                splits_operations_d.firmware_campaign_status_split),
    period_verb("firmware-campaign", "target-version-split",
                "firmware campaign records by target version in a period",
                splits_operations_e.firmware_campaign_target_version_split),
    period_verb("firmware-campaign", "month-split",
                "firmware campaign records by month in a period",
                splits_operations_e.firmware_campaign_month_split),
    period_verb("firmware-campaign", "weekday-split",
                "firmware campaign records by weekday in a period",
                splits_operations_e.firmware_campaign_weekday_split),
    today_verb("firmware-campaign", "age-band-split",
                "firmware campaign records by age band as of a date",
                splits_operations_e.firmware_campaign_age_band_split),
)


def register_cli_splits_e_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, CLI_SPLITS_E_VERBS)

"""Split reports: operations records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

fault_day_part_split = period_split(
    "fault", "day_part", ("day_part", "reported_at"), "Fault records by day part in a period."
)

fault_age_band_split = today_split(
    "fault", "age_band", ("age", "reported_at"), "Fault records by age band as of a date."
)

maintenance_job_status_split = period_split(
    "maintenance_job",
    "status",
    ("column", "status"),
    "Maintenance Job records by status in a period.",
)

maintenance_job_technician_split = period_split(
    "maintenance_job",
    "technician",
    ("column", "technician"),
    "Maintenance Job records by technician in a period.",
)

maintenance_job_estimated_cost_cents_band_split = period_split(
    "maintenance_job",
    "estimated_cost_cents_band",
    (
        "band",
        "estimated_cost_cents",
        ((10000, "under_10000c"), (50000, "10000_to_49999c")),
        "50000_plus_c",
    ),
    "Maintenance Job records by estimated cost cents band in a period.",
)

maintenance_job_charge_point_status_split = period_split(
    "maintenance_job",
    "charge_point_status",
    ("joined", "charge_point", "status"),
    "Maintenance Job records by charge point status in a period.",
)

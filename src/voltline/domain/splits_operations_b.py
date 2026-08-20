"""Split reports: operations records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

fault_day_part_split = declare_report("fault", ("day_part", "reported_at"))

fault_age_band_split = declare_report("fault", ("age", "reported_at"))

maintenance_job_status_split = declare_report("maintenance_job", ("column", "status"))

maintenance_job_technician_split = declare_report("maintenance_job", ("column", "technician"))

maintenance_job_estimated_cost_cents_band_split = declare_report(
    "maintenance_job",
    (
        "band",
        "estimated_cost_cents",
        ((10000, "under_10000c"), (50000, "10000_to_49999c")),
        "50000_plus_c",
    ),
)

maintenance_job_charge_point_status_split = declare_report(
    "maintenance_job", ("joined", "charge_point", "status")
)

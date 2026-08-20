"""Split reports: energy records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

storage_dispatch_planned_energy_mwh_band_split = declare_report(
    "storage_dispatch",
    (
        "band",
        "planned_energy_mwh",
        ((100000000, "under_100kwh"), (500000000, "100_to_499kwh")),
        "500_plus_kwh",
    ),
)

storage_dispatch_storage_unit_chemistry_split = declare_report(
    "storage_dispatch", ("joined", "storage_unit", "chemistry")
)

storage_dispatch_month_split = declare_report("storage_dispatch", ("month", "starts_at"))

storage_dispatch_weekday_split = declare_report("storage_dispatch", ("weekday", "starts_at"))

storage_dispatch_day_part_split = declare_report("storage_dispatch", ("day_part", "starts_at"))

storage_dispatch_age_band_split = declare_report("storage_dispatch", ("age", "starts_at"))

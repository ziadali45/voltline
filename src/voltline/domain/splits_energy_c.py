"""Split reports: energy records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

storage_dispatch_planned_energy_mwh_band_split = period_split(
    "storage_dispatch",
    "planned_energy_mwh_band",
    (
        "band",
        "planned_energy_mwh",
        ((100000000, "under_100kwh"), (500000000, "100_to_499kwh")),
        "500_plus_kwh",
    ),
    "Storage Dispatch records by planned energy mwh band in a period.",
)

storage_dispatch_storage_unit_chemistry_split = period_split(
    "storage_dispatch",
    "storage_unit_chemistry",
    ("joined", "storage_unit", "chemistry"),
    "Storage Dispatch records by storage unit chemistry in a period.",
)

storage_dispatch_month_split = period_split(
    "storage_dispatch",
    "month",
    ("month", "starts_at"),
    "Storage Dispatch records by month in a period.",
)

storage_dispatch_weekday_split = period_split(
    "storage_dispatch",
    "weekday",
    ("weekday", "starts_at"),
    "Storage Dispatch records by weekday in a period.",
)

storage_dispatch_day_part_split = period_split(
    "storage_dispatch",
    "day_part",
    ("day_part", "starts_at"),
    "Storage Dispatch records by day part in a period.",
)

storage_dispatch_age_band_split = today_split(
    "storage_dispatch",
    "age_band",
    ("age", "starts_at"),
    "Storage Dispatch records by age band as of a date.",
)

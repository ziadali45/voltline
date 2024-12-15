"""Split reports: energy records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

storage_unit_month_split = period_split(
    "storage_unit", "month", ("month", "installed_on"), "Storage Unit records by month in a period."
)

storage_unit_weekday_split = period_split(
    "storage_unit",
    "weekday",
    ("weekday", "installed_on"),
    "Storage Unit records by weekday in a period.",
)

storage_unit_age_band_split = today_split(
    "storage_unit",
    "age_band",
    ("age", "installed_on"),
    "Storage Unit records by age band as of a date.",
)

storage_dispatch_status_split = period_split(
    "storage_dispatch",
    "status",
    ("column", "status"),
    "Storage Dispatch records by status in a period.",
)

storage_dispatch_direction_split = period_split(
    "storage_dispatch",
    "direction",
    ("column", "direction"),
    "Storage Dispatch records by direction in a period.",
)

storage_dispatch_reason_split = period_split(
    "storage_dispatch",
    "reason",
    ("column", "reason"),
    "Storage Dispatch records by reason in a period.",
)

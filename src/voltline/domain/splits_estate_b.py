"""Split reports: estate records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, snapshot_split, today_split

charge_point_site_status_split = period_split(
    "charge_point",
    "site_status",
    ("joined", "site", "status"),
    "Charge Point records by site status in a period.",
)

charge_point_month_split = period_split(
    "charge_point", "month", ("month", "installed_on"), "Charge Point records by month in a period."
)

charge_point_weekday_split = period_split(
    "charge_point",
    "weekday",
    ("weekday", "installed_on"),
    "Charge Point records by weekday in a period.",
)

charge_point_age_band_split = today_split(
    "charge_point",
    "age_band",
    ("age", "installed_on"),
    "Charge Point records by age band as of a date.",
)

connector_status_split = snapshot_split(
    "connector", "status", ("column", "status"), "Connector records by status across the estate."
)

connector_standard_split = snapshot_split(
    "connector",
    "standard",
    ("column", "standard"),
    "Connector records by standard across the estate.",
)

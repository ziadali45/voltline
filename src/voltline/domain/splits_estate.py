"""Split reports: estate records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, snapshot_split

site_status_split = snapshot_split(
    "site", "status", ("column", "status"), "Site records by status across the estate."
)

site_city_split = snapshot_split(
    "site", "city", ("column", "city"), "Site records by city across the estate."
)

site_grid_capacity_kw_band_split = snapshot_split(
    "site",
    "grid_capacity_kw_band",
    ("band", "grid_capacity_kw", ((200, "under_200kw"), (500, "200_to_499kw")), "500_plus_kw"),
    "Site records by grid capacity kw band across the estate.",
)

charge_point_status_split = period_split(
    "charge_point", "status", ("column", "status"), "Charge Point records by status in a period."
)

charge_point_vendor_split = period_split(
    "charge_point", "vendor", ("column", "vendor"), "Charge Point records by vendor in a period."
)

charge_point_max_power_kw_band_split = period_split(
    "charge_point",
    "max_power_kw_band",
    ("band", "max_power_kw", ((50, "under_50kw"), (150, "50_to_149kw")), "150_plus_kw"),
    "Charge Point records by max power kw band in a period.",
)

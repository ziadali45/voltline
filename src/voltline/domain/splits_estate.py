"""Split reports: estate records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

site_status_split = declare_report("site", ("column", "status"))

site_city_split = declare_report("site", ("column", "city"))

site_grid_capacity_kw_band_split = declare_report(
    "site",
    ("band", "grid_capacity_kw", ((200, "under_200kw"), (500, "200_to_499kw")), "500_plus_kw"),
)

charge_point_status_split = declare_report("charge_point", ("column", "status"))

charge_point_vendor_split = declare_report("charge_point", ("column", "vendor"))

charge_point_max_power_kw_band_split = declare_report(
    "charge_point",
    ("band", "max_power_kw", ((50, "under_50kw"), (150, "50_to_149kw")), "150_plus_kw"),
)

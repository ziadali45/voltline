"""Split reports: estate records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

connector_max_power_kw_band_split = declare_report(
    "connector", ("band", "max_power_kw", ((50, "under_50kw"), (150, "50_to_149kw")), "150_plus_kw")
)

connector_cable_length_m_band_split = declare_report(
    "connector", ("band", "cable_length_m", ((5, "under_5m"), (10, "5_to_9m")), "10_plus_m")
)

connector_charge_point_status_split = declare_report(
    "connector", ("joined", "charge_point", "status")
)

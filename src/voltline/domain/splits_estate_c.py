"""Split reports: estate records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import snapshot_split

connector_max_power_kw_band_split = snapshot_split(
    "connector",
    "max_power_kw_band",
    ("band", "max_power_kw", ((50, "under_50kw"), (150, "50_to_149kw")), "150_plus_kw"),
    "Connector records by max power kw band across the estate.",
)

connector_cable_length_m_band_split = snapshot_split(
    "connector",
    "cable_length_m_band",
    ("band", "cable_length_m", ((5, "under_5m"), (10, "5_to_9m")), "10_plus_m"),
    "Connector records by cable length m band across the estate.",
)

connector_charge_point_status_split = snapshot_split(
    "connector",
    "charge_point_status",
    ("joined", "charge_point", "status"),
    "Connector records by charge point status across the estate.",
)

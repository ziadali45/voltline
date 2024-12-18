"""Split reports: people records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import snapshot_split

vehicle_connector_standard_split = snapshot_split(
    "vehicle",
    "connector_standard",
    ("column", "connector_standard"),
    "Vehicle records by connector standard across the estate.",
)

vehicle_make_split = snapshot_split(
    "vehicle", "make", ("column", "make"), "Vehicle records by make across the estate."
)

vehicle_battery_capacity_kwh_band_split = snapshot_split(
    "vehicle",
    "battery_capacity_kwh_band",
    ("band", "battery_capacity_kwh", ((60, "under_60kwh"), (85, "60_to_84kwh")), "85_plus_kwh"),
    "Vehicle records by battery capacity kwh band across the estate.",
)

vehicle_max_charge_kw_band_split = snapshot_split(
    "vehicle",
    "max_charge_kw_band",
    ("band", "max_charge_kw", ((100, "under_100kw"), (200, "100_to_199kw")), "200_plus_kw"),
    "Vehicle records by max charge kw band across the estate.",
)

vehicle_customer_status_split = snapshot_split(
    "vehicle",
    "customer_status",
    ("joined", "customer", "status"),
    "Vehicle records by customer status across the estate.",
)

notification_status_split = snapshot_split(
    "notification",
    "status",
    ("column", "status"),
    "Notification records by status across the estate.",
)

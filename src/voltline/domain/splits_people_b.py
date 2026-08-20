"""Split reports: people records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

vehicle_connector_standard_split = declare_report("vehicle", ("column", "connector_standard"))

vehicle_make_split = declare_report("vehicle", ("column", "make"))

vehicle_battery_capacity_kwh_band_split = declare_report(
    "vehicle",
    ("band", "battery_capacity_kwh", ((60, "under_60kwh"), (85, "60_to_84kwh")), "85_plus_kwh"),
)

vehicle_max_charge_kw_band_split = declare_report(
    "vehicle",
    ("band", "max_charge_kw", ((100, "under_100kw"), (200, "100_to_199kw")), "200_plus_kw"),
)

vehicle_customer_status_split = declare_report("vehicle", ("joined", "customer", "status"))

notification_status_split = declare_report("notification", ("column", "status"))

"""Split reports: energy records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split

storage_unit_status_split = period_split(
    "storage_unit", "status", ("column", "status"), "Storage Unit records by status in a period."
)

storage_unit_chemistry_split = period_split(
    "storage_unit",
    "chemistry",
    ("column", "chemistry"),
    "Storage Unit records by chemistry in a period.",
)

storage_unit_name_split = period_split(
    "storage_unit", "name", ("column", "name"), "Storage Unit records by name in a period."
)

storage_unit_capacity_kwh_band_split = period_split(
    "storage_unit",
    "capacity_kwh_band",
    ("band", "capacity_kwh", ((500, "under_500kwh"), (1000, "500_to_999kwh")), "1000_plus_kwh"),
    "Storage Unit records by capacity kwh band in a period.",
)

storage_unit_max_discharge_kw_band_split = period_split(
    "storage_unit",
    "max_discharge_kw_band",
    ("band", "max_discharge_kw", ((250, "under_250kw"), (500, "250_to_499kw")), "500_plus_kw"),
    "Storage Unit records by max discharge kw band in a period.",
)

storage_unit_site_status_split = period_split(
    "storage_unit",
    "site_status",
    ("joined", "site", "status"),
    "Storage Unit records by site status in a period.",
)
